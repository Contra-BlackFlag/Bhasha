"""Resolve complete pinned snapshots from disk before accessing the hub."""
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError


def model_snapshot(repo, revision, files, *, directory=None, file_count=0):
    patterns = [*files, *([f"{directory}/**"] if directory else [])]

    def complete(path):
        return all((path / name).is_file() and (path / name).stat().st_size for name in files) and (
            not directory or sum(entry.is_file() for entry in (path / directory).rglob("*")) == file_count
        )

    try:
        cached = Path(snapshot_download(repo, revision=revision, allow_patterns=patterns, local_files_only=True))
        if complete(cached):
            return cached
    except LocalEntryNotFoundError:
        pass
    path = Path(snapshot_download(repo, revision=revision, allow_patterns=patterns, max_workers=8))
    if not complete(path):
        raise LocalEntryNotFoundError(f"Incomplete cache for {repo}")
    return path
