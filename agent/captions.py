"""Animated word-by-word captions as an ASS subtitle file (rendered by FFmpeg/libass)."""
from __future__ import annotations

from pathlib import Path

from .config import load_config
from .tts import Word


def _ass_color(hex_color: str) -> str:
    c = hex_color.lstrip("#")
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H00{b}{g}{r}".upper()


def _ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def chunk_words(words: list[Word], max_words: int = 3, max_chars: int = 18) -> list[list[Word]]:
    """Group words into short caption lines; break after punctuation."""
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        text = " ".join(x.text for x in cur)
        if len(cur) >= max_words or len(text) >= max_chars or w.text[-1] in ".!?,;:":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _clean(t: str) -> str:
    return t.replace("{", "(").replace("}", ")").replace("\\", "/")


def build_ass(words: list[Word], out: Path, y: int = 1210,
              title: str | None = None, title_seconds: float = 3.0,
              banner: str | None = None) -> Path:
    """Write captions. Optional `title` = hook text at the top for the first seconds;
    optional `banner` = small text shown the whole time (e.g. a sponsorship disclosure)."""
    v = load_config().visuals
    accent = _ass_color(v.accent)
    white = _ass_color(v.text)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{v.font_bold},92,{white},{white},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1
Style: Title,{v.font_bold},68,{white},{white},&H00000000,&HC8000000,-1,0,0,0,100,100,0,0,3,18,0,8,80,80,0,1
Style: Banner,{v.font_bold},40,{white},{white},&H00000000,&H96000000,-1,0,0,0,100,100,0,0,3,10,0,8,80,80,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    chunks = chunk_words(words)
    for ci, chunk in enumerate(chunks):
        start_chunk = chunk[0].start
        end_chunk = chunk[-1].end
        if ci + 1 < len(chunks) and chunks[ci + 1][0].start - end_chunk < 0.4:
            end_chunk = chunks[ci + 1][0].start  # avoid flicker between close chunks
        for i, w in enumerate(chunk):
            s = start_chunk if i == 0 else w.start
            e = chunk[i + 1].start if i + 1 < len(chunk) else end_chunk
            parts = []
            for j, x in enumerate(chunk):
                word = _clean(x.text.upper())
                if j == i:
                    # active word: accent colour with a quick "pop"
                    parts.append(r"{\c" + accent + r"&\fscx112\fscy112\t(0,90,\fscx100\fscy100)}" + word
                                 + r"{\c" + white + r"&\fscx100\fscy100}")
                else:
                    parts.append(word)
            text = r"{\pos(540," + str(y) + ")}" + " ".join(parts)
            lines.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Cap,,0,0,0,,{text}")
    end_all = words[-1].end if words else 0.0
    if title:
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(title_seconds)},Title,,0,0,0,,"
                     + r"{\pos(540,250)\fad(0,250)}" + _clean(title))
    if banner:
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(end_all + 2)},Banner,,0,0,0,,"
                     + r"{\pos(540,140)}" + _clean(banner))
    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out
