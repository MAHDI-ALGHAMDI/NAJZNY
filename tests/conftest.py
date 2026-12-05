"""Test media files made on the fly, so tests need no ffmpeg and no downloads."""

import wave

import av
import numpy as np
import pytest


def tone(seconds: float, rate: int) -> np.ndarray:
    """A rising tone: every moment sounds different, so a wrong offset is detectable."""
    t = np.arange(int(seconds * rate)) / rate
    freq = 200 + 20 * t  # Hz, rises over time
    phase = 2 * np.pi * np.cumsum(freq) / rate
    return (0.5 * np.sin(phase)).astype(np.float32)


def write_wav(path, seconds: float, rate: int = 44_100) -> None:
    samples = (tone(seconds, rate) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def write_mp4(path, seconds: float, rate: int = 44_100, video: bool = True) -> None:
    """AAC audio, optionally with a small video track, like a recorded lecture."""
    samples = tone(seconds, rate)
    with av.open(str(path), "w") as out:
        if video:
            v = out.add_stream("mpeg4", rate=5)
            v.width, v.height, v.pix_fmt = 64, 48, "yuv420p"
        a = out.add_stream("aac", rate=rate)
        a.layout = "mono"
        step = 1024
        for i in range(0, len(samples), step):
            block = samples[i:i + step].reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(block, format="flt", layout="mono")
            frame.sample_rate = rate
            frame.pts = i
            for packet in a.encode(frame):
                out.mux(packet)
        for packet in a.encode(None):
            out.mux(packet)
        if video:
            for i in range(int(seconds * 5)):
                img = np.zeros((48, 64, 3), dtype=np.uint8)
                vf = av.VideoFrame.from_ndarray(img, format="rgb24")
                vf.pts = i
                for packet in v.encode(vf):
                    out.mux(packet)
            for packet in v.encode(None):
                out.mux(packet)


def write_audio(path, codec: str, seconds: float, rate: int) -> None:
    """Audio-only file with the given encoder (mp3 via LAME, Opus in mkv)."""
    samples = tone(seconds, rate)
    with av.open(str(path), "w") as out:
        a = out.add_stream(codec, rate=rate)
        a.layout = "mono"
        size = a.codec_context.frame_size or 1024
        fmt = a.codec_context.codec.audio_formats[0].name
        for i in range(0, len(samples), size):
            block = samples[i:i + size]
            block = np.pad(block, (0, size - len(block)))
            if fmt.startswith("s32"):
                data = (block * 2**31 * 0.99).astype(np.int32)
            elif fmt.startswith("s16"):
                data = (block * 32767).astype(np.int16)
            else:
                data = block
            frame = av.AudioFrame.from_ndarray(data.reshape(1, -1), format=fmt, layout="mono")
            frame.sample_rate = rate
            frame.pts = i
            for packet in a.encode(frame):
                out.mux(packet)
        for packet in a.encode(None):
            out.mux(packet)


@pytest.fixture
def mp3_30s(tmp_path):
    path = tmp_path / "lecture.mp3"
    write_audio(path, "libmp3lame", 30, 44_100)
    return path


@pytest.fixture
def opus_mkv_30s(tmp_path):
    path = tmp_path / "lecture.mkv"
    write_audio(path, "libopus", 30, 48_000)
    return path


@pytest.fixture
def wav_30s(tmp_path):
    path = tmp_path / "lecture.wav"
    write_wav(path, 30)
    return path


@pytest.fixture
def mp4_30s(tmp_path):
    path = tmp_path / "lecture.mp4"
    write_mp4(path, 30)
    return path
