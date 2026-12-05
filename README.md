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
    U --> LLM[GPT-4o<br/>+ Pipecat Flows]
    LLM --> TTS[ElevenLabs v4 Turbo<br/>Lingala voice]
    TTS --> T
    LLM <-.->|function calls| F[flow.py rules<br/>consent, 18+,<br/>follow-up cap]
    O[Observers:<br/>latency, language,<br/>turns, errors] -.-> R[(call_records/<br/>id.json)]
```

The LLM only extracts facts through function calls (did they agree? what age? what did they
answer?). Plain Python in [`flow.py`](src/loba/flow.py) decides every transition, so the rules
hold whatever the LLM says.

## Requirements checklist

| #  | Requirement                                       | Where it lives                                                                                         | How to check                                                                                                                                                         |
| -- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1  | Dockerized Python agent with Pipecat              | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), [`bot.py`](src/loba/bot.py) | `docker compose up --build`, talk at http://localhost:7860/client                                                                                                  |
| 2  | Local browser WebRTC (no SIP, cloud or custom UI) | SmallWebRTC + the runner's built-in client                                                             | The video opens the built-in client                                                                                                                                  |
| 3  | Lingala interview on vaccine perceptions          | [`config/lingala.yaml`](config/lingala.yaml), [`prompts.py`](src/loba/prompts.py)                    | Sample transcript is in Lingala                                                                                                                                      |
| 4  | Greeting and verbal consent                       | `consent` node, [`flow.py`](src/loba/flow.py)                                                       | `test_no_consent_ends_politely`; [`decline.yaml`](harness/scripts/decline.yaml)                                                                                   |
| 5  | 18+ eligibility check                             | `age` node; `after_age` rule in code                                                               | `test_under_18_screened_out` (16, 17), `test_adult_continues` (18, 30), `test_unclear_age_reasks_then_ends`; [`underage.yaml`](harness/scripts/underage.yaml) |
| 6  | Open questions with natural follow-up             | question nodes; `max_follow_ups` in config                                                           | `test_full_interview_caps_follow_ups`; sample transcript                                                                                                           |
| 7  | Warm close                                        | `end_completed` node, `end_conversation` action                                                    | Video and sample transcript                                                                                                                                          |
| 8  | Lingala/French code-switching                     | STT: Lingala primary, French secondary, language detection; prompt rule "always reply in Lingala"      | [`code_switch.yaml`](harness/scripts/code_switch.yaml); the sample's `trust` answer is in French, the bot's reply in Lingala |
| 9  | Interruption handling                             | Pipecat interruptions + `MinWordsUserTurnStartStrategy` (3 words)                                    | Video; `test_interruption_counts_only_while_bot_audio_plays`; `interruptions` in the call record                                                                                                                          |
| 10 | Call record: transcript                           | [`record.py`](src/loba/record.py), aggregator turn events in `bot.py`                               | [`samples/sample_call.json`](samples/sample_call.json) |
| 11 | Extracted answers and themes                      | `flow_manager.state["answers"]`; [`themes.py`](src/loba/themes.py) after the call                   | `answers` and `themes` in the sample                                                                                                                             |
| 12 | Basic latency measurements                        | `UserBotLatencyObserver` + [`metrics.py`](src/loba/metrics.py)                                      | Per-turn latency and P50/P95 in the sample and [below](#latency)                                                                                                      |
| 13 | GitHub repo with run instructions                 | This README                                                                                            | [Quick start](#quick-start)                                                                                                                                           |
| 14 | Brief explanation of design choices               | This README                                                                                            | [Design choices](#design-choices)                                                                                                                                     |
| 15 | One sample call output                            | [`samples/sample_call.json`](samples/sample_call.json)                                                | A full voice call with a simulated caller, not hand-written; see [Sample call](#sample-call) |
| 16 | Lightweight tests or verification harness         | [`tests/`](tests/), [`harness/scripts/`](harness/scripts/)                                           | `uv run pytest`; [evals](#tests-and-evals)                                                                                                                          |
| 17 | 3–5 minute walkthrough video                     | [`VIDEO.md`](VIDEO.md)                                                                                | Full interview, an interruption and a code-switch                                                                                                                    |

## Quick start

You need Docker, an [ElevenLabs](https://elevenlabs.io) API key with a voice ID, and an
[OpenAI](https://platform.openai.com/api-keys) API key
([step-by-step](docs/details.md#getting-the-keys)).

```sh
cp .env.example .env        # then fill in the three keys
docker compose up --build
```

Open http://localhost:7860/client, start the call and allow the microphone. The agent greets
you in Lingala. When the call ends, its record is written to `call_records/<call_id>.json`.
Stopping the container ends live calls first, so their records are still written.

- Use `localhost`, not the `http://0.0.0.0:7860` the server prints: browsers allow the microphone
  only on localhost or HTTPS.
- The first call after a start can take up to about 30 s to connect; later ones about a second.
- No audio? Set `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302` in `.env` and restart. On
  macOS, allow incoming connections for Python when the firewall asks.
- Without Docker: `uv sync`, then `uv run python -m loba.bot`.

## Tests and evals

```sh
uv run pytest                   # no keys needed; runs in CI
```

The unit tests prove the rules without audio or an LLM: no consent ends the call, 16 and 17 are
screened out, an unclear age is asked once more and then ends the call, follow-ups stop at the
cap, a provider error ends the call with an apology and a `provider_error` record, and an
interruption counts only when the caller talks over the bot's audio.

