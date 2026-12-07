"""Daily status summary (sent to Telegram)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db


def summary_text() -> str:
    pending = db.videos_with_status("pending_review")
    approved = db.videos_with_status("approved")
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
    with db.connect() as c:
        failed = c.execute("SELECT COUNT(*) FROM videos WHERE status='failed' AND created_at>=?",
                           (week_ago,)).fetchone()[0]
    costs = db.costs_since(week_ago)
    total = sum(r["usd"] or 0 for r in costs)
    lines = [f"📋 Daily summary - {datetime.now().strftime('%a %d %b')}",
             f"Waiting for your review: {len(pending)}"]
    lines += [f"  • {r['id']}: {r['title']}" for r in pending[:10]]
    lines.append(f"Approved, queued to post: {len(approved)}")
    if failed:
        lines.append(f"Failed in the last 7 days: {failed} (see logs/agent.log)")
    clips_pending = [r for r in pending if (r["kind"] or "") == "clip"]
    if clips_pending:
        lines.append(f"(of which clips: {len(clips_pending)})")
    earned = db.payouts_since(week_ago)
    lines.append(f"Clipping payouts logged, last 7 days: ${earned:.2f}")
    lines.append(f"Costs, last 7 days: ${total:.2f}")
    lines += [f"  • {r['service']}: ${r['usd']:.2f}" for r in costs]
    return "\n".join(lines)
