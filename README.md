# loba-voice-agent

[![CI](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml)

A Lingala voice agent, built with [Pipecat](https://github.com/pipecat-ai/pipecat), that runs a
short interview about how people feel about vaccines. It asks for consent, screens out under-18s,
asks four open questions with a follow-up that fits each answer, understands French, handles
interruptions, and saves a call record. Voice-to-voice P95 is under 2 s.

**Walkthrough video:** _link added after recording, see [VIDEO.md](VIDEO.md)_

## Quick start

You need Docker, an [ElevenLabs](https://elevenlabs.io) API key and voice ID, and an
[OpenAI](https://platform.openai.com/api-keys) API key ([how to get them](docs/details.md#getting-the-keys)).

```sh
cp .env.example .env        # fill in the three keys
docker compose up --build
```

Open http://localhost:7860/client (use `localhost`, so the browser allows the microphone), start
the call and talk. When the call ends, its record is saved to `call_records/<call_id>.json`.

- The first call can take about 30 s to connect, and it records each scripted line's audio once
  into `tts_cache/`; later calls start in a second.
- No audio? Set `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302` in `.env` and restart.
- Without Docker: `uv sync`, then `uv run python -m loba.bot`.

## How it works

```mermaid
flowchart LR
    B([Browser<br/>/client]) <-->|WebRTC audio| T[SmallWebRTC<br/>transport]
    T --> STT[ElevenLabs Scribe<br/>Lingala + French]
    STT --> U[User aggregator<br/>VAD, Smart Turn,<br/>3-word interrupt]
    U --> LLM[GPT-4o<br/>function calls only]
    LLM <-.->|function calls| F[flow.py rules<br/>consent, 18+,<br/>follow-up cap]
    F -->|scripted line| TTS[ElevenLabs v4 Turbo<br/>+ cached lines]
    TTS --> T
    O[Observers:<br/>latency, turns,<br/>interruptions] -.-> R[(call_records/<br/>id.json)]
```

**The LLM never speaks.** Each turn, GPT-4o makes one function call that reads the caller's
reply: did they agree, what age, which follow-up fits, did they ask to hear it again. It isn't
allowed to answer any other way. Plain Python in [`flow.py`](src/loba/flow.py) applies the rules
and speaks the next line word for word from [`config/lingala.yaml`](config/lingala.yaml). So
the rules hold whatever the LLM does, and a native speaker can review every line the bot says.

## Requirements checklist

| #  | Requirement                    | Where                                                                  | How to check                                                                                     |
| -- | ------------------------------ | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| 1  | Dockerized Pipecat agent       | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) | `docker compose up --build`                                                                      |
| 2  | Local browser WebRTC           | SmallWebRTC and the runner's built-in client                           | http://localhost:7860/client                                                                     |
| 3  | Lingala interview on vaccines  | [`config/lingala.yaml`](config/lingala.yaml)                           | [Sample calls](#sample-calls)                                                                    |
| 4  | Greeting and verbal consent    | `consent` step in [`flow.py`](src/loba/flow.py)                        | `test_no_consent_ends_politely`, [`decline.yaml`](harness/scripts/decline.yaml)                  |
| 5  | 18+ check                      | `age` step, `after_age` rule                                           | `test_under_18_screened_out`, [`underage.yaml`](harness/scripts/underage.yaml)                   |
| 6  | Open questions with follow-ups | Scripted follow-ups per kind of answer; the LLM picks one              | `test_follow_up_fits_the_answer`, [golden set](#tests-and-evals)                                 |
| 7  | Warm close                     | `end_completed` step                                                   | Sample transcript                                                                                |
| 8  | Lingala/French code-switching  | STT with Lingala primary, French secondary                             | [`code_switch.yaml`](harness/scripts/code_switch.yaml)                                           |
| 9  | Interruptions                  | Pipecat interruptions, 3 words to interrupt                            | [`interruption.yaml`](harness/audio/interruption.yaml), [sample](samples/interruption_call.json) |
| 10 | Call record with transcript    | [`record.py`](src/loba/record.py)                                      | [`samples/`](samples/)                                                                           |
| 11 | Extracted answers and themes   | Answers in the flow state, [`themes.py`](src/loba/themes.py)           | `answers` and `themes` in the samples                                                            |
| 12 | Latency measurements           | [`metrics.py`](src/loba/metrics.py), per turn and per stage            | [Latency](#latency), `python -m harness.check_latency`                                           |
| 13 | Run instructions               | This README                                                            | [Quick start](#quick-start)                                                                      |
| 14 | Design choices                 | This README                                                            | [Design choices](#design-choices)                                                                |
| 15 | Sample call output             | [`samples/`](samples/)                                                 | [Sample calls](#sample-calls)                                                                    |
| 16 | Tests or verification harness  | [`tests/`](tests/), [`harness/`](harness/)                             | [Tests and evals](#tests-and-evals)                                                              |
| 17 | 3–5 minute video               | [`VIDEO.md`](VIDEO.md)                                                 | Link above                                                                                       |

Also added, beyond the brief: the latency work, voice evals, a golden set, cached audio, a profile
per language, and CI ([list](docs/details.md#beyond-the-brief)).

## Tests and evals

```sh
uv run pytest                                   # unit tests: no keys needed, runs in CI
uv run python -m harness.golden                 # golden set: OPENAI_API_KEY only, no bot
uv run python -m loba.bot                       # then, in a second terminal, the evals:
uv run --group evals python -m pipecat.evals run harness/scripts --logs-dir eval_logs
uv run --group evals python -m pipecat.evals run harness/audio/interruption.yaml --audio --record-dir eval_logs
uv run python -m harness.check_latency          # P50/P95 of the newest call, fails if P95 >= 2 s
```

- **Unit tests** check every rule in code, without audio or an LLM: consent, the 18+ screen,
  retries, the follow-up cap, interruptions, the audio cache and provider errors.
- **Golden set** ([`harness/golden.yaml`](harness/golden.yaml)): 74 caller replies in Lingala,
  French and both, each labelled with the function call the bot should make. Each is sent to
  GPT-4o exactly as the bot sends it, after the earlier turns of a call. It scores 73–74 of 74
  and has led to five fixes so far ([results](docs/details.md#golden-set)).
- **Evals** run Pipecat's eval tool against the live bot, with text callers (decline, underage,
  code-switch, a hesitant caller) and voice callers (interruptions, a full call)
  ([scenarios and results](docs/details.md#evals)).

## Sample calls

Both are real voice calls into the bot by a simulated caller, so the transcripts and latency are
real.

- [`samples/interruption_call.json`](samples/interruption_call.json): the caller cuts into the
  greeting and the first question; the bot stops and asks again both times. P95 1.88 s.
- [`samples/sample_call.json`](samples/sample_call.json): a full interview (consent, age, four
  questions, two follow-ups, close), recorded before the latency work, so its P95 is 6.34 s.

## Design choices

- **A cascade (STT, LLM, TTS), not speech-to-speech.** Speech-to-speech models have limited or
  undocumented Lingala support and hide the stages. A cascade uses the best provider for Lingala
  at each stage, lets code enforce the rules, and shows where the time goes.
- **Pipecat Flows, with the rules in code.** Each step is a node. The LLM only fills in function
  arguments; consent, the 18+ screen, retries and the follow-up cap are plain, tested Python.
- **Every line is scripted.** Follow-ups are written per kind of answer and the LLM picks one.
  LLM-written follow-ups were slower and sometimes wrong (French words, invented details).
- **Cached audio** for scripted lines brings TTS from about 0.7 s to 0.02 s.
- **One engine for Lingala and French.** STT takes both, and the bot always replies in Lingala.
- **One profile per language.** Adding Zulu is a new YAML file, with no code changes.

Full reasoning, including turn-taking and why GPT-4o over a smaller model:
[design choices](docs/details.md#design-choices).

## Latency

Seconds from the caller going silent to the bot's first audio, measured on a laptop. "Before" is
the old sample call; "now" is 9 turns from two calls on the current design.

| Stage                | Before P95 | Now P50 | Now P95  |
| -------------------- | ---------- | ------- | -------- |
| Turn detection       | 3.15       | 0.21    | 0.54     |
| STT                  | 0.43       | 0.30    | 0.53     |
| LLM (function call)  | 2.37       | 0.83    | 0.95     |
| TTS (to first audio) | 1.29       | 0.02    | 0.03     |
| Other                | 0.49       | 0.01    | 0.01     |
| **Total**            | 6.34       | 1.36    | **1.93** |

What moved it: one GPT-4o request per turn instead of two, cached audio, and a 0.8 s turn wait
instead of 3 s. Nine turns is a small sample ([notes](docs/details.md#latency-notes)).

## Limitations

- **The Lingala needs native review.** A non-native speaker wrote every line, with French glosses.
- **Lingala quality is unmeasured.** No native speaker has tested the STT or rated the voice.
- **Callers are synthetic.** The evals use one ElevenLabs voice, and GPT-4o plays and judges them.
- **No full call on the current design yet,** and the newest changes are untested live: the
  ElevenLabs quota ran out.
- **Local only.** Records are JSON files, with no failover, storage or PII redaction.

All limitations: [docs/details.md](docs/details.md#limitations). Also there: provider evidence,
the evaluation plan, Pipecat vs LiveKit, and next steps for production.