The evals run Pipecat's eval tool against the live bot (keys needed; GPT-4o is the judge):
`decline`, `underage`, `code_switch`, and a simulated `hesitant_caller` who drifts into French.
All 4 passed in each of two full runs. They send text turns, so they test the interview logic,
not speech. [Scenarios and results](docs/details.md#evals).

```sh
uv run python -m loba.bot                                                              # terminal 1
uv run --group evals python -m pipecat.evals run harness/scripts --logs-dir eval_logs  # terminal 2
```

## Sample call

[`samples/sample_call.json`](samples/sample_call.json) is a full voice call with a simulated
caller: GPT-4o plays a Kinshasa trader who mixes Lingala and French, and an ElevenLabs voice
speaks her lines. The bot runs as on a real call, so transcript and latency are real. It shows
consent, the age, all four questions (one answered fully in French), two follow-ups and the warm
close. Where it goes wrong (STT dropped words twice, every turn labelled `fr`) is written up in
[The sample call](docs/details.md#the-sample-call).

## Design choices

**Cascade, not speech-to-speech.** Speech-to-speech models are faster, but their Lingala support
is limited or undocumented, and they hide the stages. A cascade lets each stage use the provider
best at Lingala ([provider choice](docs/details.md#provider-choice)), lets code enforce the
interview rules between turns, and makes per-stage latency measurable.

**Pipecat Flows for the interview.** Each step (consent, age, each question, close) is a node with
its own prompt and functions. The LLM fills in function arguments; [`flow.py`](src/loba/flow.py)
picks the next node with plain rules that are unit-tested. Consent, the 18+ screen, the age
retry and the follow-up cap are decided in code, not by the LLM.

**Code-switching on one engine.** STT runs with Lingala as the primary language and French as a
secondary one, so a French answer needs no second engine; the bot always replies in Lingala.

**Turn-taking.** Silero VAD and Smart Turn v3 decide when the caller has finished. While the bot
speaks, interrupting it takes three words, so backchannels like "ee" or "mm" don't cut it off.
If the caller spoke but STT returned no text, the bot asks once, in Lingala, to repeat, instead
of waiting in silence. A finished turn waits up to 1 s for the final Lingala transcript (Pipecat's
default of 0.41 s split turns in real calls); it ends the moment the transcript arrives.

**Scripted lines.** The greeting, the age question, both re-asks and every interview question
come word for word from the profile, so a native speaker can review all of them. A looser
instruction ("thank them, then ask") once let the LLM skip a question. Only follow-ups are written
by the LLM, and they must be open and neutral.

**One language profile.** Everything Lingala-specific (spoken text, questions, language codes, TTS
model, limits) lives in [`config/lingala.yaml`](config/lingala.yaml), validated by a strict
Pydantic model. Adding Zulu is a new profile file plus `LOBA_PROFILE=config/zulu.yaml`; no code
changes.

**Failures are spoken, not silent.** If any provider errors, the bot says a short apology in
Lingala, ends the call, and the record is marked `provider_error` with the error.

**Typed call record.** [`record.py`](src/loba/record.py) is a Pydantic schema: outcome, consent,
age, transcript, answers per question, themes, interruptions, per-turn latency and P50/P95.

## Latency

From the 9 measured turns of the sample call, against the Docker container on a laptop. Each turn
runs from the caller going silent to the bot's first audio ([notes](docs/details.md#latency-notes)).

| Stage                                   | P50 (s) | P95 (s) |
| --------------------------------------- | ------- | ------- |
| Endpointing (VAD wait + turn detection) | 0.25    | 3.15    |
| STT                                     | 0.32    | 0.43    |
| LLM (to first speakable text)           | 2.12    | 2.37    |
| TTS (to first audio)                    | 0.68    | 1.29    |
| Other (pipeline, transport)             | 0.05    | 0.49    |
| **Total**                               | 3.65    | 6.34    |

The LLM dominates: each answer costs two GPT-4o requests (`record_answer`, then the next line).
The endpointing P95 is Smart Turn waiting ~3 s on two finished Lingala answers.

## Limitations

- **Lingala quality is unmeasured here.** The STT figure is vendor-reported on clean read speech,
  and nobody has yet rated the v4 Turbo voice. Both are likely weaker than for French or English.
- **The Lingala wording needs native review.** A non-native speaker drafted the questions and
  lines in `lingala.yaml` (French glosses beside each).
- **Smart Turn v3 waits too long on some Lingala turns.** It has not been tuned or tested with
  native speakers.
- **The per-turn language in the record is not reliable.** The realtime STT tagged all 10 user
  turns in the sample `fr`, including Lingala ones.
- **Any provider error ends the call.** There is no failover yet.
- **Themes are LLM-generated** English labels from the answers, not coded by a researcher.
- **The gating evals use text turns**, so they don't cover STT or interruptions; the sample call
  covers speech once, with a synthetic voice. GPT-4o judges a GPT-4o bot, so the judge can share
  the bot's blind spots.
- **Single process, local only.** Records are JSON files; there is no storage or PII redaction.

More in [docs/details.md](docs/details.md): provider evidence, evaluation plan, Pipecat vs
LiveKit, next steps for production, repository layout.
