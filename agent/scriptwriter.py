"""Fact research + script writing for one idea."""
from __future__ import annotations

from datetime import date

from . import db, llm
from .config import load_config
from .dedupe import is_duplicate_script
from .log import get_logger
from .schemas import Script

log = get_logger(__name__)

FORMAT_GUIDE = {
    "hidden_strategy": "Reveal a deliberate strategy behind something that looks like a mistake or a gift.",
    "price_breakdown": "Break a familiar price into where the money actually goes, with 2-4 numbers.",
    "rise_and_fall": "A tight mini-story: setup, the decision, the consequence, the lesson.",
    "myth_vs_reality": "State a common belief, then show what actually happens with evidence.",
    "the_math": "Use 2-3 simple calculations that make the business model click.",
    "one_decision": "One specific decision, why it was made, and what it changed.",
}


def format_guide(fmt: str) -> str:
    extra = load_config().production.get("format_guides") or {}
    return extra.get(fmt) or FORMAT_GUIDE.get(fmt, "")

HOOK_GUIDE = {
    "shocking_number": "Open with a specific, surprising number.",
    "question": "Open with a sharp question the viewer can't answer yet.",
    "contrarian_claim": "Open with a bold claim that contradicts common belief.",
    "story_open": "Open mid-action, like the first line of a story.",
    "you_statement": "Open by pointing at something the viewer does ('You've paid for this...').",
}


def word_count(script: Script) -> int:
    return sum(len(s.narration.split()) for s in script.scenes)


def full_text(script: Script) -> str:
    return " ".join(s.narration.strip() for s in script.scenes)


def validate(script: Script) -> list[str]:
    cfg = load_config().production
    problems = []
    wc = word_count(script)
    if wc < cfg.min_words or wc > cfg.max_words:
        problems.append(f"Narration is {wc} words; it must be between {cfg.min_words} and {cfg.max_words}.")
    if len(script.hook.split()) > 14:
        problems.append("Hook is longer than 12 words.")
    if not script.scenes or not script.scenes[0].narration.strip().lower().startswith(
            script.hook.strip().lower()[:20]):
        problems.append("Scene 1 narration must start with the hook text exactly.")
    if not 3 <= len(script.scenes) <= 9:
        problems.append("Use 4-8 scenes.")
    for i, s in enumerate(script.scenes, 1):
        v = s.visual
        if v.kind == "stock" and not v.stock_query.strip():
            problems.append(f"Scene {i} is 'stock' but has no stock_query.")
        if v.kind == "stat" and not v.big_text.strip():
            problems.append(f"Scene {i} is 'stat' but has no big_text.")
        if v.kind == "bars" and len(v.bars) < 2:
            problems.append(f"Scene {i} is 'bars' but has fewer than 2 bars.")
        if v.kind == "list" and len(v.items) < 2:
            problems.append(f"Scene {i} is 'list' but has fewer than 2 items.")
    kinds = {s.visual.kind for s in script.scenes}
    if kinds == {"stock"}:
        problems.append("Use at least one stat, bars, list or title scene for original on-screen data.")
    if not script.sources:
        problems.append("No sources given.")
    return problems


def write_script(idea, video_id: str) -> tuple[Script, str]:
    cfg = load_config()
    ch = cfg.channel
    system = (f"You write scripts for '{ch.name}', a faceless YouTube Shorts / Instagram Reels channel. "
              f"Niche: {ch.niche_description} Voice: {ch.voice_and_pov} Audience: {ch.audience}. "
              f"You never invent facts. Explanations and analysis only - never tell viewers what to invest in.")

    research = llm.research(
        prompt=(f"Today is {date.today().isoformat()}. Research this video idea and collect verified facts.\n"
                f"Title: {idea['title']}\nSubject: {idea['subject']}\nAngle: {idea['angle']}\n\n"
                f"Find 5-8 specific, checkable facts and numbers (prices, dates, percentages, revenue figures) "
                f"from reliable sources ({ch.get('research_sources') or 'company reports, major news outlets, reputable business publications'}). "
                f"For each fact give the source URL. Flag anything that is disputed or outdated. "
                f"If the angle turns out to be false, say so clearly and suggest the accurate angle."),
        system=system, purpose="script_research", video_id=video_id)

    base_prompt = (
        f"Write a 20-45 second vertical video script.\n\n"
        f"IDEA\nTitle: {idea['title']}\nSubject: {idea['subject']}\nAngle: {idea['angle']}\n"
        f"Format: {idea['format']} - {format_guide(idea['format'])}\n"
        f"Hook style: {idea['hook_style']} - {HOOK_GUIDE.get(idea['hook_style'], '')}\n\n"
        f"RESEARCH NOTES (use only these facts; cite them in sources):\n{research}\n\n"
        f"RULES\n"
        f"- Total narration {cfg.production.min_words}-{cfg.production.max_words} words (aim ~85). "
        f"Short spoken sentences. Numbers written as they are spoken naturally ('a dollar fifty').\n"
        f"- Scene 1 starts with the hook, which must grab attention in the first 2 seconds.\n"
        f"- Build curiosity, deliver a clear payoff (the 'aha'), then end with a short call to action "
        f"(follow for more breakdowns, or a question to comment on).\n"
        f"- Have a clear point of view - not a list of trivia.\n"
        f"- Visuals: mix stock clips (generic footage, no logos or brand names in queries) with original "
        f"on-screen data (stat, bars, list, title). At least 2 data scenes.\n"
        f"- If the research shows the angle is wrong, write the accurate version instead.\n"
        f"- YouTube description must end with 'Sources:' and the URLs.\n"
        f"- uses_realistic_ai_imagery is false (we use stock footage and graphics only).\n"
        + "".join(f"- {r}\n" for r in (ch.get("script_rules") or []))
    )

    prompt = base_prompt
    past = db.recent_scripts()
    for attempt in range(1, 4):
        script = llm.structured(prompt=prompt, system=system, schema=Script,
                                purpose="script_writing", video_id=video_id)
        problems = validate(script)
        if not problems and is_duplicate_script(full_text(script), past):
            problems = ["The script is too similar to a previous video. Use a fresh structure and wording."]
        if not problems:
            log.info("Script OK (%d words, %d scenes)", word_count(script), len(script.scenes))
            return script, research
        log.warning("Script attempt %d problems: %s", attempt, problems)
        prompt = base_prompt + "\nYOUR PREVIOUS DRAFT HAD THESE PROBLEMS - FIX THEM:\n- " + "\n- ".join(problems) \
            + "\n\nPREVIOUS DRAFT:\n" + script.model_dump_json()
    raise RuntimeError(f"Could not produce a valid script after 3 attempts: {problems}")
