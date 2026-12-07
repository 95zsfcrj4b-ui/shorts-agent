"""Text-to-speech with word-level timings (needed for animated captions and scene timing).

Every provider returns: audio file path + list of (word, start_sec, end_sec), where the
words are exactly `text.split()` in order.
"""
from __future__ import annotations

import base64
import html
import subprocess
from dataclasses import dataclass
from pathlib import Path

import requests

from . import db
from .config import load_config, secret
from .log import get_logger
from .media import duration, run
from .retry import check_response, retry

log = get_logger(__name__)


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Speech:
    audio: Path
    words: list[Word]
    duration: float


def synthesize(text: str, out_dir: Path, video_id: str | None = None, provider: str | None = None) -> Speech:
    cfg = load_config().tts
    provider = provider or cfg.provider
    log.info("TTS via %s (%d chars)", provider, len(text))
    if provider == "google":
        return _google(text, out_dir, cfg, video_id)
    if provider == "elevenlabs":
        return _elevenlabs(text, out_dir, cfg, video_id)
    if provider == "espeak":
        return _espeak(text, out_dir)
    raise ValueError(f"Unknown tts.provider '{provider}'")


# ---------------- Google Cloud Text-to-Speech ----------------

@retry()
def _google_request(body: dict, key: str) -> dict:
    resp = requests.post("https://texttospeech.googleapis.com/v1beta1/text:synthesize",
                         params={"key": key}, json=body, timeout=120)
    return check_response(resp, "Google TTS").json()


def _google(text: str, out_dir: Path, cfg, video_id) -> Speech:
    key = secret("GOOGLE_TTS_API_KEY")
    tokens = text.split()
    ssml = "<speak>" + " ".join(f'<mark name="w{i}"/>{html.escape(t)}' for i, t in enumerate(tokens)) + "</speak>"
    body = {
        "input": {"ssml": ssml},
        "voice": {"languageCode": cfg.google_voice[:5], "name": cfg.google_voice},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": float(cfg.google_speaking_rate),
                        "sampleRateHertz": 44100},
        "enableTimePointing": ["SSML_MARK"],
    }
    data = _google_request(body, key)
    audio = out_dir / "voice.mp3"
    audio.write_bytes(base64.b64decode(data["audioContent"]))
    total = duration(audio)
    starts = {int(tp["markName"][1:]): float(tp.get("timeSeconds", 0.0)) for tp in data.get("timepoints", [])}
    words = _from_starts(tokens, starts, total)
    rate = load_config().costs.google_tts_per_mchar
    db.add_cost("google_tts", len(ssml) / 1e6 * rate, units=len(ssml), unit_label="chars", video_id=video_id,
                note="estimate; first 1M chars/month free")
    return Speech(audio, words, total)


def _from_starts(tokens: list[str], starts: dict[int, float], total: float) -> list[Word]:
    if len(starts) < len(tokens) * 0.8:
        log.warning("TTS returned few timepoints (%d/%d); estimating timings", len(starts), len(tokens))
        return estimate_timings(tokens, total)
    # fill gaps by interpolation
    filled = []
    last = 0.0
    for i in range(len(tokens)):
        last = starts.get(i, last)
        filled.append(last)
    words = []
    for i, t in enumerate(tokens):
        end = filled[i + 1] if i + 1 < len(tokens) else total
        words.append(Word(t, filled[i], max(end, filled[i] + 0.05)))
    return words


# ---------------- ElevenLabs ----------------

@retry()
def _eleven_request(voice_id: str, body: dict, key: str) -> dict:
    resp = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
                         headers={"xi-api-key": key}, json=body, timeout=180)
    return check_response(resp, "ElevenLabs TTS").json()


def _elevenlabs(text: str, out_dir: Path, cfg, video_id) -> Speech:
    key = secret("ELEVENLABS_API_KEY")
    if not cfg.elevenlabs_voice_id:
        raise ValueError("Set tts.elevenlabs_voice_id in config.yaml")
    data = _eleven_request(cfg.elevenlabs_voice_id, {"text": text, "model_id": cfg.elevenlabs_model}, key)
    audio = out_dir / "voice.mp3"
    audio.write_bytes(base64.b64decode(data["audio_base64"]))
    total = duration(audio)
    al = data.get("alignment") or {}
    chars = al.get("characters", [])
    cstarts = al.get("character_start_times_seconds", [])
    cends = al.get("character_end_times_seconds", [])
    tokens = text.split()
    words: list[Word] = []
    i = 0
    for tok in tokens:
        while i < len(chars) and chars[i].isspace():
            i += 1
        if i >= len(chars):
            break
        start = cstarts[i]
        j = min(i + len(tok) - 1, len(chars) - 1)
        words.append(Word(tok, start, cends[j]))
        i = j + 1
    if len(words) != len(tokens):
        words = estimate_timings(tokens, total)
    rate = load_config().costs.elevenlabs_per_kchar
    db.add_cost("elevenlabs", len(text) / 1000 * rate, units=len(text), unit_label="chars", video_id=video_id)
    return Speech(audio, words, total)


# ---------------- espeak (offline, robotic - testing only) ----------------

def _espeak(text: str, out_dir: Path) -> Speech:
    wav = out_dir / "voice.wav"
    subprocess.run(["espeak-ng", "-s", "165", "-w", str(wav), text], check=True)
    audio = out_dir / "voice.mp3"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ar", "44100", str(audio)], "espeak convert")
    total = duration(audio)
    return Speech(audio, estimate_timings(text.split(), total), total)


def estimate_timings(tokens: list[str], total: float) -> list[Word]:
    """Spread words over the audio proportionally to their length (+ pauses at punctuation)."""
    weights = [len(t) + 2 + (4 if t[-1] in ".!?" else 2 if t[-1] in ",;:" else 0) for t in tokens]
    scale = (total * 0.97) / sum(weights)
    words, t = [], 0.05
    for tok, w in zip(tokens, weights):
        d = w * scale
        words.append(Word(tok, t, t + d * 0.92))
        t += d
    return words
