"""Exercise deployed assets, model readiness and real WebSocket inference.

Run after the models are ready: docker compose exec app python -m backend.tests.smoke
"""
import asyncio
import io
import json
import urllib.request
import wave

from websockets.asyncio.client import connect

from backend.models import LANGUAGES

BASE = "http://localhost:3000"


async def turn(clip, sample_rate, languages, speaker):
    async with connect("ws://localhost:3000/ws", origin=BASE) as socket:
        await socket.send(json.dumps({
            "type": "turn", "languages": languages, "speaker": speaker, "rate": sample_rate,
        }))
        await socket.send(clip)
        states = []
        while True:
            reply = json.loads(await asyncio.wait_for(socket.recv(), 45))
            if reply["type"] != "state":
                break
            states.append(reply["state"])
        if reply["type"] == "result":
            assert states == ["Recognising", "Translating"], states
            wav = await asyncio.wait_for(socket.recv(), 10)
            assert_voice_wav(wav)
        return reply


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
        assert b"BhashaSetu" in response.read()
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
        reply = await turn(clip, rate, languages, speaker)
        print(f"WebSocket {source} → {target}, {channel}: {reply}", flush=True)
        assert reply["type"] == "result", reply
        assert reply["channel"] == channel and reply["target"] == target
        assert reply["original"] and reply["translated"]
        if target == "en":
            assert "hear" in reply["translated"].lower(), reply

    reply = await turn(bytes(32000), 16000, ["en", "hi"], 0)
    assert reply["type"] == "repeat", reply


if __name__ == "__main__":
    asyncio.run(main())
