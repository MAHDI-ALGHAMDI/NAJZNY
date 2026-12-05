"""Audio and video decoding with PyAV (ffmpeg's libraries, bundled in the wheel).

Using PyAV means users do not have to install ffmpeg themselves. Audio is read
one chunk at a time, so a 4-hour video never has to fit in memory: only the
chunk being transcribed is decoded (about 38 MB for 10 minutes).
"""

from __future__ import annotations

import logging
from pathlib import Path

import av
import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000  # what Whisper expects: 16 kHz mono float32
PREROLL_SECONDS = 1.0
# Damaged pieces are skipped one by one; this many in a row (roughly 5 to 15
# seconds of audio) means the rest of the file cannot be read.
MAX_DAMAGED_IN_A_ROW = 200

AUDIO_VIDEO_EXTS = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
    ".mp4", ".mkv", ".mov", ".avi", ".webm",
}
DOCUMENT_EXTS = {".txt", ".md", ".pdf", ".docx"}


class MediaError(Exception):
    """A file that cannot be read as audio."""


def kind_of(path: str | Path) -> str:
    """'media', 'document', or 'unsupported', from the file extension."""
    ext = Path(path).suffix.lower()
    if ext in AUDIO_VIDEO_EXTS:
        return "media"
    if ext in DOCUMENT_EXTS:
        return "document"
    return "unsupported"


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _packet_seconds(packet) -> float:
    if packet.duration and packet.time_base:
        return float(packet.duration * packet.time_base)
    return 0.0


def _open(path: str | Path):
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError) as exc:
        raise MediaError(f"Cannot open {Path(path).name}: {exc}") from exc
    if not container.streams.audio:
        container.close()
        raise MediaError(f"{Path(path).name} has no audio track.")
    return container


def duration_seconds(path: str | Path) -> float:
    """Length of the audio in seconds."""
    with _open(path) as container:
        if container.duration:
            return container.duration / av.time_base
        stream = container.streams.audio[0]
        if stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    # No length in the header (rare): decode everything and count.
    return len(read_audio(path, 0.0, None)) / SAMPLE_RATE


def read_audio(path: str | Path, start: float, length: float | None) -> np.ndarray:
    """Decode `length` seconds from `start` as 16 kHz mono float32.

    `length=None` reads to the end. Seeking jumps near `start` and then
    trims, so a chunk in the middle of a long file is fast to read.
    """
    want = None if length is None else round(length * SAMPLE_RATE)
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    pieces: list[np.ndarray] = []
    have = 0
    # Samples of output still to drop to reach `start`; set from the first
    # decoded frame's timestamp, after the seek.
    to_skip: int | None = None

    with _open(path) as container:
        stream = container.streams.audio[0]
        # Times are measured from the stream's first sample. MP3 files, for
        # example, often start at 25 ms rather than 0 because of encoder delay.
        origin = 0.0
        if stream.start_time is not None and stream.time_base:
            origin = float(stream.start_time * stream.time_base)
        if start > 0 and stream.time_base:
            # Seek a little early: compressed formats (AAC, MP3) decode the
            # first frames after a jump imperfectly. Those frames fall inside
            # the part that is skipped below.
            target = origin + max(0.0, start - PREROLL_SECONDS)
            container.seek(int(target / stream.time_base), stream=stream, backward=True)

        def add(samples: np.ndarray) -> bool:
            nonlocal have, to_skip
            if to_skip:
                drop = min(to_skip, len(samples))
                samples = samples[drop:]
                to_skip -= drop
            if samples.size:
                pieces.append(samples)
                have += samples.size
            return want is not None and have >= want

        def take(frames) -> bool:
            return any(add(out.to_ndarray().reshape(-1)) for out in frames)

        done = False
        damaged = in_a_row = 0
        last_length = 0.0  # seconds in the last good packet, for damaged ones without a length
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.FFmpegError:
                # A damaged piece of the recording (a bad download or copy).
                # The decoder reports it in several ways ("Invalid data
                # found", "Operation not permitted", ...).
                # Keep going, with silence in its place so later timestamps
                # stay right, unless the whole file seems to be damaged.
                damaged += 1
                in_a_row += 1
                if in_a_row > MAX_DAMAGED_IN_A_ROW:
                    raise MediaError(
                        f"{Path(path).name} is damaged and cannot be read from "
                        f"{_clock(start + have / SAMPLE_RATE)}.") from None
                length = _packet_seconds(packet) or last_length
                silence = np.zeros(round(length * SAMPLE_RATE), dtype=np.int16)
                if to_skip is not None and length and add(silence):
                    done = True
                    break
                continue
            in_a_row = 0
            last_length = _packet_seconds(packet) or sum(
                f.samples / f.sample_rate for f in frames if f.sample_rate) or last_length
            for frame in frames:
                if to_skip is None:
                    t = float(frame.pts * frame.time_base) - origin if frame.pts is not None else 0.0
                    to_skip = max(0, round((start - t) * SAMPLE_RATE))
                if take(resampler.resample(frame)):
                    done = True
                    break
            if done:
                break
        if not done:
            take(resampler.resample(None))  # flush the resampler
        if damaged:
            log.warning("%s: skipped %d damaged audio packet(s) after %s",
                        Path(path).name, damaged, _clock(start))

    if not pieces:
        return np.zeros(0, dtype=np.float32)
    audio = np.concatenate(pieces)
    if want is not None:
        audio = audio[:want]
    return audio.astype(np.float32) / 32768.0
