import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from huggingface_hub.errors import LocalEntryNotFoundError

from backend.assets import model_snapshot


class SnapshotTests(unittest.TestCase):
    def test_complete_cache_avoids_network(self):
        with tempfile.TemporaryDirectory() as cache:
            (Path(cache) / "model.bin").write_bytes(b"checkpoint")
            with patch("backend.assets.snapshot_download", return_value=cache) as download:
                self.assertEqual(model_snapshot("model", "revision", ["model.bin"]), Path(cache))
                download.assert_called_once_with("model", revision="revision",
                                                 allow_patterns=["model.bin"], local_files_only=True)

    def test_incomplete_cache_is_not_accepted_as_ready(self):
        with tempfile.TemporaryDirectory() as cache:
            with patch("backend.assets.snapshot_download", return_value=cache) as download:
                with self.assertRaises(LocalEntryNotFoundError):
                    model_snapshot("model", "revision", ["model.bin"])
                self.assertEqual(download.call_count, 2)
