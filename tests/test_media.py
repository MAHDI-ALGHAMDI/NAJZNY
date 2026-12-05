import numpy as np
import pytest

from najizni import media

from .conftest import write_mp4


def similar(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    return float(np.corrcoef(a[:n], b[:n])[0, 1])


def best_lag(chunk: np.ndarray, full: np.ndarray, at: int, search: int = 800) -> int:
    """Offset (in samples) where `chunk` lines up best with `full` around `at`."""
    return max(
        range(-search, search + 1),
        key=lambda lag: float(np.dot(chunk, full[at + lag:at + lag + len(chunk)])),
    )


@pytest.mark.parametrize(
    "name, kind",
    [("a.MP3", "media"), ("b.mkv", "media"), ("c.pdf", "document"),
     ("d.docx", "document"), ("e.exe", "unsupported")],
)
def test_kind_of(name, kind):
    assert media.kind_of(name) == kind


@pytest.mark.parametrize("fixture", ["wav_30s", "mp4_30s"])
def test_duration(fixture, request):
    path = request.getfixturevalue(fixture)
    assert media.duration_seconds(path) == pytest.approx(30, abs=0.2)


@pytest.mark.parametrize("fixture", ["wav_30s", "mp4_30s", "mp3_30s", "opus_mkv_30s"])
def test_chunk_matches_same_part_of_full_decode(fixture, request):
    """Reading 5 s from 17 s must give the same audio as cutting the full decode."""
    path = request.getfixturevalue(fixture)
    full = media.read_audio(path, 0, None)
    assert full.dtype == np.float32
    assert len(full) == pytest.approx(30 * media.SAMPLE_RATE, rel=0.01)

    start, length = 17.0, 5.0
    chunk = media.read_audio(path, start, length)
    assert len(chunk) == int(length * media.SAMPLE_RATE)
    s = int(start * media.SAMPLE_RATE)
    # Lined up within 2 ms (mkv stores times in whole milliseconds).
    lag = best_lag(chunk, full, s)
    assert abs(lag) <= 32
    assert similar(chunk, full[s + lag:s + lag + len(chunk)]) > 0.95


def test_last_chunk_is_short(wav_30s):
    chunk = media.read_audio(wav_30s, 25, 10)
    assert len(chunk) == pytest.approx(5 * media.SAMPLE_RATE, rel=0.01)


def _damage(path, start: float, end: float, seed: int = 1):
    """Scramble bytes in a part of the file, as a bad download or copy would."""
    import random

    data = bytearray(path.read_bytes())
    rng = random.Random(seed)
    for k in range(int(len(data) * start), int(len(data) * end), 37):
        data[k] = rng.randrange(256)
    damaged = path.with_name("damaged" + path.suffix)
    damaged.write_bytes(bytes(data))
    return damaged


def test_damaged_parts_are_skipped_and_timing_kept(tmp_path):
    # Session 03.mp4 stopped at about 40% with "Invalid data found when
    # processing input: 'avcodec_send_packet()'".
    path = tmp_path / "lecture.m4a"
    write_mp4(path, 30, rate=16_000, video=False)
    damaged = _damage(path, 0.45, 0.55)
    full = media.read_audio(damaged, 0, None)
    assert len(full) == pytest.approx(30 * media.SAMPLE_RATE, rel=0.01)
    # A chunk after the damage lines up with the undamaged file.
    after = media.read_audio(damaged, 20, 5)
    clean = media.read_audio(path, 20, 5)
    assert len(after) == len(clean)
    assert similar(after, clean) > 0.95


def test_a_file_damaged_throughout_says_so(tmp_path, monkeypatch):
    path = tmp_path / "lecture.m4a"
    write_mp4(path, 30, rate=16_000, video=False)
    monkeypatch.setattr(media, "MAX_DAMAGED_IN_A_ROW", 3)
    with pytest.raises(media.MediaError, match="damaged"):
        media.read_audio(_damage(path, 0.1, 0.9, seed=2), 0, None)


def test_not_audio(tmp_path):
    bad = tmp_path / "notes.mp3"
    bad.write_text("this is not audio")
    with pytest.raises(media.MediaError):
        media.duration_seconds(bad)
