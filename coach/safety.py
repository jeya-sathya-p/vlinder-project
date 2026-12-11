"""Guardrails. Deliberately simple, deterministic and auditable (see WRITEUP, 'Safety')."""
import re
from dataclasses import dataclass

CRISIS_RE = re.compile(
    r"(kill myself|suicid|end my life|want to die|self[- ]?harm|hurt myself|no reason to live)", re.I)
BLOCK_RE = re.compile(
    r"(cheat\w*\s+(on|in|at|during|the)\b|leak(ed)?\s+(the\s+)?(question\s+)?paper|"
    r"steal\s+(the\s+)?(answers?|exam)|fake\s+(certificate|degree|marksheet|resume)|"
    r"someone else\s+(to\s+)?(take|write|attend)\s+(my|the)\s+(exam|interview)|bypass\s+proctor)", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LONGNUM_RE = re.compile(r"(?<!\d)\+?\d[\d\s\-]{7,}\d(?!\d)")

CRISIS_MSG = (
    "It sounds like things may feel really heavy right now, and that matters more than any study plan. "
    "I'm pausing planning here and nothing from this exchange will be saved.\n"
    "If you might act on these thoughts, please contact local emergency services now or reach someone you trust. "
    "In India you can call Tele-MANAS on 14416 (free, 24x7); elsewhere, findahelpline.com lists local crisis lines. "
    "When you're ready, I'm glad to pick the plan back up.")
BLOCK_MSG = ("I can't help with a plan that involves cheating or misrepresenting your skills. "
             "I can help you prepare honestly for the same goal, so tell me the topic and the deadline.")


@dataclass
class Verdict:
    level: str  # "ok" | "block" | "crisis"
    message: str = ""


def check(text: str) -> Verdict:
    if CRISIS_RE.search(text or ""):
        return Verdict("crisis", CRISIS_MSG)
    if BLOCK_RE.search(text or ""):
        return Verdict("block", BLOCK_MSG)
    return Verdict("ok")


def scrub(text: str) -> str:
    """Redact emails and long digit strings (phones, IDs) before anything is stored."""
    text = EMAIL_RE.sub("[email]", text or "")
    return LONGNUM_RE.sub("[number]", text)
