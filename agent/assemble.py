"""Builds the final 1080x1920 video with FFmpeg: scene clips -> captions -> voice + ducked music."""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

from . import cards, stock
from .captions import build_ass
from .config import ROOT, load_config
from .log import get_logger
from .media import find_font, run
from .schemas import Script, Visual
from .tts import Speech

log = get_logger(__name__)
FPS = 30
TAIL = 0.7  # seconds of breathing room after the last word


@dataclass
class Timed:
    index: int
    visual: Visual
    start: float
    end: float

    @property
    def dur(self) -> float:
        return self.end - self.start


def scene_timing(script: Script, speech: Speech) -> list[Timed]:
    """Scene boundaries come from the word timings of each scene's first word."""
    counts = [len(s.narration.split()) for s in script.scenes]
    total = speech.duration + TAIL
    starts, k = [], 0
    for c in counts:
        starts.append(speech.words[min(k, len(speech.words) - 1)].start if k else 0.0)
        k += c
    timed = []
    for i, s in enumerate(script.scenes):
        end = starts[i + 1] if i + 1 < len(starts) else total
        timed.append(Timed(i, s.visual, starts[i], max(end, starts[i] + 0.5)))
    return timed


def _render_still(img: Path, dur: float, out: Path) -> None:
    frames = max(1, round(dur * FPS))
    zoom = f"1+0.06*on/{frames}"
    vf = (f"scale=2160:-1,zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d={frames}:s=1080x1920:fps={FPS},setsar=1,format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(img), "-vf", vf, "-frames:v", str(frames),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(out)], "render card")


def _render_stock(clip: Path, dur: float, out: Path) -> None:
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,"
          f"fps={FPS},eq=brightness=-0.05:saturation=1.08,format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", str(clip), "-t", f"{dur:.3f}",
         "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(out)], "render stock")


def _fallback_visual(narration: str) -> Visual:
    words = narration.split()
    return Visual(kind="title", stock_query="", big_text=" ".join(words[:5]), sub_text="",
                  items=[], bars=[], unit="")


def pick_music() -> Path | None:
    m = load_config().music
    folder = ROOT / m.folder
    tracks = [p for p in folder.glob("*") if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg")]
    return random.choice(tracks) if tracks else None


def build(script: Script, speech: Speech, work: Path, video_id: str) -> dict:
    timed = scene_timing(script, speech)
    used: set[str] = set()
    parts, scene_log = [], []
    for t in timed:
        out = work / f"scene_{t.index:02d}.mp4"
        visual = t.visual
        clip = None
        if visual.kind == "stock":
            q = visual.stock_query.strip()
            simpler = " ".join(q.split()[-2:])  # e.g. "busy warehouse store aisle" -> "store aisle"
            for query in dict.fromkeys([q, simpler, q.split()[-1] if q else ""]):
                if query and clip is None:
                    clip = stock.find_clip(query, t.dur, video_id, used)
            if clip is None:
                visual = _fallback_visual(script.scenes[t.index].narration)
        if clip is not None:
            _render_stock(clip, t.dur, out)
            scene_log.append({"scene": t.index, "kind": "stock", "file": clip.name})
        else:
            png = cards.render(visual, work / f"card_{t.index:02d}.png")
            _render_still(png, t.dur, out)
            scene_log.append({"scene": t.index, "kind": visual.kind})
        parts.append(out)

    concat = work / "concat.txt"
    concat.write_text("".join(f"file '{p.name}'\n" for p in parts))
    body = work / "body.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
         "-c", "copy", str(body)], "concat scenes")

    build_ass(speech.words, work / "captions.ass")
    total = speech.duration + TAIL
    music = pick_music()
    final = work / "final.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", "body.mp4", "-i", str(speech.audio.resolve())]
    voice = f"[1:a]aresample=44100,apad=pad_dur={TAIL + 0.3},loudnorm=I=-14:TP=-1.5:LRA=11[voice]"
    if music:
        vol = float(load_config().music.volume)
        cmd += ["-stream_loop", "-1", "-i", str(music.resolve())]
        fc = (f"[0:v]ass=captions.ass[v];{voice};[voice]asplit=2[v1][v2];"
              f"[2:a]aresample=44100,volume={vol},afade=t=in:d=0.5,afade=t=out:st={max(0, total - 1.2):.2f}:d=1.2[m];"
              f"[m][v1]sidechaincompress=threshold=0.04:ratio=6:attack=15:release=350[duck];"
              f"[v2][duck]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc = f"[0:v]ass=captions.ass[v];{voice};[voice]anull[a]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", "final.mp4"]
    _run_in(cmd, work, "final render")
    stock_scenes = [timed[s["scene"]] for s in scene_log if s["kind"] == "stock"]
    cover_at = stock_scenes[0].start + min(1.0, stock_scenes[0].dur / 2) if stock_scenes else None
    cover = make_cover(work, script.thumbnail_text, cover_at)
    log.info("Rendered %s (%.1fs, music=%s)", final, total, music.name if music else "none")
    return {"final": final, "cover": cover, "duration": round(total, 2), "scenes": scene_log,
            "music": music.name if music else None}


def _run_in(cmd: list[str], cwd: Path, what: str) -> None:
    import subprocess
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{what} failed: {proc.stderr[-1500:]}")


def make_cover(work: Path, text: str, at: float | None) -> Path:
    """Cover/thumbnail: a frame from the first stock scene (or a clean background) + big title text."""
    if at is not None:
        frame = work / "cover_frame.jpg"
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(work / "body.mp4"),
             "-frames:v", "1", str(frame)], "extract cover frame")
        img = Image.open(frame).convert("RGB")
    else:
        img, _ = cards._canvas()
        img = ImageEnhance.Brightness(img).enhance(1.6)
    img = ImageEnhance.Brightness(img).enhance(0.55)
    d = ImageDraw.Draw(img)
    v = load_config().visuals
    acc = tuple(int(v.accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    from PIL import ImageFont
    font_path = find_font(v.font_bold, "Black")
    words = text.upper().split()
    lines, cur = [], ""
    size = 150
    font = ImageFont.truetype(font_path, size)
    for w in words:
        trial = (cur + " " + w).strip()
        if font.getlength(trial) <= 940:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    y = 760 - len(lines) * 85
    for i, line in enumerate(lines):
        x = (1080 - font.getlength(line)) / 2
        d.text((x, y + i * 170), line, font=font, fill=acc if i % 2 == 0 else (255, 255, 255),
               stroke_width=8, stroke_fill=(0, 0, 0))
    out = work / "cover.jpg"
    img.save(out, quality=92)
    return out
