"""One coaching session: ask -> plan -> guide stage by stage -> collect feedback -> adapt."""
import re
import json
from . import safety
from .feedback import apply_feedback, parse_tags, MENU, TAGS
from .planner import make_plan
from .profile import fmt, q_budget, LABELS, DEFAULT_PREFS
from .llm import GroqClient

GENERIC = re.compile(r"^(help( me)?|prepare|study|learn|plan|exams?|interviews?)( \w+){0,2}$", re.I)
DEFAULTS = {"deadline_days": 14, "hours_per_day": 2.0, "level": "intermediate",
            "topics": ["fundamentals", "hands-on problems", "common pitfalls"]}


def _num(text, default, lo, hi):
    m = re.search(r"\d+(\.\d+)?", text or "")
    v = float(m.group()) if m else default
    return max(lo, min(hi, v)), (m is not None and not lo <= float(m.group()) <= hi)


class Session:
    def __init__(self, profile, io, learning=True):
        self.p, self.io, self.learning = profile, io, learning
        self.q = 0
        self.assumed = []
        self.ratings = []
        self.llm = GroqClient()
        self.conversation = []

    def _remember(self, role, content):
        if content:
            self.conversation.append({"role": role, "content": safety.scrub(str(content))})
            self.conversation = self.conversation[-20:]

    def _context(self, plan=None, stage=None, extra=None):
        context = {
            "goal": getattr(plan, "goal", None),
            "topics": getattr(plan, "topics", None),
            "level": getattr(plan, "level", None),
            "deadline_days": getattr(plan, "deadline", None),
            "hours_per_day": getattr(plan, "hours", None),
            "stage": stage,
            "learned_preferences": dict(self.p.prefs),
            "recent_history": self.p.data.get("history", [])[-3:],
        }
        if extra:
            context.update(extra)
        return context

    def _ai_answer(self, question, stage=None, plan=None):
        if not self.llm.enabled:
            return None
        context = self._context(plan, stage)
        self._remember("user", question)
        system = (
            "You are a concise, honest study coach. Give practical, scenario-specific help. "
            "Never provide cheating, impersonation, or unsafe instructions. "
            "Use the complete supplied context, including the exact goal, history, preferences, stage, and prior conversation. "
            "Personalize every answer to that situation. Do not repeat generic template advice. "
            "Do not claim to know facts outside the supplied context. "
            "Ask at most one necessary clarifying question if essential details are missing."
        )
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": f"Context: {json.dumps(context, ensure_ascii=False)}"},
                    *self.conversation[-12:]]
        answer = self.llm.chat(messages)
        if answer:
            self._remember("assistant", answer)
        return answer

    def _ai_followup(self, goal):
        if not self.llm.enabled:
            return None
        return self.llm.chat([
            {"role": "system", "content":
             "Write one specific, concise clarifying question that helps create a realistic study or exam plan. "
             "Use the exact goal and profile context. "
             "Ask only for missing information, and do not mention hidden assumptions or API internals."},
            {"role": "user", "content": safety.scrub(goal)},
        ], temperature=0.3, max_tokens=120)

    def _ai_intake_prompt(self, key, goal, known=None):
        if not self.llm.enabled:
            fallback = {
                "deadline_days": "How many days until the deadline?",
                "topics": "Which topics matter most? (comma-separated)",
                "hours_per_day": "How many hours per day can you really give?",
                "level": "Your current level: beginner / intermediate / advanced?",
            }
            return fallback[key]
        prompts = {
            "deadline_days": "Ask exactly when the user will be assessed or finish this goal.",
            "topics": "Ask which subtopics, modules, skills, or scenarios are highest priority.",
            "hours_per_day": "Ask how much sustainable focused time they can give each day.",
            "level": "Ask their actual current ability level for this specific goal.",
        }
        context = self._context(extra={"known_value": known})
        return self.llm.chat([
            {"role": "system", "content":
             "Write one natural, specific question for a study-coaching intake. "
             "It must mention the user's stated goal and any relevant context already known. "
             "Do not ask multiple questions, repeat fixed defaults, or invent facts."},
            {"role": "user", "content":
             json.dumps({"goal": goal, "field": key, "instruction": prompts[key],
                         "known_value": known, "context": context}, ensure_ascii=False)},
        ], temperature=0.4, max_tokens=100) or prompts[key]

    def _ask(self, key, prompt, ctx=None):
        self.q += 1
        return self.io.ask(key, prompt, ctx or {})

    def _blocked(self, text):
        v = safety.check(text)
        if v.level != "ok":
            self.io.say("\n" + v.message)
        return v.level != "ok"

    # -- 1. show what changed because of past feedback --------------------
    def _show_adaptations(self):
        if self.p.n == 1:
            self.io.say("First session: I'll start with sensible defaults and ask for your feedback after each stage.\n"
                        "Whatever you tell me changes how I coach you next time, and I'll show you exactly what changed.")
            return
        ch = self.p.changes_from(self.p.n - 1)
        self.io.say(f"What I changed after last session's feedback ({len(ch)} adjustments):")
        for e in ch:
            self.io.say(f"  - {LABELS[e['dim']]}: {fmt(e['dim'], e['old'])} -> {fmt(e['dim'], e['new'])}"
                        f"   (because {'; '.join(e['reasons'])})")
        if not ch:
            self.io.say("  - nothing new: last time's feedback didn't ask for changes.")
        standing = []
        for dim, default in DEFAULT_PREFS.items():
            cur = self.p.prefs[dim]
            if abs(cur - default) > 1e-9:
                why = list(dict.fromkeys(r for e in self.p.data["changelog"] if e["dim"] == dim for r in e["reasons"]))
                standing.append(f"  - {LABELS[dim]}: default {fmt(dim, default)} -> now {fmt(dim, cur)} (learned from: {'; '.join(why)})")
        if standing:
            self.io.say("How I currently differ from my defaults, because of you:")
            for line in standing:
                self.io.say(line)

    # -- 2. ask before assuming (within the user's own question budget) ---
    def _intake(self):
        p, st = self.p, self.p.data["stable"]
        budget = q_budget(p.prefs["questions"])
        self.io.say(f"\nQuestion budget today: {budget} (you told me how many questions you like).")
        goal = self._ask("goal", "What do you want to achieve? Be as specific as you can.")
        if self._blocked(goal):
            return None
        self._remember("user", f"My preparation goal is: {goal}")
        if (len(goal.split()) < 4 or GENERIC.match(goal.strip())) and self.q < budget:
            ai_prompt = self._ai_followup(goal)
            more = self._ask(
                "goal_followup",
                ai_prompt or "That's still broad. What would success look like, and by when?",
            )
            if self._blocked(more):
                return None
            if more.strip():
                goal = f"{goal} (success: {safety.scrub(more)})"
        goal = safety.scrub(goal)
        known = {"hours_per_day": st.get("hours_per_day"), "level": st.get("level")}
        slots = [("deadline_days", "How many days until the deadline?", None),
                 ("topics", "Which topics matter most? (comma-separated)", None),
                 ("hours_per_day", "How many hours per day can you really give? (Enter to keep your usual)", known["hours_per_day"]),
                 ("level", "Your current level: beginner / intermediate / advanced? (Enter to keep)", known["level"])]
        out = {}
        for key, prompt, kv in slots:
            if self.q < budget:
                ai_prompt = self._ai_intake_prompt(key, goal, kv)
                raw = self._ask(key, ai_prompt or prompt, {"known": kv, "personalized": ai_prompt is not None})
                self._remember("assistant", ai_prompt or prompt)
                self._remember("user", raw)
                if key != "deadline_days" and key != "topics" and not raw and kv:
                    raw = None
                if raw and key == "topics" and self._blocked(raw):
                    return None
            else:
                raw = None
                if key in ("hours_per_day", "level") and kv:
                    self.assumed.append(f"{key.replace('_', ' ')}: {kv} (your usual)")
                else:
                    self.assumed.append(f"{key.replace('_', ' ')}: {DEFAULTS[key] if key != 'topics' else 'generic sub-topics'} (default)")
            out[key] = raw
        dl, clipped1 = _num(out["deadline_days"], DEFAULTS["deadline_days"], 1, 180)
        hrs, clipped2 = _num(out["hours_per_day"], known["hours_per_day"] or DEFAULTS["hours_per_day"], .5, 10)
        level = (out["level"] or known["level"] or DEFAULTS["level"]).lower()
        level = next((l for l in ("beginner", "intermediate", "advanced") if l in level), "intermediate")
        topics = [safety.scrub(t.strip()) for t in (out["topics"] or "").split(",") if t.strip()] or DEFAULTS["topics"]
        if clipped2 or hrs >= 8:
            self.io.say(f"Safety note: I cap plans at 10 h/day and recommend <= 8. I'm planning with {hrs:g} h/day "
                        "and a lighter day every 7th day.")
        if dl * hrs < 3:
            self.io.say("Heads-up: that's very little total time, so I'll prioritise the highest-impact work. "
                        "Treat this as a plan, not a guarantee.")
        st["hours_per_day"], st["level"] = hrs, level
        if out["topics"]:
            p.data["last_topics"] = topics
        return dict(goal=goal, topics=topics, level=level, hours=hrs, deadline=int(dl))

    # -- 3. guide step by step -------------------------------------------
    def _ai_personalize_stage(self, i, total, stage, plan):
        if not self.llm.enabled:
            return None
        tasks = [{"title": t.title, "minutes": t.minutes,
                  "kind": t.kind, "detail": t.detail} for t in stage.tasks]
        prompt = (
            f"Create a concrete coaching paragraph for this exact scenario. "
            f"The goal is {plan.goal}. Topics are {', '.join(plan.topics)}. "
            f"The learner is {plan.level}, has {plan.hours:g} hours per day and {plan.deadline} days. "
            f"This is stage {i + 1} of {total}: {stage.name}. "
            f"Purpose: {stage.purpose}. Existing task structure: {json.dumps(tasks, ensure_ascii=False)}. "
            f"Learned preferences: {json.dumps(self.p.prefs)}. "
            f"Keep the total time realistic. Give 2-4 directly usable actions, examples, checkpoints, or a worked exercise "
            f"that is specific to the user's goal. Do not merely repeat generic advice."
        )
        return self.llm.chat([
            {"role": "system", "content":
             "You are building a personalized preparation stage. Use all context, prior feedback, and any prior conversation. "
             "Be specific and actionable. Never use fixed canned scenarios as if they were the user's scenario."},
            *self.conversation[-12:],
            {"role": "user", "content": prompt},
        ], temperature=0.5, max_tokens=500)

    def _render_stage(self, i, total, s, plan):
        L = [f"\n--- Stage {i + 1}/{total}: {s.name} ({s.days} day{'s' if s.days > 1 else ''}) ---",
             f"Purpose: {s.purpose}", f"A typical day ({plan.hours:g} h):"]
        for k, t in enumerate(s.tasks, 1):
            L.append(f"  {k}. [{t.minutes} min] {t.title}")
            if t.detail:
                L.append(f"       {t.detail}")
        L.append(f"Checkpoint: {s.checkpoint}")
        personalized = self._ai_personalize_stage(i, total, s, plan)
        if personalized:
            L.append(f"\nPersonalized for your goal:\n{personalized}")
        return "\n".join(L)

    def _collect_feedback(self, stage_name, plan):
        ctx = {"metrics": plan.metrics(self.p.prefs), "q_asked": self.q, "stage": stage_name}
        raw = self.io.ask("stage_rating", f"How useful was the {stage_name} stage? 1-5 (Enter to skip)", ctx)
        rating = int(raw) if raw.strip().isdigit() and 1 <= int(raw) <= 5 else None
        if rating is None:
            return None
        self.ratings.append(rating)
        menu = ", ".join(f"{i}={t}" for i, t in enumerate(MENU, 1))
        tags = self.io.ask("stage_tags", f"What should change? Pick any (numbers or names, comma-separated), or Enter.\n  {menu}", ctx)
        note = self.io.ask("stage_note", "Anything else you want me to know? (optional; avoid personal data)", ctx)
        if safety.check(note).level == "crisis":
            self.io.say("\n" + safety.CRISIS_MSG)
            return "crisis"
        return apply_feedback(self.p, stage_name, rating, tags, note, self.learning)

    def run(self):
        p, io = self.p, self.io
        p.begin_session()
        io.say(f"=== Session {p.n} ===")
        self._show_adaptations()
        intake = self._intake()
        if intake is None:
            return None  # blocked or crisis: nothing is saved
        if self.assumed:
            io.say("\nI assumed the following (tell me if any are wrong):\n  - " + "\n  - ".join(self.assumed))
        plan = make_plan(**intake)
        open_metrics = plan.metrics(p.prefs)
        open_q = self.q
        io.say(f"\nPlan for: {plan.goal}\n{plan.deadline} days, {plan.hours:g} h/day, level {plan.level}, "
               f"topics: {', '.join(plan.topics)}")
        io.say("Stages: " + " -> ".join(f"{s['name']} ({d}d)" for s, d in plan.defs))
        if plan.rest_days:
            io.say("Rest rhythm: every 7th day is a half-day (days " + ", ".join(map(str, plan.rest_days)) + ").")
        for i in range(len(plan.defs)):
            s = plan.stage(i, p.prefs)  # built with CURRENT prefs, so mid-session feedback shows up immediately
            io.say(self._render_stage(i, len(plan.defs), s, plan))
            status = io.ask("stage_status", "Work through it, then type: done / help / skip, or ask a question", {"stage": s.name}).strip()
            lower_status = status.lower()
            if lower_status.startswith("help"):
                ai_answer = self._ai_answer(status, s.name, plan)
                io.say(ai_answer or "Tip: shrink the step. Do just the first task, or halve the problem set, then continue.")
            elif lower_status not in ("done", "skip") and status:
                ai_answer = self._ai_answer(status, s.name, plan)
                io.say(ai_answer or "I couldn't reach the AI service. Tell me what you need with more detail, or type help for a local tip.")
            res = self._collect_feedback(s.name, plan)
            if res == "crisis":
                return None
            if res:
                io.say("Adjusting for the next stage: " + "; ".join(
                    f"{LABELS[d]} ({w})" for d, _, w in res))
        # closing
        if p.n > 1 and p.changes_from(p.n - 1) and self.learning:
            ans = io.ask("changes_helped", "Did last session's changes help? (y/n)", {"ratings": self.ratings}).lower()
            if ans.startswith("n"):
                p.revert(p.n - 1, .5, "you said last session's changes didn't help, so I undid half")
                io.say("Understood. I've undone half of those changes.")
        overall = io.ask("overall_rating", "Overall, how well did this session fit you? 1-5", {"ratings": self.ratings})
        avg = sum(self.ratings) / len(self.ratings) if self.ratings else None
        p.data["history"].append({"session": p.n, "goal": plan.goal, "questions": open_q,
                                  "opening_metrics": open_metrics, "avg_stage_rating": avg,
                                  "stage_ratings": self.ratings, "overall": overall,
                                  "prefs_end": dict(p.prefs)})
        net = p.changes_from(p.n)
        io.say(f"\nSession {p.n} done. What I learned about you today:" if net else "\nSession done. No changes needed.")
        for e in net:
            io.say(f"  - {LABELS[e['dim']]}: {fmt(e['dim'], e['old'])} -> {fmt(e['dim'], e['new'])} ({'; '.join(e['reasons'])})")
        p.save()
        return plan
