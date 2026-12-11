"""Turns structured feedback (rating + tags + free-text note) into bounded preference updates."""
import re
from .profile import LABELS
from .safety import scrub

# tag -> (preference, direction, plain-English reason shown to the user)
TAGS = {
    "too_long": ("chunk", -1, "tasks felt too long"),
    "too_short": ("chunk", +1, "tasks felt too short"),
    "too_easy": ("challenge", +1, "material felt too easy"),
    "too_hard": ("challenge", -1, "material felt too hard"),
    "more_practice": ("practice", +1, "you wanted more practice"),
    "more_theory": ("practice", -1, "you wanted more explanation"),
    "too_detailed": ("detail", -1, "instructions were too wordy"),
    "need_detail": ("detail", +1, "you wanted more detailed guidance"),
    "too_many_questions": ("questions", -1, "too many questions up front"),
    "want_examples": ("examples", +1, "you wanted more worked examples"),
    "too_many_examples": ("examples", -1, "there were too many examples"),
}
MENU = list(TAGS)
KEYWORDS = {
    "too_long": r"too long|lengthy|exhausting|tiring",
    "too_short": r"too short|too brief",
    "too_easy": r"too easy|trivial|boring",
    "too_hard": r"too hard|too difficult|overwhelm",
    "more_practice": r"more practice|more problems|more exercises",
    "more_theory": r"more theory|more explanation|explain more",
    "too_detailed": r"too wordy|too detailed|too much text",
    "need_detail": r"more detail|more guidance|too vague",
    "too_many_questions": r"too many questions|stop asking",
    "want_examples": r"more (worked )?examples?|show me an example",
}
BASE_STEP = {"questions": 0.2}


def parse_tags(raw):
    """Accepts list, 'too_long, 3' (names or menu numbers) or ''. Unknown tokens are ignored."""
    if isinstance(raw, str):
        raw = [t.strip() for t in raw.split(",") if t.strip()]
    out = []
    for t in raw or []:
        t = str(t)
        if t.isdigit() and 1 <= int(t) <= len(MENU):
            t = MENU[int(t) - 1]
        if t in TAGS and t not in out:
            out.append(t)
    return out


def tags_from_note(note):
    """Free text is only ever mapped onto the fixed tag vocabulary: it cannot set arbitrary values."""
    return [t for t, rx in KEYWORDS.items() if re.search(rx, note or "", re.I)]


def apply_feedback(profile, stage, rating, tags, note, learning=True):
    note = scrub(note or "")
    all_tags = list(dict.fromkeys(parse_tags(tags) + tags_from_note(note)))
    profile.data["feedback_log"].append({"session": profile.n, "stage": stage, "rating": rating,
                                         "tags": all_tags, "note": note})
    applied = []
    if not learning:
        return applied
    for t in all_tags:
        dim, sign, why = TAGS[t]
        step = BASE_STEP.get(dim, 0.12) * (1 + (5 - (rating or 3)) * 0.25)
        moved = profile.nudge(dim, sign * step, why)
        if moved:
            applied.append((dim, moved, why))
    return applied


def describe(dim):
    return LABELS[dim]
