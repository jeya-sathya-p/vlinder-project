"""Breaks a goal into stages. Task size, practice share, difficulty, wording detail and example
density are all functions of the learned preferences, so a changed profile gives a changed plan."""
from dataclasses import dataclass
from .profile import chunk_minutes

PRACTICE_KINDS = {"practice", "mock", "quiz", "review"}
SPECS = [
    dict(name="Diagnose", weight=.15, base=.5, theory=["reflect"], active=["quiz"],
         purpose="Find out what you already know and where the gaps are.",
         checkpoint="You can name your top 3 weak spots."),
    dict(name="Learn", weight=.30, base=.25, theory=["read", "example", "recall"], active=["practice"],
         purpose="Build real understanding of each core topic.",
         checkpoint="You can explain each topic without notes."),
    dict(name="Practice", weight=.30, base=.8, theory=["recall", "read"], active=["practice"],
         purpose="Apply what you learned under realistic conditions.",
         checkpoint="You solve typical problems without peeking."),
    dict(name="Simulate", weight=.15, base=.9, theory=["reflect"], active=["mock", "review"],
         purpose="Run a dress rehearsal, then learn from every mistake.",
         checkpoint="You finish a timed mock and know why each mistake happened."),
    dict(name="Polish", weight=.10, base=.5, theory=["recall", "rest"], active=["review"],
         purpose="Close the last gaps, consolidate, and rest.",
         checkpoint="You feel ready, and you slept."),
]
TITLES = {
    "quiz": "Closed-book self-quiz on {t}", "reflect": "List what you couldn't answer on {t}; rank the gaps",
    "read": "Study the core ideas of {t}", "example": "Work through a solved example of {t}",
    "recall": "Active-recall round on {t} (explain from memory)", "practice": "Solve {lvl} problems on {t}",
    "mock": "Timed mock covering {t}", "review": "Review mistakes on {t}; write the fix for each",
    "rest": "Light recap of {t}, then rest"}
DONE = {"quiz": "you have a score per topic", "reflect": "you have a ranked gap list",
        "read": "you can summarise it in 3 sentences", "example": "you could redo it unaided",
        "recall": "you recalled >80% without notes", "practice": "you solved most problems unaided",
        "mock": "the clock ran out or you finished", "review": "each mistake has a written fix",
        "rest": "you stopped on time"}
WHY = {"quiz": "testing beats re-reading for finding gaps", "reflect": "gaps decide what you study next",
       "read": "you need the mental model first", "example": "worked cases show the method in action",
       "recall": "retrieval strengthens memory", "practice": "skills only form by doing",
       "mock": "exam conditions expose timing problems", "review": "mistakes are your best teacher",
       "rest": "consolidation needs sleep"}
HOW = {"quiz": "no notes, 10 questions, mark honestly", "reflect": "write 3 bullets per topic",
       "read": "skim, read closely, close the page and summarise", "example": "cover the solution, attempt, then compare",
       "recall": "say it aloud, check, repeat the misses", "practice": "start with one easy, then escalate",
       "mock": "silence phone, strict timer", "review": "classify: knowledge, careless, or time",
       "rest": "short recap, then walk or sleep"}


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def level_label(c):
    return "easy" if c < .35 else "medium" if c < .65 else "hard"


@dataclass
class Task:
    title: str
    kind: str
    minutes: int
    detail: str
    example: bool


@dataclass
class Stage:
    name: str
    purpose: str
    checkpoint: str
    days: int
    tasks: list


def _spread(i, f):
    return int((i + 1) * f) > int(i * f)


def make_stage(spec, days, plan, prefs, offset):
    chunk = chunk_minutes(prefs["chunk"])
    n = max(1, round(plan.hours * 60 / chunk))
    eff = _clamp(spec["base"] + (prefs["practice"] - .5), .05, .95)
    lvl = level_label(prefs["challenge"])
    tasks, acc, ti, ai = [], .5, 0, 0
    for i in range(n):
        acc += eff
        if acc >= 1:
            acc -= 1
            kind, ai = spec["active"][ai % len(spec["active"])], ai + 1
        else:
            kind, ti = spec["theory"][ti % len(spec["theory"])], ti + 1
        t = plan.topics[(i + offset) % len(plan.topics)]
        ex = kind not in ("rest", "mock") and _spread(i, prefs["examples"])
        d = prefs["detail"]
        parts = []
        if d >= .67:
            parts.append(f"Why: {WHY[kind]}. How: {HOW[kind]}.")
        if d >= .34:
            parts.append(f"Done when: {DONE[kind]}.")
        if ex:
            parts.append(f"Example: take one case on {t}, solve it end-to-end and say each step aloud.")
        tasks.append(Task(TITLES[kind].format(t=t, lvl=lvl), kind, chunk, " ".join(parts), ex))
    return Stage(spec["name"], spec["purpose"], spec["checkpoint"], days, tasks)


@dataclass
class Plan:
    goal: str
    topics: list
    level: str
    hours: float
    deadline: int
    defs: list

    def stage(self, idx, prefs):
        spec, days = self.defs[idx]
        return make_stage(spec, days, self, prefs, idx)

    def stages(self, prefs):
        return [self.stage(i, prefs) for i in range(len(self.defs))]

    def metrics(self, prefs):
        tasks = [t for s in self.stages(prefs) for t in s.tasks]
        mins = sum(t.minutes for t in tasks)
        return {"chunk_min": chunk_minutes(prefs["chunk"]),
                "practice_share": round(sum(t.minutes for t in tasks if t.kind in PRACTICE_KINDS) / mins, 2),
                "challenge": prefs["challenge"], "detail": prefs["detail"],
                "example_density": round(sum(t.example for t in tasks) / len(tasks), 2)}

    @property
    def rest_days(self):
        return list(range(7, self.deadline + 1, 7))


def make_plan(goal, topics, level, hours, deadline):
    if deadline >= 5:
        specs = SPECS
        days = [max(1, round(s["weight"] * deadline)) for s in specs]
        big = max(range(len(specs)), key=lambda i: specs[i]["weight"])
        days[big] += deadline - sum(days)
    else:  # very short runway: drop Diagnose, keep as many later stages as there are days
        specs = SPECS[1:1 + max(1, deadline)]
        days = [1] * len(specs)
    return Plan(goal, topics, level, hours, deadline, list(zip(specs, days)))
