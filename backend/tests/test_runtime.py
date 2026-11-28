import asyncio
import errno
import io
import json
import unittest
from unittest.mock import patch

from huggingface_hub.errors import LocalEntryNotFoundError

from backend.app import Runtime
from backend.models import LlamaContext


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_is_nonblocking_and_retry_is_single_flight(self):
        runtime = Runtime()
        started = asyncio.Event()
        release = asyncio.Event()

        async def load():
            started.set()
            await release.wait()
            runtime.status = {"state": "error"}

        with patch.object(runtime, "load", side_effect=load):
            self.assertTrue(runtime.start())
            await started.wait()
            self.assertFalse(runtime.start())
            release.set()
            await runtime.task
            self.assertTrue(runtime.start())
            await runtime.task

    async def test_storage_failure_explains_how_to_recover(self):
        runtime = Runtime()
        with patch("backend.app.NeuralVoices", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertLogs("uvicorn.error", level="ERROR"):
                await runtime.load()
        self.assertEqual(runtime.status["state"], "error")
        self.assertIn("Free space", runtime.status["message"])
        self.assertIsNone(runtime.pipeline)
        self.assertEqual(runtime.voice_samples, {})

    async def test_missing_offline_models_are_reported(self):
        runtime = Runtime()
        with patch.dict("os.environ", {"HF_HUB_OFFLINE": "1"}):
            with patch("backend.app.NeuralVoices", side_effect=LocalEntryNotFoundError("missing")):
                with self.assertLogs("uvicorn.error", level="ERROR"):
                    await runtime.load()
        self.assertIn("offline model cache is incomplete", runtime.status["message"])

    async def test_optional_model_scope_and_invalid_endpoint_fallback(self):
        with patch("backend.models.urllib.request.urlopen") as request:
            self.assertIsNone(LlamaContext("http://127.0.0.1/v1").contextual_translation(
                "आज मीटिंग है", "hi", "en"))
            self.assertIsNone(LlamaContext("invalid", "all").contextual_translation(
                "आज मीटिंग है", "hi", "en"))
            request.assert_not_called()
            request.return_value = io.BytesIO(json.dumps({
                "choices": [{"message": {"content": "The meeting is today."}}]
            }).encode())
            self.assertEqual(LlamaContext("http://127.0.0.1/v1", "all").contextual_translation(
                "आज मीटिंग है", "hi", "en"), "The meeting is today.")
