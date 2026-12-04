# loba-voice-agent

Small take-home exercise: a Dockerized Pipecat voice agent that runs a short Lingala
interview about vaccine perceptions. Keep it small and clean; no features beyond the brief.

## Rules

- Use uv for everything (`uv add`, `uv run`, `uv sync`). Commit `uv.lock`.
- Pipecat: use `PipelineWorker` and `WorkerRunner`, not the deprecated `PipelineTask` /
  `PipelineRunner`.
- Before writing Pipecat code, check class names and signatures against the installed
  source under `.venv/lib/python3.12/site-packages/pipecat`. Never guess an API.
- Interview logic lives in `src/loba/flow.py` and must be testable without audio.
- Never create or commit a real `.env` or real keys. `.env.example` lists the variables.

## Commands

```sh
uv sync
uv run python -m loba.bot
uv run ruff check .
uv run ruff format .
uv run pytest
docker compose up --build
```

The dev server serves the WebRTC client at http://localhost:7860/client.

If the page loads in Docker but no audio connects, set
`PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302` in `.env` (read by the Pipecat runner).
On macOS, allow incoming connections for Python when the firewall asks.
