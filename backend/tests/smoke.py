"""Exercise deployed assets, model readiness and real WebSocket inference.

Run after the models are ready: docker compose exec app python -m backend.tests.smoke
"""
import asyncio
import io
import json
import urllib.request
import wave
from time import monotonic

from websockets.asyncio.client import connect

from backend.models import LANGUAGES

BASE = "http://localhost:3000"


async def exchange(metadata, payload=None):
    async with connect("ws://localhost:3000/ws", origin=BASE) as socket:
        await socket.send(json.dumps(metadata))
        if payload is not None:
            await socket.send(payload)
        states = []
        while True:
            reply = json.loads(await asyncio.wait_for(socket.recv(), 45))
            if reply["type"] != "state":
                break
            states.append(reply["state"])
        if reply["type"] == "result":
            expected = ["Recognising", "Translating"] if payload is not None else ["Translating"]
            assert states == expected, states
            assert_voice_wav(await asyncio.wait_for(socket.recv(), 10))
        return reply


async def turn(clip, sample_rate, languages, speaker):
    return await exchange({
        "type": "turn", "languages": languages, "speaker": speaker, "rate": sample_rate,
    }, clip)


def assert_voice_wav(wav):
    import numpy as np

    with wave.open(io.BytesIO(wav), "rb") as reader:
        assert reader.getnchannels() == 1 and reader.getsampwidth() == 2
        assert 16000 <= reader.getframerate() <= 48000
        assert reader.getnframes() > reader.getframerate() // 10
        pcm = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2")
        assert np.max(np.abs(pcm.astype(np.int32))) > 200


async def main():
    with urllib.request.urlopen(BASE, timeout=5) as response:
        assert b"Bhasha" in response.read()
    with urllib.request.urlopen(BASE + "/capture.js", timeout=5) as response:
        assert b"registerProcessor" in response.read()
    with urllib.request.urlopen(BASE + "/api/models", timeout=5) as response:
        status = json.load(response)
        assert status["state"] == "ready", status

    clips = {}
    for language in LANGUAGES:
        with urllib.request.urlopen(BASE + f"/api/voices/{language}/sample", timeout=5) as response:
            assert response.headers.get_content_type() == "audio/wav"
            wav = response.read()
        assert_voice_wav(wav)
        with wave.open(io.BytesIO(wav), "rb") as reader:
            rate = reader.getframerate()
            clips[language] = (reader.readframes(reader.getnframes()) + bytes(rate), rate)

    # Reuse the server's neural previews as reproducible input so this test
    # exercises the running models without loading a second copy into memory.
    pairs = [(source, target) for source in LANGUAGES for target in LANGUAGES if source != target]
    for index, (source, target) in enumerate(pairs):
        speaker = index % 2
        languages = [source, target] if speaker == 0 else [target, source]
        channel = "right" if speaker == 0 else "left"
        clip, rate = clips[source]
        started = monotonic()
        reply = await turn(clip, rate, languages, speaker)
        print(f"WebSocket {source} → {target}, {channel}, {monotonic() - started:.2f}s: {reply}", flush=True)
        assert reply["type"] == "result", reply
        assert reply["channel"] == channel and reply["target"] == target
        assert reply["original"] and reply["translated"]
        if target == "en":
            assert "hear" in reply["translated"].lower(), reply

    reply = await turn(bytes(32000), 16000, ["en", "hi"], 0)
    assert reply["type"] == "repeat", reply

    from websockets.exceptions import ConnectionClosedError

    async with connect("ws://localhost:3000/ws", origin=BASE) as disconnected:
        await disconnected.send(json.dumps({"type": "turn", "languages": ["mr", "en"], "speaker": 0, "rate": 16000}))
    async with connect("ws://localhost:3000/ws", origin=BASE) as wrong_frame:
        await wrong_frame.send(json.dumps({"type": "turn", "languages": ["mr", "en"], "speaker": 0, "rate": 16000}))
        await wrong_frame.send("unexpected")
        try:
            await wrong_frame.recv()
        except ConnectionClosedError as exc:
            assert exc.rcvd.code == 1003
        else:
            raise AssertionError("Expected a protocol close for invalid audio frame")

    correction = {"type": "correction", "languages": ["mr", "en"], "speaker": 0}
    for original, expected in (
        ("माझं नाव दीपक आहे", "My name is Deepak."),
        ("मी किरणला भेटायला जात आहे", "Kiran"),
        ("दीपक लावा", "lamp"),
        ("माझं नाव हर्षद कुलकर्णी आहे", "Kulkarni"),
    ):
        reply = await exchange({**correction, "text": original})
        print(f"Correction {original}: {reply}", flush=True)
        assert reply["type"] == "result" and reply["original"] == original, reply
        assert reply["channel"] == "right" and expected.casefold() in reply["translated"].casefold(), reply
    reply = await exchange({**correction, "text": " "})
    assert reply["type"] == "repeat", reply


if __name__ == "__main__":
    asyncio.run(main())
