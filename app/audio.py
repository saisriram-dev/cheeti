"""Turn any recording into 16 kHz mono WAV chunks that Sarvam's REST endpoint accepts."""

from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

RATE = 16_000
CHUNK_SECONDS = 28          # Sarvam real-time REST accepts at most 30 s per file
MAX_SECONDS = 5 * 60        # longer notes are refused (too many calls)
MAX_BYTES = 25 * 1024 * 1024
FFMPEG_TIMEOUT_S = 60
log = logging.getLogger("cheeti")


class AudioError(Exception):
    """A recording we could not use. The message is safe to show the user."""


def to_wav(data: bytes, filename: str = "audio") -> bytes:
    """Convert webm / ogg / m4a / mp3 / wav bytes to 16 kHz mono 16-bit WAV with ffmpeg."""
    if not data:
        raise AudioError("That recording was empty. Tap the mic and try again.")
    if len(data) > MAX_BYTES:
        raise AudioError("That recording is too big. Keep voice notes under 5 minutes.")
    suffix = re.sub(r"[^.\w]", "", Path(filename or "audio").suffix)[:8] or ".bin"
    tmp = Path(tempfile.mkdtemp(prefix="cheeti-audio-"))
    try:  # audio is never kept on disk: the folder goes in `finally`, whatever happens
        src, dst = tmp / f"in{suffix}", tmp / "out.wav"
        src.write_bytes(data)
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                   "-i", str(src), "-vn", "-ac", "1", "-ar", str(RATE), "-sample_fmt", "s16",
                   "-f", "wav", str(dst)]
        try:
            done = subprocess.run(command, capture_output=True, timeout=FFMPEG_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.error("ffmpeg could not run: %s", type(exc).__name__)
            raise AudioError("Couldn't read that recording. Try again, or try a sample.") from None
        if done.returncode != 0 or not dst.is_file():
            log.error("ffmpeg failed (%s): %s", done.returncode,
                      done.stderr.decode("utf-8", "replace")[-500:])
            raise AudioError("Couldn't read that recording. Try again, or try a sample.")
        return dst.read_bytes()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def duration_seconds(wav_bytes: bytes) -> float:
    """Length of a WAV in seconds."""
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        return wav.getnframes() / float(wav.getframerate() or 1)


def _wav(frames: bytes, channels: int, width: int, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(frames)
    return out.getvalue()


def split_wav(wav_bytes: bytes, max_seconds: int = CHUNK_SECONDS) -> list[bytes]:
    """Split a WAV into pieces of at most `max_seconds` (one piece if it is short)."""
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
        total = wav.getnframes()
        if total <= max_seconds * rate:
            return [wav_bytes]
        step = max_seconds * rate
        chunks = []
        for _ in range(0, total, step):
            chunks.append(_wav(wav.readframes(step), channels, width, rate))
        return chunks


def prepare(data: bytes, filename: str = "audio") -> list[bytes]:
    """Any recording -> list of 16 kHz mono WAV chunks of at most 28 s."""
    wav_bytes = to_wav(data, filename)
    seconds = duration_seconds(wav_bytes)
    if seconds < 0.3:
        raise AudioError("That recording was too short. Tap the mic and try again.")
    if seconds > MAX_SECONDS:
        raise AudioError("That recording is over 5 minutes. Please keep voice notes shorter.")
    return split_wav(wav_bytes)
