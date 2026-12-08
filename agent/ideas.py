"""Idea generation: current trends + past performance + variety rules."""
from __future__ import annotations

import itertools
import random
from datetime import date

from . import db, llm
from .config import load_config
from .dedupe import is_duplicate_title
from .log import get_logger
from .schemas import IdeaList

log = get_logger(__name__)


def plan_variants(n: int) -> list[tuple[str, str]]:
    """Pick format/hook pairs, favouring the ones used least recently so videos stay varied."""
    cfg = load_config().production
    recent = db.recent_variants(limit=12)
    recent_formats = [r["format"] for r in recent]
    recent_hooks = [r["hook_style"] for r in recent]

    def by_staleness(options, recent_list):
        # Never-used first, then least recently used. Shuffle ties.
        opts = list(options)
        random.shuffle(opts)
        return sorted(opts, key=lambda o: -(recent_list.index(o) if o in recent_list else 999))

    formats = itertools.cycle(by_staleness(cfg.formats, recent_formats))
    hooks = itertools.cycle(by_staleness(cfg.hook_styles, recent_hooks))
    return [(next(formats), next(hooks)) for _ in range(n)]


def refill(min_backlog: int | None = None) -> int:
    """Top up the idea backlog. Returns number of ideas added."""
    cfg = load_config()
    target = min_backlog or int(cfg.production.idea_backlog_size)
    have = len(db.fresh_ideas())
    if have >= target:
        return 0
    n = target - have + 3  # ask for a few extra; some get filtered as duplicates
    variants = plan_variants(n)
    past = db.all_titles_and_subjects()
    past_titles = "\n".join(f"- {r['title']} ({r['subject']})" for r in past[:150]) or "(none yet)"
    insights = db.active_insights()
    insight_text = "\n".join(f"- {i}" for i in insights) or "(no performance data yet - favour broad, relatable brands)"

    system = (f"You are the head of content for a faceless short-form video channel called "
              f"'{cfg.channel.name}'. Niche: {cfg.channel.niche_description} "
              f"Audience: {cfg.channel.audience}.")

    trends = llm.research(
        prompt=(f"Today is {date.today().isoformat()}. Search the web for what is getting attention right now "
                f"that fits this niche: "
                + (cfg.channel.get("trend_prompt") or
                   "business news, pricing changes, viral products, company strategy stories, "
                   "seasonal shopping behaviour. Return 15 short bullet points, each with the company/product, "
                   "the surprising business angle, and a source URL. Prefer well-known consumer brands "
                   "in the US, UK, Canada and Australia.")),
        system=system, purpose="idea_trends")

    slots = "\n".join(f"{i+1}. format={f}, hook_style={h}" for i, (f, h) in enumerate(variants))
    result = llm.structured(
        prompt=(f"Create {n} original video ideas, one for each slot below (use the given format and hook_style).\n\n"
                f"SLOTS:\n{slots}\n\n"
                f"CURRENT TRENDS (use some, but evergreen ideas are welcome too):\n{trends}\n\n"
                f"WHAT HAS WORKED / NOT WORKED ON OUR CHANNEL:\n{insight_text}\n\n"
                f"ALREADY MADE OR PLANNED - do not repeat these subjects or angles:\n{past_titles}\n\n"
                + (cfg.channel.get("idea_rules") or
                   "Rules: each idea must reveal a genuinely surprising, checkable business insight; "
                   "different companies/industries across ideas; no personal investing or financial advice; "
                   "nothing defamatory; must be explainable in 30-40 seconds.")),
        system=system, schema=IdeaList, purpose="idea_generation", effort=cfg.ai.research_effort)

    added = 0
    allowed_f, allowed_h = set(cfg.production.formats), set(cfg.production.hook_styles)
    for i, idea in enumerate(result.ideas):
        fmt = idea.format if idea.format in allowed_f else variants[i % len(variants)][0]
        hook = idea.hook_style if idea.hook_style in allowed_h else variants[i % len(variants)][1]
        reason = is_duplicate_title(idea.title, idea.subject, db.all_titles_and_subjects(),
                                    int(cfg.production.avoid_same_company_days))
        if reason:
            log.info("Skipping idea '%s': %s", idea.title, reason)
            continue
        db.add_idea(idea.title, idea.subject, idea.angle, fmt, hook, idea.why_now)
        added += 1
    log.info("Added %d new ideas (backlog now %d)", added, len(db.fresh_ideas()))
    return added


def next_idea():
    """Oldest fresh idea, preferring a different format than the last video."""
    ideas = db.fresh_ideas()
    if not ideas:
        refill()
        ideas = db.fresh_ideas()
    if not ideas:
        raise RuntimeError("No ideas available after refill.")
    recent = db.recent_variants(limit=1)
    last_format = recent[0]["format"] if recent else None
    for idea in ideas:
        if idea["format"] != last_format:
            return idea
    return ideas[0]
