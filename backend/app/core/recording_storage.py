"""Opaque, private recording paths shared by intake and local media preparation."""
from pathlib import Path
import re

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from app.config import settings


def recording_root() -> Path:
    configured = Path(settings.recording_storage_dir).expanduser()
    if not configured.is_absolute():
        configured = Path(__file__).resolve().parents[2] / configured
    root = configured.resolve()
    if root == root.parent or root == Path(__file__).resolve().parents[2]:
        raise ValueError("Choose a dedicated private recording directory")
    return root


def recording_path(root: Path, storage_key: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:mp4|webm)", storage_key):
        raise ValueError("Invalid opaque recording key")
    target = (root / storage_key).resolve()
    if target.parent != root:
        raise ValueError("Recording path leaves the private directory")
    return target


def prepared_media_path(root: Path, storage_key: str) -> Path:
    recording_path(root, storage_key)
    parent = (root / "derived").resolve()
    if parent.parent != root:
        raise ValueError("Prepared-media parent leaves the private directory")
    target = (parent / storage_key.split(".", 1)[0]).resolve()
    if target.parent != parent:
        raise ValueError("Prepared-media path leaves the private directory")
    return target


def stream_private_recording(path: Path, range_header: str | None):
    """Stream byte ranges so browsers can seek without downloading the whole file."""
    try:
        size = path.stat().st_size
    except OSError:
        raise HTTPException(404, "Recording file is not available") from None
    if not size:
        raise HTTPException(404, "Recording file is not available")
    first, last, status = 0, size - 1, 200
    headers = {
        "Accept-Ranges": "bytes", "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
    }
    if range_header:
        match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", range_header.strip())
        if match and match[1]:
            first = int(match[1])
            last = min(last, int(match[2])) if match[2] else last
        elif match and match[2] and int(match[2]) > 0:
            first = max(0, size - int(match[2]))
        else:
            first = size
        if first > last:
            raise HTTPException(416, "Invalid recording range", headers={**headers, "Content-Range": f"bytes */{size}"})
        status = 206
        headers["Content-Range"] = f"bytes {first}-{last}/{size}"
    length = last - first + 1
    headers["Content-Length"] = str(length)

    def read():
        with path.open("rb") as source:
            source.seek(first)
            remaining = length
            while remaining:
                data = source.read(min(128 * 1024, remaining))
                if not data:
                    break
                yield data
                remaining -= len(data)

    return StreamingResponse(read(), status_code=status, headers=headers,
                             media_type="video/mp4" if path.suffix == ".mp4" else "video/webm")
