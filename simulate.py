"""Evidence harness: the same simulated learner does 5 sessions with (a) learning ON and (b) learning OFF (control).
The learner has hidden true preferences; their ratings and tags are computed from how far the plan is from them.
Usage: python simulate.py   -> writes evidence/ (transcripts, summary.md, profile_after.json)"""
import json, os, shutil, statistics as st
from coach.io import ScriptedIO
from coach.profile import Profile
from coach.session import Session

IDEAL = dict(chunk=30, practice=.60, challenge=.75, detail=.35, examples=.80, max_q=2)
SCRIPTS = [
    dict(goal="prepare for exams", followup="Pass my semester exams with 70%+ in 3 weeks", deadline="10",
         topics="operating systems, DBMS, networks", hours="3", level="intermediate"),
    dict(goal="learn SQL for a data analyst interview", deadline="12", topics="joins, window functions, indexing", hours="3", level="intermediate"),
    dict(goal="prepare a 15 minute conference talk", deadline="9", topics="story, slides, delivery", hours="3", level="intermediate"),
    dict(goal="prepare for a system design interview round", deadline="14", topics="caching, queues, databases", hours="3", level="intermediate"),
    dict(goal="learn Docker basics for an internship", deadline="7", topics="images, volumes, compose", hours="3", level="intermediate"),
]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


class Persona:
    def __init__(self):
        self.i = -1
        self.prev_mean = None
        self.cur = []

    def start(self):
        self.i += 1
        self.s = SCRIPTS[self.i]
        self.cur = []

    def dist(self, m, q):
        parts = [abs(m["chunk_min"] - IDEAL["chunk"]) / 60, abs(m["practice_share"] - IDEAL["practice"]) / .6,
                 abs(m["challenge"] - IDEAL["challenge"]) / .5, abs(m["detail"] - IDEAL["detail"]) / .65,
                 abs(m["example_density"] - IDEAL["examples"]) / .8, max(0, q - IDEAL["max_q"]) / 4]
        return sum(parts) / len(parts)

    def __call__(self, key, ctx):
        s = self.s
        if key in ("goal", "goal_followup", "deadline_days", "topics"):
            return s.get({"deadline_days": "deadline", "goal_followup": "followup"}.get(key, key), "")
        if key in ("hours_per_day", "level"):
            return "" if ctx.get("known") else s[{"hours_per_day": "hours"}.get(key, key)]
        if key == "stage_status":
            return "done"
        m, q = ctx.get("metrics"), ctx.get("q_asked", 0)
        if key == "stage_rating":
            r = int(clamp(round(5 - 6 * self.dist(m, q)), 1, 5))
            self.cur.append(r)
            return r
        if key == "stage_tags":
            t = []
            if m["chunk_min"] > IDEAL["chunk"] + 8: t.append("too_long")
            if m["chunk_min"] < IDEAL["chunk"] - 8: t.append("too_short")
            if m["practice_share"] < IDEAL["practice"] - .12: t.append("more_practice")
            if m["practice_share"] > IDEAL["practice"] + .12: t.append("more_theory")
            if m["challenge"] < IDEAL["challenge"] - .1: t.append("too_easy")
            if m["challenge"] > IDEAL["challenge"] + .1: t.append("too_hard")
            if m["detail"] > IDEAL["detail"] + .15: t.append("too_detailed")
            if m["detail"] < IDEAL["detail"] - .15: t.append("need_detail")
            if q > IDEAL["max_q"]: t.append("too_many_questions")
            return ",".join(t)
        if key == "stage_note":  # exercises the free-text path
            return "I'd like more worked examples" if m["example_density"] < IDEAL["examples"] - .15 else ""
        if key == "changes_helped":
            return "y" if self.prev_mean is None or st.mean(self.cur) >= self.prev_mean else "n"
        if key == "overall_rating":
            return str(round(st.mean(self.cur)))


def run(learning, outdir):
    path = os.path.join(outdir, "profile.json")
    if os.path.exists(path):
        os.remove(path)
    prof, persona, rows = Profile(path), Persona(), []
    for n in range(5):
        persona.start()
        io = ScriptedIO(persona)
        plan = Session(Profile(path), io, learning).run()
        prof = Profile(path)
        h = prof.data["history"][-1]
        m = h["opening_metrics"]
        rows.append(dict(session=n + 1, questions=h["questions"], chunk=m["chunk_min"], practice=m["practice_share"],
                         challenge=round(m["challenge"], 2), detail=round(m["detail"], 2), examples=m["example_density"],
                         first=h["stage_ratings"][0], last=h["stage_ratings"][-1], mean=round(st.mean(h["stage_ratings"]), 2)))
        persona.prev_mean = st.mean(h["stage_ratings"])
        open(os.path.join(outdir, f"session_{n + 1}_transcript.txt"), "w").write("\n".join(io.lines))
    return rows


def table(rows):
    hdr = "| Session | Questions asked | Task length (min) | Practice share | Difficulty | Detail | Worked examples | Rating of 1st stage | Rating of last stage | Mean rating |\n|---|---|---|---|---|---|---|---|---|---|\n"
    return hdr + "\n".join(f"| {r['session']} | {r['questions']} | {r['chunk']} | {r['practice']} | {r['challenge']} | {r['detail']} | {r['examples']} | {r['first']} | {r['last']} | {r['mean']} |" for r in rows)


if __name__ == "__main__":
    root = "evidence"
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root + "/learning"); os.makedirs(root + "/control_no_learning")
    on, off = run(True, root + "/learning"), run(False, root + "/control_no_learning")
    out = ("## With learning (the real system)\n\n" + table(on) + "\n\n## Control: same learner, feedback ignored\n\n" + table(off) + "\n")
    open(root + "/summary.md", "w").write(out)
    shutil.copy(root + "/learning/profile.json", root + "/profile_after_5_sessions.json")
    print(out)
