# loba-voice-agent

[![CI](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml)

A Lingala voice agent that runs a short qualitative interview about vaccine perceptions, built
with [Pipecat](https://github.com/pipecat-ai/pipecat). It asks for verbal consent, screens out
under-18s, asks open questions with natural follow-ups, understands answers in French, handles
interruptions, and writes a structured call record with per-stage latency.

**Walkthrough video:** _link added after recording, see [VIDEO.md](VIDEO.md)_

## Architecture

```mermaid
flowchart LR
    B([Browser<br/>/client]) <-->|WebRTC audio| T[SmallWebRTC<br/>transport]
    T --> STT[ElevenLabs Scribe<br/>Lingala + French]
    STT --> U[User aggregator<br/>VAD, Smart Turn,<br/>3-word interrupt]
    U --> LLM[Gemini<br/>+ Pipecat Flows]
    LLM --> TTS[ElevenLabs v3<br/>Lingala voice]
    TTS --> T
    LLM <-.->|function calls| F[flow.py rules<br/>consent, 18+,<br/>follow-up cap]
    O[Observers:<br/>latency, language,<br/>turns, errors] -.-> R[(call_records/<br/>id.json)]
```

The LLM only extracts facts through function calls (did they agree? what age? what did they
answer?). Plain Python in [`flow.py`](src/loba/flow.py) decides every transition, so the rules
hold whatever the LLM says.

## Requirements checklist

| # | Requirement | Where it lives | How to check |
|---|---|---|---|
| 1 | Dockerized Python agent with Pipecat | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), [`bot.py`](src/loba/bot.py) | `docker compose up --build`, talk at http://localhost:7860/client |
| 2 | Local browser WebRTC (no SIP, cloud or custom UI) | SmallWebRTC + the runner's built-in client | The video opens the built-in client |
| 3 | Lingala interview on vaccine perceptions | [`config/lingala.yaml`](config/lingala.yaml), [`prompts.py`](src/loba/prompts.py) | Sample transcript is in Lingala |
| 4 | Greeting and verbal consent | `consent` node, [`flow.py`](src/loba/flow.py) | `test_no_consent_ends_politely`; [`decline.yaml`](harness/scripts/decline.yaml) |
| 5 | 18+ eligibility check | `age` node; `after_age` rule in code | `test_under_18_screened_out` (16, 17), `test_adult_continues` (18, 30), `test_unclear_age_reasks_then_ends`; [`underage.yaml`](harness/scripts/underage.yaml) |
| 6 | Open questions with natural follow-up | question nodes; `max_follow_ups` in config | `test_full_interview_caps_follow_ups`; sample transcript |
| 7 | Warm close | `end_completed` node, `end_conversation` action | Video and sample transcript |
| 8 | Lingala/French code-switching | STT: Lingala primary, French secondary, language detection; prompt rule "always reply in Lingala" | [`code_switch.yaml`](harness/scripts/code_switch.yaml); `language` per user turn in the call record |
| 9 | Interruption handling | Pipecat interruptions + `MinWordsUserTurnStartStrategy` (3 words) | Video; `interruptions` in the call record |
| 10 | Call record: transcript | [`record.py`](src/loba/record.py), aggregator turn events in `bot.py` | [`samples/sample_call.json`](samples/) |
| 11 | Extracted answers and themes | `flow_manager.state["answers"]`; [`themes.py`](src/loba/themes.py) after the call | `answers` and `themes` in the sample |
| 12 | Basic latency measurements | `UserBotLatencyObserver` + [`metrics.py`](src/loba/metrics.py) | Per-turn latency and P50/P95 in the sample and [below](#latency) |
| 13 | GitHub repo with run instructions | This README | [Quick start](#quick-start) |
| 14 | Brief explanation of design choices | This README | [Design choices](#design-choices) |
| 15 | One sample call output | [`samples/sample_call.json`](samples/) | From a real run, not hand-written |
| 16 | Lightweight tests or verification harness | [`tests/`](tests/), [`harness/scripts/`](harness/scripts/) | `uv run pytest`; [evals](#tests-and-evals) |
| 17 | 3–5 minute walkthrough video | [`VIDEO.md`](VIDEO.md) | Full interview, an interruption and a code-switch |

## Quick start

You need Docker, an [ElevenLabs](https://elevenlabs.io) API key with a voice ID, and a
[Gemini](https://aistudio.google.com/apikey) API key.

```sh
cp .env.example .env        # then fill in the three keys
docker compose up --build
```

Open http://localhost:7860/client, start the call and allow the microphone. The agent greets
you in Lingala. When the call ends, its record is written to `call_records/<call_id>.json`.

Without Docker: `uv sync`, then `uv run python -m loba.bot`.

**If the page loads but there is no audio:** set `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302`
in `.env` and restart. On macOS, allow incoming connections for Python when the firewall asks.

## Tests and evals

```sh
uv run pytest                   # no keys needed; runs in CI
```

The unit tests prove the rules without audio or an LLM: no consent ends the call, 16 and 17 are
screened out, an unclear age is asked once more and then ends the call, follow-ups stop at the
cap, and a provider error ends the call with an apology and a `provider_error` record.

The evals use Pipecat's eval tool against the running bot (keys needed; Gemini is the judge):

```sh
uv run python -m loba.bot                              # terminal 1
uv run python -m pipecat.evals run harness/scripts     # terminal 2
```

| Scenario | Kind | Checks |
|---|---|---|
| `decline` | scripted | `record_consent(agreed=false)`, then the decline node; nothing more is asked |
| `underage` | scripted | `record_age(16)`, then the ineligible node, before any question |
| `code_switch` | scripted | French answers; every reply stays in Lingala, no medical advice |
| `hesitant_caller` | simulated | An LLM plays a hesitant respondent who drifts into French; the whole call is judged |

_Eval results: pending first run._

The evals send text turns, so they test the interview logic and the language rule, not speech
recognition or interruptions; those are shown in the video and the sample call.

## Design choices

**Cascade, not speech-to-speech.** Speech-to-speech models are faster, but their Lingala support is
limited or undocumented, and they hide the stages. A cascade lets each stage use the provider best at Lingala,
lets code enforce the interview rules between turns, and makes per-stage latency measurable.

**Pipecat Flows for the interview.** Each step (consent, age, each question, close) is a node with
its own prompt and functions. The LLM fills in function arguments; [`flow.py`](src/loba/flow.py)
picks the next node with plain rules that are unit-tested. Consent, the 18+ screen and the
follow-up cap cannot be talked around.

**Providers.**

| Stage | Choice | Why |
|---|---|---|
| STT | ElevenLabs Scribe v2 realtime | Supports Lingala; takes French as a secondary language and reports the detected language per turn |
| LLM | Gemini Flash | Fast, reliable function calling, handles French; its Lingala output is part of the native review |
| TTS | ElevenLabs `eleven_v3_conversational` | The only ElevenLabs family with Lingala. It streams through the Text-to-Dialogue endpoint, which is slower to first audio than the Flash models, which have no Lingala |
| Turns | Silero VAD + Smart Turn v3 + 3-word interrupt | Backchannels like "ee" or "mm" don't cut the bot off; three words do |

**One language profile.** Everything Lingala-specific (spoken text, questions, language codes, TTS
model, limits) lives in [`config/lingala.yaml`](config/lingala.yaml), validated by a strict
Pydantic model. Adding Zulu is a new profile file plus `LOBA_PROFILE=config/zulu.yaml`; no code
changes.

**Failures are spoken, not silent.** If any provider errors, the bot says a short apology in
Lingala, ends the call, and the record is marked `provider_error` with the error.

**Typed call record.** [`record.py`](src/loba/record.py) is a Pydantic schema: outcome, consent,
age, transcript with detected language per user turn, answers per question, themes,
interruptions, per-turn latency and P50/P95.

## Latency

Pipecat's `UserBotLatencyObserver` splits each turn, from the user going silent to the bot's first
audio, into named parts that sum to the total. [`metrics.py`](src/loba/metrics.py) groups them
into stages.

_Pending: numbers from [`samples/sample_call.json`](samples/)._

| Stage | P50 (s) | P95 (s) |
|---|---|---|
| Endpointing (VAD wait + turn detection) | – | – |
| STT | – | – |
| LLM (to first speakable text) | – | – |
| TTS (to first audio) | – | – |
| Other (pipeline, transport) | – | – |
| **Total** | – | – |

## Limitations

- **Lingala quality is unmeasured.** I have not tested STT word error rate or how natural the v3
  voice sounds to native speakers. Both are likely weaker than for French or English.
- **The Lingala wording needs native review.** A non-native speaker drafted the questions and
  lines in `lingala.yaml` (French glosses beside each).
- **Smart Turn v3 on Lingala is untested.** It may wait too long or cut speakers off; VAD silence
  is the fallback.
- **Any provider error ends the call.** There is no failover yet.
- **Themes are LLM-generated** English labels from the answers, not coded by a researcher.
- **Evals use text turns**, so they don't cover STT or interruptions.
- **Single process, local only.** Records are JSON files; there is no storage or PII redaction.

## Evaluation plan

| What | How | Metric |
|---|---|---|
| STT | 100+ utterances from native speakers in Kinshasa (age, gender, noise, code-switched), transcribed by native annotators; repeated on 8 kHz phone audio | WER/CER for Lingala and French segments; language-ID accuracy per turn |
| TTS voice | At least 5 native listeners rate the interview lines | Naturalness and intelligibility (1–5); listeners write down what they heard |
| Interview behaviour | Nightly run of the scripted and simulated evals, with more personas | Pass rate per scenario, judge reasons |
| Latency | Call records from every test call | P50/P95 per stage over time |

## Pipecat vs LiveKit

Both are open-source voice agent frameworks and either could run this interview. Pipecat fit this
brief because three things it needed ship in the library: Flows for a deterministic interview, a
latency observer that splits each turn by stage, and an eval tool for scripted and simulated
calls. LiveKit's strength is its own WebRTC media server and SIP stack for running at scale.

For production I'd decide on:

| Criterion | Question |
|---|---|
| Telephony | Which South African carrier and SIP path, and which framework connects to it with less glue? |
| Hosting | Self-hosted media and agents, or a managed service? |
| Scale | How many concurrent calls must one deploy hold, and how are calls drained on deploys? |
| Observability | Can we keep per-stage latency and per-turn checkpoints? |
| Evals | Can we keep automated multi-turn simulations in CI? |

## What I'd do next for production

- SIP through a South African carrier, with STT evaluated on 8 kHz phone audio.
- Graceful draining on deploys, and per-turn checkpoints so dropped calls can resume.
- Per-language provider routing with failover, instead of ending the call on an error.
- PII redaction before transcripts are stored.
- A native-speaker evaluation set for each language (see [Evaluation plan](#evaluation-plan)).
- Settle Pipecat vs LiveKit on the criteria above, once the telephony path is fixed.

## Repository layout

| Path | What |
|---|---|
| `src/loba/bot.py` | Pipeline, services, record capture, error handling |
| `src/loba/flow.py` | Interview rules and Flows nodes |
| `src/loba/config.py`, `config/lingala.yaml` | Language profile |
| `src/loba/record.py`, `metrics.py`, `themes.py` | Call record, latency stages, themes |
| `tests/` | Unit tests (no keys) |
| `harness/` | Eval scenarios and the Gemini judge |
