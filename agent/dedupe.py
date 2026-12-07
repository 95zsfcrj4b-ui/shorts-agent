"""Near-duplicate detection so the channel never repeats itself."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

STOP = set("""a an the and or but of to in on for with at by from is are was were be been it its this that
these those you your we our they their how why what when who which as into than then so just very
really does do did make makes made""".split())


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9$%']+", text.lower()) if w not in STOP and len(w) > 1}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def shingles(text: str, n: int = 4) -> set[tuple]:
    words = re.findall(r"[a-z0-9$%']+", text.lower())
    return {tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def is_duplicate_title(title: str, subject: str, past: list, same_subject_days: int,
                       threshold: float = 0.5) -> str | None:
    """Return a reason string if the idea is too close to something we already made/planned."""
    t = tokens(title)
    cutoff = datetime.now(timezone.utc) - timedelta(days=same_subject_days)
    for row in past:
        if jaccard(t, tokens(row["title"])) >= threshold:
            return f"too similar to '{row['title']}'"
        if subject and row["subject"] and subject.strip().lower() == row["subject"].strip().lower():
            try:
                created = datetime.fromisoformat(row["created_at"])
            except (TypeError, ValueError):
                created = datetime.now(timezone.utc)
            if created >= cutoff:
                return f"'{subject}' already covered in the last {same_subject_days} days"
    return None


def is_duplicate_script(text: str, past_scripts: list[str], threshold: float = 0.25) -> bool:
    s = shingles(text)
    return any(jaccard(s, shingles(p)) >= threshold for p in past_scripts if p)
