# Prep Coach

A guided coaching assistant that asks before assuming, walks you through a goal stage by stage,
and adapts to you from your feedback. Standard library only (Python 3.9+).

    python main.py            # interactive coaching session (profile kept in ~/.prep_coach/profile.json)
    python main.py --show     # see everything stored about you
    python main.py --forget   # delete it
    python simulate.py        # reproduces the 5-session evidence (learning vs. control) into evidence/
    python -m unittest -q tests.test_coach

Layout: coach/profile.py (learned preferences + changelog), coach/feedback.py (tags -> bounded updates),
coach/planner.py (stages and tasks), coach/session.py (ask, guide, feedback loop), coach/safety.py (guardrails).

## Groq API

Copy `.env.example` to `.env`, replace `GROQ_API_KEY`, and optionally change `GROQ_MODEL`.
You can also set the environment variables in PowerShell:

```powershell
$env:GROQ_API_KEY = "your_groq_api_key_here"
$env:GROQ_MODEL = "llama-3.3-70b-versatile"
python main.py
```

For a persistent user-level setting:

```powershell
setx GROQ_API_KEY "your_groq_api_key_here"
```

Open a new terminal after `setx`. If no API key or the Groq request fails, the coach continues with
its local deterministic fallback. Never commit `.env`; it is ignored by Git.

When Groq is configured, it receives the user's exact goal, topics, level, deadline, daily time,
learned preferences, recent history, and conversation state. It personalizes intake questions,
stage explanations, exercises, and direct stage questions. The local fallback is only used when
the API is unavailable.
