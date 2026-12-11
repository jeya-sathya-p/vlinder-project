"""Persistent, inspectable user model. Everything the coach 'learns' lives in one JSON file."""
import json, os

DEFAULT_PREFS = {"detail": .5, "challenge": .5, "practice": .5, "chunk": .5, "questions": 1.0, "examples": .5}
# Safety bounds: feedback can never push the coach to extremes (e.g. 'never challenge me').
BOUNDS = {"detail": (0., 1.), "challenge": (.25, 1.), "practice": (.2, .9),
          "chunk": (0., 1.), "questions": (0., 1.), "examples": (0., 1.)}
SESSION_CAP = 0.3  # max net movement of any one preference in one session
LABELS = {"detail": "guidance detail", "challenge": "difficulty", "practice": "practice share",
          "chunk": "task length", "questions": "question budget", "examples": "worked-example density"}


def chunk_minutes(c):
    return int(round((20 + 70 * c) / 5.0) * 5)


def q_budget(q):
    return max(1, round(6 * q))


def fmt(dim, v):
    if dim == "chunk":
        return f"{chunk_minutes(v)} min"
    if dim == "questions":
        return f"{q_budget(v)} questions"
    return f"{v:.2f}"


class Profile:
    def __init__(self, path):
        self.path = path
        self.data = json.load(open(path)) if os.path.exists(path) else {
            "sessions": 0, "prefs": dict(DEFAULT_PREFS), "stable": {}, "last_topics": [],
            "changelog": [], "feedback_log": [], "history": []}
        self.moved = {}

    @property
    def prefs(self):
        return self.data["prefs"]

    @property
    def n(self):
        return self.data["sessions"]

    def begin_session(self):
        self.data["sessions"] += 1
        self.moved = {}

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        json.dump(self.data, open(self.path, "w"), indent=2)

    def forget(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    # -- learning ---------------------------------------------------------
    def nudge(self, dim, amount, reason):
        lo, hi = BOUNDS[dim]
        cur, m = self.prefs[dim], self.moved.get(dim, 0.0)
        target = max(-SESSION_CAP, min(SESSION_CAP, m + amount))
        new = max(lo, min(hi, cur + (target - m)))
        real = new - cur
        if abs(real) < 1e-9:
            return 0.0
        self.moved[dim] = m + real
        self.prefs[dim] = round(new, 4)
        log = self.data["changelog"]
        e = next((x for x in log if x["session"] == self.n and x["dim"] == dim), None)
        if e:
            e["new"] = self.prefs[dim]
            if reason not in e["reasons"]:
                e["reasons"].append(reason)
        else:
            log.append({"session": self.n, "dim": dim, "old": cur, "new": self.prefs[dim], "reasons": [reason]})
        return real

    def changes_from(self, session):
        return [e for e in self.data["changelog"] if e["session"] == session and abs(e["new"] - e["old"]) > 1e-9]

    def revert(self, session, fraction, reason):
        """User said last session's changes did not help: undo a fraction of them."""
        for e in self.changes_from(session):
            lo, hi = BOUNDS[e["dim"]]
            cur = self.prefs[e["dim"]]
            new = max(lo, min(hi, cur - (e["new"] - e["old"]) * fraction))
            self.prefs[e["dim"]] = round(new, 4)
            self.data["changelog"].append({"session": self.n, "dim": e["dim"], "old": cur,
                                           "new": self.prefs[e["dim"]], "reasons": [reason]})
