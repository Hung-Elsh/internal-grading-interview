"""Validated, size-limited storage for uploaded audio answers on the local volume."""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.errors import InvalidInput, NotFound
from app.core.text import slugify

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024


class UploadedFile(Protocol):
    filename: str | None
    content_type: str | None

    async def read(self, size: int = -1) -> bytes: ...


def _is_m4a(head: bytes) -> bool:
    return head[4:8] == b"ftyp"


def _is_mp3(head: bytes) -> bool:
    return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)


def _is_wav(head: bytes) -> bool:
    return head[:4] == b"RIFF" and head[8:12] == b"WAVE"


def _is_webm(head: bytes) -> bool:
    return head[:4] == b"\x1a\x45\xdf\xa3"


# extension -> (accepted content types, signature check on the first bytes)
FORMATS = {
    ".m4a": ({"audio/mp4", "audio/x-m4a", "audio/m4a"}, _is_m4a),
    ".mp3": ({"audio/mpeg", "audio/mp3"}, _is_mp3),
    ".wav": ({"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"}, _is_wav),
    ".webm": ({"audio/webm", "video/webm"}, _is_webm),
}
GENERIC_CONTENT_TYPES = {"application/octet-stream", ""}


@dataclass(frozen=True)
class StoredAudio:
    file_name: str  # relative to the storage dir; this is what answers.audio_path stores
    size: int
    sha256: str


class AudioStorage:
    """Files are named <candidate-name>-<YYYYMMDDHHMMSS UTC>.<ext>; a same-second clash gets -2, -3, ..."""

    MAX_NAME_ATTEMPTS = 100

    def __init__(self, root: Path, max_bytes: int,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.root = root
        self.max_bytes = max_bytes
        self.clock = clock

    def _open_new_file(self, owner_name: str, extension: str) -> tuple[str, BinaryIO]:
        """Exclusive create ('xb'): an existing recording is never overwritten."""
        stem = f"{slugify(owner_name) or 'candidate'}-{self.clock():%Y%m%d%H%M%S}"
        for attempt in range(1, self.MAX_NAME_ATTEMPTS + 1):
            file_name = f"{stem}{'' if attempt == 1 else f'-{attempt}'}{extension}"
            try:
                return file_name, (self.root / file_name).open("xb")
            except FileExistsError:
                continue
        raise OSError(f"No free file name for {stem}{extension}")

    def extension_for(self, upload: UploadedFile) -> str:
        extension = Path(upload.filename or "").suffix.lower()
        if extension not in FORMATS:
            raise InvalidInput(f"Unsupported audio type; use one of {', '.join(sorted(FORMATS))}")
        content_type = (upload.content_type or "").split(";")[0].strip().lower()
        if content_type not in FORMATS[extension][0] | GENERIC_CONTENT_TYPES:
            raise InvalidInput(f"Content type {content_type!r} does not match {extension}")
        return extension

    async def save(self, upload: UploadedFile, owner_name: str) -> StoredAudio:
        """Stream to a new file named after the candidate, enforcing the size limit and file signature."""
        extension = self.extension_for(upload)
        self.root.mkdir(parents=True, exist_ok=True)
        file_name, handle = self._open_new_file(owner_name, extension)
        digest, size = hashlib.sha256(), 0
        try:
            with handle:
                while chunk := await upload.read(CHUNK_SIZE):
                    if size == 0 and not FORMATS[extension][1](chunk[:16]):
                        raise InvalidInput(f"File content is not a valid {extension} recording")
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise InvalidInput(f"Audio file is larger than {self.max_bytes // (1024 * 1024)} MB")
                    digest.update(chunk)
                    handle.write(chunk)
            if size == 0:
                raise InvalidInput("Audio file is empty")
        except (InvalidInput, OSError):
            self.delete(file_name)
            raise
        return StoredAudio(file_name, size, digest.hexdigest())

    def path_for(self, file_name: str) -> Path:
        """Resolve a stored file, refusing anything outside the storage root (path traversal)."""
        root = self.root.resolve()
        candidate = (root / file_name).resolve()
        if candidate.parent != root or not candidate.is_file():
            raise NotFound("Recording not found")
        return candidate

    def delete(self, file_name: str) -> None:
        try:
            (self.root / file_name).unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not delete audio file %s: %s", file_name, exc)
