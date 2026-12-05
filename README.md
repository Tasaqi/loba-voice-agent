# loba-voice-agent

[![CI](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml)

A Lingala voice agent that runs a short qualitative interview about vaccine perceptions, built
with [Pipecat](https://github.com/pipecat-ai/pipecat). It asks for verbal consent, screens out
under-18s, asks open questions with a follow-up that fits each answer, understands answers in
French, handles interruptions, and writes a structured call record with per-stage latency.
Voice-to-voice P95 is under 2 s in the measured calls ([Latency](#latency)).

**Walkthrough video:** _link added after recording, see [VIDEO.md](VIDEO.md)_

## Architecture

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

The LLM never speaks. It listens and extracts facts through one function call per turn (did
they agree? what age? was the answer thin? did they ask to hear it again?), and it is not allowed
to answer any other way (`tool_choice="required"`). Plain Python in [`flow.py`](src/loba/flow.py)
decides the next step and speaks every line word for word from the language profile, re-asks and
"please say that again" included. So the rules hold whatever the LLM says, no line it writes can
reach the caller, and every line can be reviewed by a native speaker.

## Requirements checklist

| #  | Requirement                                       | Where it lives                                                                                         | How to check                                                                                                                                                         |
| -- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1  | Dockerized Python agent with Pipecat              | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml), [`bot.py`](src/loba/bot.py) | `docker compose up --build`, talk at http://localhost:7860/client                                                                                                  |
| 2  | Local browser WebRTC (no SIP, cloud or custom UI) | SmallWebRTC + the runner's built-in client                                                             | The video opens the built-in client                                                                                                                                  |
| 3  | Lingala interview on vaccine perceptions          | [`config/lingala.yaml`](config/lingala.yaml), [`prompts.py`](src/loba/prompts.py)                    | Sample transcripts are in Lingala                                                                                                                                    |
| 4  | Greeting and verbal consent                       | `consent` node, [`flow.py`](src/loba/flow.py); an unclear reply is asked once more, then ends the call | `test_no_consent_ends_politely`, `test_unclear_consent_reasks_once_then_ends`; [`decline.yaml`](harness/scripts/decline.yaml)                                     |
| 5  | 18+ eligibility check                             | `age` node; `after_age` rule in code                                                               | `test_under_18_screened_out` (16, 17), `test_adult_continues` (18, 30), `test_unclear_age_reasks_then_ends`; [`underage.yaml`](harness/scripts/underage.yaml) |
| 6  | Open questions with natural follow-up             | Question nodes; scripted follow-ups per kind of answer (trusts / doubts, worried / not…); the LLM picks the one that fits | `test_follow_up_fits_the_answer`, `test_full_interview_caps_follow_ups`; sample transcript                                                                         |
| 7  | Warm close                                        | `end_completed` node, `end_conversation` action                                                    | Video and sample transcript                                                                                                                                          |
| 8  | Lingala/French code-switching                     | STT: Lingala primary, French secondary; every spoken line is scripted Lingala                          | [`code_switch.yaml`](harness/scripts/code_switch.yaml); French answers in both samples, the bot stays in Lingala                                                   |
| 9  | Interruption handling                             | Pipecat interruptions + `MinWordsUserTurnStartStrategy` (3 words)                                    | [`interruption.yaml`](harness/audio/interruption.yaml) (voice); [`samples/interruption_call.json`](samples/interruption_call.json); `test_interruption_counts_only_while_bot_audio_plays` |
| 10 | Call record: transcript                           | [`record.py`](src/loba/record.py), aggregator turn events in `bot.py`                               | [`samples/`](samples/)                                                                                                                                              |
| 11 | Extracted answers and themes                      | `flow_manager.state["answers"]`; [`themes.py`](src/loba/themes.py) after the call                   | `answers` and `themes` in the samples                                                                                                                              |
| 12 | Basic latency measurements                        | `UserBotLatencyObserver` + [`metrics.py`](src/loba/metrics.py)                                      | Per-turn latency and P50/P95 in each record; `python -m harness.check_latency`; [below](#latency)                                                                  |
| 13 | GitHub repo with run instructions                 | This README                                                                                            | [Quick start](#quick-start)                                                                                                                                           |
| 14 | Brief explanation of design choices               | This README                                                                                            | [Design choices](#design-choices)                                                                                                                                     |
| 15 | One sample call output                            | [`samples/`](samples/)                                                                                | Real voice calls with a simulated caller, not hand-written; see [Sample calls](#sample-calls)                                                                      |
| 16 | Lightweight tests or verification harness         | [`tests/`](tests/), [`harness/`](harness/)                                                           | `uv run pytest`; [evals](#tests-and-evals)                                                                                                                          |
| 17 | 3–5 minute walkthrough video                     | [`VIDEO.md`](VIDEO.md)                                                                                | Full interview, an interruption and a code-switch                                                                                                                    |

## Beyond the brief

Things the brief did not ask for, each added because a real interview needs it:

- **Voice-to-voice P95 under 2 s** (from 6.34 s): one LLM request per turn, cached audio for
  scripted lines, a shorter turn wait. Each turn is split by stage. A gate fails if a record's
  P95 is 2 s or more ([Latency](#latency)).
- **Voice evals as well as unit tests**: scripted and simulated callers spoken by a second
  ElevenLabs voice call into the live bot, with a scripted barge-in test
  ([Tests and evals](#tests-and-evals)).
- **The LLM never writes what the bot says**: every line is scripted, with French glosses for
  native review. Consent, age and follow-up limits are enforced in code.
- **The record keeps only what the caller heard**: an interrupted line is stored up to the
  word where it was cut off. A question the caller talked over is asked again.
- **Failures are spoken**: a provider error gets a Lingala apology and a `provider_error` record.
  Stopping Docker ends live calls first, so their records are still written.
- **New language = new YAML file**: a strict Pydantic profile; Zulu needs no code changes.
- **CI and pre-commit**: ruff and pytest on every push, no keys needed.
- **Research notes**: Lingala provider benchmarks, an evaluation plan with native speakers,
  Pipecat vs LiveKit, and production next steps ([details](docs/details.md)).

Kept out on purpose, as the brief allows: SIP, cloud deployment, a custom web UI.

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
- The first call also synthesizes each scripted line once; later calls replay it from
  `tts_cache/` (mounted as a volume, so it survives rebuilds).
- No audio? Set `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302` in `.env` and restart. On
  macOS, allow incoming connections for Python when the firewall asks.
- Without Docker: `uv sync`, then `uv run python -m loba.bot`.

## Tests and evals

```sh
uv run pytest                   # no keys needed; runs in CI
```

The unit tests prove the rules without audio or an LLM: no consent ends the call, an unclear
consent or age is asked once more and then ends the call, 16 and 17 are screened out, a request
to repeat or an unheard turn gets its scripted line from code, the follow-up picked
for the answer is spoken word for word and stops at the cap, a question the caller talked over is
asked again, an answer is stored as the caller's own words, only scripted sentences are
cached as audio, a provider error ends the call with an apology and a `provider_error` record,
and an interruption counts only when the caller talks over the bot's audio.

The evals run Pipecat's eval tool against the live bot (keys needed). Two kinds:

| Folder                                  | Caller                                                           | Covers                                                    |
| --------------------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------- |
| [`harness/scripts/`](harness/scripts/) | Text turns                                                       | `decline`, `underage`, `code_switch`, `hesitant_caller`  |
| [`harness/audio/`](harness/audio/)     | Spoken by an ElevenLabs male voice, distinct from the bot's Lola | `interruption` (scripted barge-ins), `sample_call` (full simulated call, 2 s latency gate) |

Scripted Lingala lines are checked by their exact text, since GPT-4o as a judge misreads correct
Lingala; only free-form behaviour is judged by the LLM. The text evals passed 4/4 and
`interruption` passed with both barge-ins logged, before the per-answer follow-ups and the
talked-over re-ask; the rerun waits on ElevenLabs quota. [Scenarios and results](docs/details.md#evals).

A golden set, [`harness/golden.yaml`](harness/golden.yaml), checks the LLM's one job on its own:
74 caller replies in Lingala, French and both, each labelled with the function call flow.py
should get (consent yes, no or re-ask; the age; the follow-up the answer needs), including the
turns after a re-ask or a follow-up. It sends each one as the bot's own GPT-4o request, after the
earlier turns of the call, with no bot or audio running, in a few seconds. It led to four
fixes (a one-word source got no follow-up; "not now" was re-asked, not declined; detailed
answers got follow-ups they didn't need; "ok" was re-asked, not taken as a yes). Two borderline
answers accept either follow-up choice. Four runs scored 71 to 74 of 74, consent and age right
every time. With the call's earlier turns in context, GPT-4o sometimes wrote its own follow-up
instead of picking one; the LLM now must call a function every turn, and four runs since scored
73 or 74 of 74 ([results](docs/details.md#golden-set)).

```sh
uv run python -m loba.bot                                                              # terminal 1
uv run --group evals python -m pipecat.evals run harness/scripts --logs-dir eval_logs  # terminal 2
uv run --group evals python -m pipecat.evals run harness/audio/interruption.yaml --audio --record-dir eval_logs
uv run python -m harness.golden                 # golden set; no bot needed, OPENAI_API_KEY only
uv run python -m harness.check_latency          # newest call record: P50/P95 per stage, fails if P95 >= 2 s
```

## Sample calls

Both are real voice calls into the bot by a simulated caller, not hand-written. The bot runs as
on a real call (STT, LLM, TTS), so transcripts and latency are real.

- [`samples/interruption_call.json`](samples/interruption_call.json), current design. The
  caller cuts into the greeting and into the first question; each time the bot stops, hears the
  request and asks again. Both interruptions are logged; total P95 1.88 s over 5 turns.
  The script stops after the first answer, so the outcome is `disconnected`.
- [`samples/sample_call.json`](samples/sample_call.json), a full interview from before the
  latency work (two LLM requests per turn): consent, age, all four questions, two follow-ups,
  warm close, outcome `completed`. Its P95 is 6.34 s. A full call on the current design is
  [`harness/audio/sample_call.yaml`](harness/audio/sample_call.yaml); its record replaces this
  sample once rerun ([what the old one shows](docs/details.md#the-sample-call)).

## Design choices

**Cascade, not speech-to-speech.** Speech-to-speech models are faster, but their Lingala support
is limited or undocumented, and they hide the stages. A cascade lets each stage use the provider
best at Lingala ([provider choice](docs/details.md#provider-choice)), lets code enforce the
interview rules between turns, and makes per-stage latency measurable.

**Pipecat Flows for the interview.** Each step (consent, age, each question, close) is a node with
its own prompt and functions. The LLM fills in function arguments; [`flow.py`](src/loba/flow.py)
picks the next node with plain rules that are unit-tested. Consent, the 18+ screen, the age
retry and the follow-up cap are decided in code, not by the LLM.

**Every line is scripted, and the LLM can't speak.** The greeting, re-asks, questions,
follow-ups, closes and the "please say that again" line come word for word from the profile, so
a native speaker can review all of them. The LLM must answer every turn with a function call
(`tool_choice="required"`): with the call's earlier turns in its context, GPT-4o otherwise
sometimes wrote a follow-up of its own instead of picking one, which the bot would have spoken.
A caller asking to hear the question again is `record_answer(repeat=true)`, an unclear consent
is `record_consent(answer="unclear")`, and a turn STT could not transcribe is `ask_again`; code
speaks each line. Code speaks each node's line before the LLM runs, so a turn costs one short GPT-4o
request (the function call) instead of two. Each question has scripted follow-ups for different
kinds of answer: a caller who trusts vaccines is asked for an example, one who doubts them what
would help them trust; a worry is explored, "no worries" turns to the people around them. In that
same function call the LLM picks the one that fits (by an English description), or none when the
answer already says why or how in more than a sentence, and code asks it at most once. So the
follow-up responds to the answer at no extra latency. LLM-written follow-ups were slower and sometimes wrong (French
words, invented details, a leading "don't you think…"). The stored answer is the caller's transcribed words, not an LLM
paraphrase.

**Cached audio for scripted lines.** [`tts.py`](src/loba/tts.py) saves each scripted sentence's
audio and word timings in `tts_cache/` and replays it on later calls, so TTS adds ~0.02 s
instead of ~0.7 s. Word timings are kept, so an interrupted line still records only the words
the caller heard. LLM text is never cached.

**Code-switching on one engine.** STT runs with Lingala as the primary language and French as a
secondary one, so a French answer needs no second engine; the bot always replies in Lingala.

**Turn-taking.** Silero VAD and Smart Turn v3 decide when the caller has finished. When Smart
Turn judges a Lingala answer unfinished, it waits 0.8 s of silence before ending the turn (its
default is 3 s; set in the profile). While the bot speaks, interrupting it takes three words, so
backchannels like "ee" or "mm" don't cut it off. If the caller spoke but STT returned no text,
the bot asks once, in Lingala, to repeat. A finished turn waits up to 1 s for the final Lingala
transcript; it ends the moment the transcript arrives. If the caller talks over a question before
hearing it, their words join the previous answer and the question is asked again.

**GPT-4o, not a smaller model.** GPT-4.1-mini was tried for speed: no lower P95 in the call, and
it misread Lingala (a "yes" recorded as "no", 16 read as 15).

**One language profile.** Everything Lingala-specific (spoken text, questions, follow-ups,
language codes, TTS model, limits) lives in [`config/lingala.yaml`](config/lingala.yaml),
validated by a strict Pydantic model. Adding Zulu is a new profile file plus
`LOBA_PROFILE=config/zulu.yaml`; no code changes.

**Failures are spoken, not silent.** If any provider errors, the bot says a short apology in
Lingala, ends the call, and the record is marked `provider_error` with the error.

**Typed call record.** [`record.py`](src/loba/record.py) is a Pydantic schema: outcome, consent,
age, transcript, answers per question, themes, interruptions, per-turn latency and P50/P95.

## Latency

Each turn runs from the caller going silent to the bot's first audio, measured by Pipecat's
`UserBotLatencyObserver` against the Docker container on a laptop
([notes](docs/details.md#latency-notes)). "Before" is the old sample call (9 turns); "now" is
the 9 turns of the two latest voice calls on the current design: the interruption sample and a
full call cut short when the ElevenLabs quota ran out.

| Stage                                   | Before P50 | Before P95 | Now P50 | Now P95 |
| --------------------------------------- | ---------- | ---------- | ------- | ------- |
| Endpointing (VAD wait + turn detection) | 0.25       | 3.15       | 0.21    | 0.54    |
| STT                                     | 0.32       | 0.43       | 0.30    | 0.53    |
| LLM (function call)                     | 2.12       | 2.37       | 0.83    | 0.95    |
| TTS (to first audio)                    | 0.68       | 1.29       | 0.02    | 0.03    |
| Other (pipeline, transport)             | 0.05       | 0.49       | 0.01    | 0.01    |
| **Total**                               | 3.65       | 6.34       | 1.36    | **1.93** |

All in seconds. What moved it: one GPT-4o request per turn instead of two, cached audio for
scripted lines, and a 0.8 s Smart Turn wait instead of 3 s. GPT-4o is now most of every turn.
Nine turns is a small sample; `python -m harness.check_latency` checks any new record.

## Limitations

- **Lingala quality is unmeasured here.** The STT figure is vendor-reported on clean read speech,
  and nobody has yet rated the v4 Turbo voice. Both are likely weaker than for French or English.
- **The Lingala wording needs native review.** A non-native speaker drafted every line in
  `lingala.yaml`, follow-ups included (French glosses beside each).
- **Follow-ups are picked, not written.** Two per question cover the common kinds of answer, but
  they can't name a detail the caller said, as an LLM-written one could; the trade was speed and
  reviewable wording.
- **The 0.8 s turn wait can split a slow answer.** The bot then starts the next question and the
  caller talks over it. Code catches that (the question was cut off before it was heard): the
  words join the previous answer and the question is asked again. Smart Turn has not been tuned
  or tested with native speakers.
- **STT is weak on short Lingala replies.** One simulated "Ee" came back as "Iii" and counted
  as consent. The profile now lists the yes and no words and treats a lone sound as unclear, so
  consent is asked again (not yet tested live). Its language detection labelled every turn `fr`,
  so the record no longer stores a per-turn language.
- **No full call on the current design yet.** The ElevenLabs quota ran out mid-run; the latency
  figures come from 9 turns of two shorter calls.
- **Any provider error ends the call.** There is no failover yet.
- **Themes are LLM-generated** English labels from the answers, not coded by a researcher.
- **The callers are synthetic.** The voice evals use one ElevenLabs voice reading clean French
  and Lingala; GPT-4o simulates and judges a GPT-4o bot, so it can share the bot's blind spots.
- **Single process, local only.** Records are JSON files; there is no storage or PII redaction.

More in [docs/details.md](docs/details.md): provider evidence, evaluation plan, Pipecat vs
LiveKit, next steps for production, repository layout.
