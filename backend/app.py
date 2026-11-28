import asyncio
import errno
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError
from requests.exceptions import RequestException

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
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
        self.task = None

    def start(self):
        if self.pipeline is not None or (self.task is not None and not self.task.done()):
            return False
        self.status = {"state": "loading", "message": "Preparing speech models…"}
        self.task = asyncio.create_task(self.load())
        return True

    async def load(self):
        start = monotonic()
        self.voice_samples = {}
        try:
            threads = int(os.getenv("CPU_THREADS", "4"))
            if not 1 <= threads <= 32:
                raise ValueError("CPU_THREADS must be between 1 and 32")
            components = []
            for index, (name, factory) in enumerate((
                ("neural voices", NeuralVoices), ("English recognition", Whisper),
                ("Hindi and Marathi recognition", IndicSpeech), ("translation", NLLB),
            ), 1):
                self.status = {"state": "loading", "step": index, "total": 4,
                               "message": f"Step {index} of 4 · Preparing {name}…"}
                components.append(await asyncio.to_thread(factory, threads))
            speech, english, indic, translation = components
            self.pipeline = Pipeline(SignalCheck(), ConversationRecognition(english, indic), translation,
                                     LlamaContext(os.getenv("LLAMA_URL", ""), os.getenv("LLAMA_SCOPE", "mixed")), speech)
            self.voice_samples = speech.samples
            self.status = {"state": "ready", "message": "Offline models ready",
                           "elapsed_seconds": round(monotonic() - start, 2)}
        except Exception as exc:
            log.exception("Model initialisation failed")
            if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
                message = "Model storage is full. Free space for the Docker model volume, then retry."
            elif os.getenv("HF_HUB_OFFLINE", "0").upper() in {"1", "ON", "YES", "TRUE"} and isinstance(exc, LocalEntryNotFoundError):
                message = "The offline model cache is incomplete. Start once with HF_HUB_OFFLINE=0 and internet access."
            elif isinstance(exc, HfHubHTTPError) and exc.response is not None and exc.response.status_code in (401, 403, 404):
                message = "A model download is unavailable or blocked. Check Docker logs and the pinned model repository, then retry."
            elif isinstance(exc, (LocalEntryNotFoundError, HfHubHTTPError, RequestException)):
                message = "A model download failed. Check Docker's internet access to Hugging Face, then retry."
            else:
                message = "Model initialisation failed. Check Docker logs for the model or configuration error, then retry."
            self.status = {"state": "error", "message": message}


runtime = Runtime()


@asynccontextmanager
async def lifespan(app):
    app.state.inference = asyncio.Lock()
    runtime.start()
    try:
        yield
    finally:
        if runtime.task is not None:
            runtime.task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/models")
def readiness():
    return runtime.status


def trusted_origin(origin, host):
    return origin in {f"http://{host}", f"https://{host}", "http://localhost:5173",
                      "http://127.0.0.1:5173"}


@app.post("/api/models/retry", status_code=202)
async def retry_models(request: Request):
    if not trusted_origin(request.headers.get("origin"), request.headers.get("host")):
        raise HTTPException(status_code=403, detail="Retry must be initiated from the app.")
    if not runtime.start():
        raise HTTPException(status_code=409, detail="Models are already loading or ready.")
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
    if origin and not trusted_origin(origin, host):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        while True:
            message = await asyncio.wait_for(ws.receive(), timeout=15)
            if message["type"] == "websocket.disconnect":
                return
            try:
                raw = message.get("text")
                if raw is None or len(raw) > 4096:
                    raise ValueError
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
            payload = None
            if not correction:
                message = await asyncio.wait_for(ws.receive(), timeout=5)
                if message["type"] == "websocket.disconnect":
                    return
                payload = message.get("bytes")
                if payload is None:
                    await ws.close(code=1003, reason="Expected microphone audio")
                    return
            pipeline = runtime.pipeline
            if pipeline is None:
                await ws.send_json({"type": "error", "message": runtime.status["message"]})
                continue
            try:
                try:
                    await asyncio.wait_for(app.state.inference.acquire(), timeout=8)
                except TimeoutError:
                    await ws.send_json({"type": "repeat", "message": "The model server is busy. Please repeat in a moment."})
                    continue
                try:
                    if correction:
                        original = original.strip()
                    else:
                        audio = decode_audio(payload, turn.get("rate"))
                        await ws.send_json({"type": "state", "state": "Recognising"})
                        original = await asyncio.to_thread(pipeline.recognise, audio, source)
                    await ws.send_json({"type": "state", "state": "Translating"})
                    translated, wav = await asyncio.to_thread(pipeline.render, original, source, target)
                finally:
                    app.state.inference.release()
                await ws.send_json({"type": "result", "original": original, "translated": translated,
                                    "speaker": turn["speaker"], "channel": channel, "target": target})
                await ws.send_bytes(wav)
            except RepeatTurn as exc:
                retry = {"type": "repeat", "message": str(exc)}
                if original:
                    retry.update(original=original, translated="", speaker=turn["speaker"],
                                 channel=channel, target=target)
                await ws.send_json(retry)
            except WebSocketDisconnect:
                raise
            except Exception:
                # Avoid logging audio, transcripts, or model exception payloads during conversations.
                log.warning("Conversation processing failed")
                await ws.send_json({"type": "error", "message": (
                    "The turn could not be processed. Resume to retry. Check model status if this continues."
                )})
    except TimeoutError:
        await ws.close(code=1008, reason="Turn timed out")
    except (WebSocketDisconnect, RuntimeError):
        return


dist = Path(__file__).resolve().parent.parent / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
