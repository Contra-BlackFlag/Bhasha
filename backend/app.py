import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .models import (
    LANGUAGES, ConversationRecognition, IndicSpeech, LlamaContext, NLLB,
    Pipeline, RepeatTurn, SignalCheck, Whisper,
)
from .voices import NeuralVoices

log = logging.getLogger("uvicorn.error")
MAX_AUDIO = 2400000
MAX_TRANSCRIPT_LENGTH = 500


def direction(languages, speaker):
    if (type(speaker) is not int or speaker not in (0, 1) or not isinstance(languages, list)
            or len(languages) != 2 or any(not isinstance(x, str) or x not in LANGUAGES for x in languages)):
        raise ValueError("Choose a supported language for each participant.")
    return languages[speaker], languages[1 - speaker], ("left", "right")[1 - speaker]


class Runtime:
    def __init__(self):
        self.status = {"state": "loading", "message": "Preparing speech models…"}
        self.pipeline = None
        self.voice_samples = {}

    async def load(self):
        try:
            threads = max(1, int(os.getenv("CPU_THREADS", "4")))
            self.status["message"] = "Preparing offline neural voices…"
            speech = await asyncio.to_thread(NeuralVoices, threads)
            self.voice_samples = speech.samples
            self.status["message"] = "Preparing English speech recognition…"
            english = await asyncio.to_thread(Whisper, threads)
            self.status["message"] = "Preparing Hindi and Marathi speech recognition…"
            indic = await asyncio.to_thread(IndicSpeech, threads)
            recognition = ConversationRecognition(english, indic)
            self.status["message"] = "Preparing NLLB translation…"
            translation = await asyncio.to_thread(NLLB, threads)
            self.pipeline = Pipeline(SignalCheck(), recognition, translation,
                                     LlamaContext(os.getenv("LLAMA_URL", "")), speech)
            self.status = {"state": "ready", "message": "Offline models ready"}
        except Exception:
            log.exception("Model initialization failed")
            self.status = {"state": "error", "message": (
                "Models unavailable. Check Docker logs, disk space and internet access for the first download, "
                "then restart the app. For offline mode, warm the model cache first."
            )}


runtime = Runtime()


@asynccontextmanager
async def lifespan(app):
    app.state.inference = asyncio.Lock()
    task = asyncio.create_task(runtime.load())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/models")
def readiness():
    return runtime.status


@app.get("/api/voices/{language}/sample")
def voice_sample(language: str):
    if language not in LANGUAGES:
        raise HTTPException(status_code=404, detail="Language not supported.")
    sample = runtime.voice_samples.get(language)
    if sample is None:
        raise HTTPException(status_code=503, detail="The local voice is still loading.")
    return Response(sample, media_type="audio/wav")


def decode_audio(payload, rate):
    import numpy as np

    if (type(rate) is not int or not 16000 <= rate <= 96000 or len(payload) > MAX_AUDIO
            or len(payload) % 2 or not 0 < len(payload) <= rate * 2 * 12):
        raise ValueError("Invalid microphone recording.")
    audio = np.frombuffer(payload, dtype="<i2").astype(np.float32) / 32768
    if rate == 16000:
        return audio

    import av

    # Low-pass filtering before downsampling keeps high-frequency mic noise
    # from folding into the speech band.
    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    frame = av.AudioFrame.from_ndarray(audio.reshape(1, -1), format="flt", layout="mono")
    frame.sample_rate = rate
    frames = resampler.resample(frame) + resampler.resample(None)
    return np.concatenate([item.to_ndarray().ravel() for item in frames]) if frames else audio[:0]


@app.websocket("/ws")
async def conversation(ws: WebSocket):
    origin = ws.headers.get("origin")
    host = ws.headers.get("host")
    if origin and origin not in {f"http://{host}", f"https://{host}", "http://localhost:5173",
                                 "http://127.0.0.1:5173"}:
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        while True:
            raw = await ws.receive_text()
            try:
                turn = json.loads(raw)
                if not isinstance(turn, dict) or turn.get("type") not in ("turn", "correction"):
                    raise ValueError
                source, target, channel = direction(turn.get("languages"), turn.get("speaker"))
                correction = turn["type"] == "correction"
                original = turn.get("text") if correction else None
                if correction and (
                    not isinstance(original, str)
                    or not 0 < len(original.strip()) <= MAX_TRANSCRIPT_LENGTH
                    or not any(char.isalnum() for char in original)
                ):
                    await ws.send_json({"type": "repeat", "message": "Enter a non-empty correction up to 500 characters."})
                    continue
            except ValueError:
                await ws.close(code=1003, reason="Invalid turn metadata")
                return
            payload = None if correction else await ws.receive_bytes()
            pipeline = runtime.pipeline
            if pipeline is None:
                await ws.send_json({"type": "error", "message": runtime.status["message"]})
                continue
            try:
                async with app.state.inference:
                    if correction:
                        original = original.strip()
                    else:
                        audio = decode_audio(payload, turn.get("rate"))
                        await ws.send_json({"type": "state", "state": "Recognising"})
                        original = await asyncio.to_thread(pipeline.recognise, audio, source)
                    await ws.send_json({"type": "state", "state": "Translating"})
                    translated, wav = await asyncio.to_thread(pipeline.render, original, source, target)
                await ws.send_json({"type": "result", "original": original, "translated": translated,
                                    "speaker": turn["speaker"], "channel": channel, "target": target})
                await ws.send_bytes(wav)
            except RepeatTurn as exc:
                await ws.send_json({"type": "repeat", "message": str(exc)})
            except WebSocketDisconnect:
                raise
            except Exception:
                # Avoid logging audio, transcripts, or model exception payloads during conversations.
                log.warning("Conversation processing failed")
                await ws.send_json({"type": "error", "message": (
                    "The turn could not be processed. Resume to retry. Check model status if this continues."
                )})
    except (WebSocketDisconnect, RuntimeError):
        return


dist = Path(__file__).resolve().parent.parent / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
