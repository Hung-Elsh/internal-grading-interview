from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.errors import InvalidInput
from app.services.audio_storage import AudioStorage

M4A = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
MP3 = b"ID3\x04\x00" + b"\x00" * 64


@dataclass
class FakeUpload:
    filename: str | None
    content_type: str | None
    data: bytes
    _pos: int = field(default=0)

    async def read(self, size: int = -1) -> bytes:
        end = len(self.data) if size < 0 else self._pos + size
        chunk, self._pos = self.data[self._pos:end], min(end, len(self.data))
        return chunk


@pytest.mark.parametrize("name,ctype,data", [
    ("a.m4a", "audio/mp4", M4A), ("a.wav", "audio/wav", WAV),
    ("a.webm", "audio/webm", WEBM), ("a.mp3", "audio/mpeg", MP3),
    ("a.m4a", "application/octet-stream", M4A),
])
async def test_valid_formats_are_stored(tmp_path: Path, name: str, ctype: str, data: bytes) -> None:
    stored = await AudioStorage(tmp_path, 1024).save(FakeUpload(name, ctype, data), "Test User")

    assert (tmp_path / stored.file_name).read_bytes() == data
    assert stored.size == len(data) and len(stored.sha256) == 64


@pytest.mark.parametrize("name,ctype,data,message", [
    ("a.exe", "audio/mp4", M4A, "Unsupported audio type"),
    ("a.m4a", "text/html", M4A, "does not match"),
    ("a.m4a", "audio/mp4", b"<html>not audio</html>", "not a valid .m4a"),
    ("a.wav", "audio/wav", M4A, "not a valid .wav"),
    ("a.m4a", "audio/mp4", b"", "empty"),
    ("a.m4a", "audio/mp4", M4A + b"\x00" * 2048, "larger than"),
])
async def test_invalid_uploads_are_rejected_and_leave_no_file(tmp_path: Path, name: str, ctype: str,
                                                              data: bytes, message: str) -> None:
    with pytest.raises(InvalidInput, match=message):
        await AudioStorage(tmp_path, 1024).save(FakeUpload(name, ctype, data), "Test User")

    assert list(tmp_path.iterdir()) == []


def test_delete_missing_file_is_a_no_op(tmp_path: Path) -> None:
    AudioStorage(tmp_path, 1024).delete("nope.m4a")


FIXED_NOW = datetime(2026, 10, 14, 9, 30, 5, tzinfo=UTC)


async def test_file_is_named_after_candidate_and_upload_second(tmp_path: Path) -> None:
    storage = AudioStorage(tmp_path, 1024, clock=lambda: FIXED_NOW)

    stored = await storage.save(FakeUpload("my recording.M4A", "audio/mp4", M4A), "Phạm Đức Anh")

    assert stored.file_name == "pham-duc-anh-20261014093005.m4a"


async def test_same_second_uploads_never_overwrite_each_other(tmp_path: Path) -> None:
    storage = AudioStorage(tmp_path, 1024, clock=lambda: FIXED_NOW)

    names = [(await storage.save(FakeUpload("a.wav", "audio/wav", WAV + bytes([i])), "Lan Pham")).file_name
             for i in range(3)]

    assert names == ["lan-pham-20261014093005.wav", "lan-pham-20261014093005-2.wav",
                     "lan-pham-20261014093005-3.wav"]
    assert len({(tmp_path / n).read_bytes() for n in names}) == 3  # each upload kept its own bytes


async def test_rejected_upload_frees_its_name(tmp_path: Path) -> None:
    storage = AudioStorage(tmp_path, 1024, clock=lambda: FIXED_NOW)
    with pytest.raises(InvalidInput):
        await storage.save(FakeUpload("a.m4a", "audio/mp4", b"not audio"), "Lan Pham")

    stored = await storage.save(FakeUpload("a.m4a", "audio/mp4", M4A), "Lan Pham")

    assert stored.file_name == "lan-pham-20261014093005.m4a"
