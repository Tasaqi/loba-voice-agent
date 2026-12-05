# Walkthrough video: shot list

Target 4 minutes, hard limit 5. Screen + mic, one take per part.

| Time | Show | Say / do |
|---|---|---|
| 0:00–0:30 | README: diagram and checklist | What it is; cascade + Flows; rules in code |
| 0:30–0:45 | Terminal: `docker compose up --build` already running | Runs from the README, nothing else |
| 0:45–3:00 | Browser at http://localhost:7860/client | Full interview in Lingala: consent, age (over 18), all questions, a follow-up that fits the answer (say you doubt vaccines at the trust question: the bot asks what would help you trust them), warm close |
| (during) | One question | Answer in **French**; the bot keeps replying in Lingala |
| (during) | Bot mid-sentence | **Interrupt** with a full sentence; the bot stops and listens |
| 3:00–3:30 | `call_records/<id>.json` | The interruption, answers, themes, per-turn latency, P50/P95, outcome |
| 3:30–4:00 | `uv run pytest` | Rules tests pass; mention evals and the honest limitations |

Before recording: check the mic level, close notifications, and do one test call.
After uploading: put the link at the top of the README.
