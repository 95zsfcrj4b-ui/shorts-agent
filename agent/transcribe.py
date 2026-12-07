"""Speech-to-text with word timings (faster-whisper, runs locally, free) + loudness peaks."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .config import load_config
from .log import get_logger
from .tts import Word

log = get_logger(__name__)


def transcribe(media: Path) -> dict:
    """Returns {"segments": [[start, end, text], ...], "words": [[text, start, end], ...]}. Cached."""
    cache = media.with_suffix(".transcript.json")
    if cache.exists():
        return json.loads(cache.read_text())
    from faster_whisper import WhisperModel  # heavy import; only when needed

    model_name = load_config().clipping.transcribe_model
    log.info("Transcribing %s with %s (this can take a while for long streams)", media.name, model_name)
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(str(media), word_timestamps=True, vad_filter=True)
    segs, words = [], []
    for s in segments:
        segs.append([round(s.start, 2), round(s.end, 2), s.text.strip()])
        for w in s.words or []:
            text = w.word.strip()
            if text:
                words.append([text, round(w.start, 2), round(w.end, 2)])
    data = {"segments": segs, "words": words}
    cache.write_text(json.dumps(data))
    log.info("Transcribed %d segments / %d words", len(segs), len(words))
    return data


def words_between(data: dict, start: float, end: float) -> list[Word]:
    """Words inside [start, end], with times shifted so the clip starts at 0."""
    return [Word(t, max(0.0, s - start), max(0.05, e - start)) for t, s, e in data["words"]
            if s >= start - 0.05 and e <= end + 0.05]


def loud_moments(media: Path, top: int = 30) -> list[int]:
    """Seconds with the loudest audio (shouting, laughing, hype) - hints for the clip picker."""
    import numpy as np

    proc = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(media), "-ac", "1", "-ar", "8000",
                           "-f", "s16le", "-"], capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        return []
    audio = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)
    secs = len(audio) // 8000
    if secs < 5:
        return []
    rms = np.sqrt((audio[: secs * 8000].reshape(secs, 8000) ** 2).mean(axis=1) + 1e-9)
    # compare each second to its surroundings so a generally loud stream doesn't dominate
    kernel = np.ones(31) / 31
    baseline = np.convolve(rms, kernel, mode="same") + 1e-9
    ratio = rms / baseline
    picks: list[int] = []
    for idx in np.argsort(-ratio):
        if all(abs(int(idx) - p) > 20 for p in picks):
            picks.append(int(idx))
        if len(picks) >= top:
            break
    return sorted(picks)
