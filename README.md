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
| 8  | Lingala/French code-switching                     | STT: Lingala primary, French secondary, language detection; prompt rule "always reply in Lingala"      | [`code_switch.yaml`](harness/scripts/code_switch.yaml); `language` per user turn in the call record                                                               |
| 9  | Interruption handling                             | Pipecat interruptions + `MinWordsUserTurnStartStrategy` (3 words)                                    | Video; `test_interruption_counts_only_while_bot_audio_plays`; `interruptions` in the call record                                                                                                                          |
| 10 | Call record: transcript                           | [`record.py`](src/loba/record.py), aggregator turn events in `bot.py`                               | [`samples/sample_call.json`](samples/)                                                                                                                              |
| 11 | Extracted answers and themes                      | `flow_manager.state["answers"]`; [`themes.py`](src/loba/themes.py) after the call                   | `answers` and `themes` in the sample                                                                                                                             |
| 12 | Basic latency measurements                        | `UserBotLatencyObserver` + [`metrics.py`](src/loba/metrics.py)                                      | Per-turn latency and P50/P95 in the sample and [below](#latency)                                                                                                      |
| 13 | GitHub repo with run instructions                 | This README                                                                                            | [Quick start](#quick-start)                                                                                                                                           |
| 14 | Brief explanation of design choices               | This README                                                                                            | [Design choices](#design-choices)                                                                                                                                     |
| 15 | One sample call output                            | [`samples/sample_call.json`](samples/)                                                                | A full voice call with a simulated caller, not hand-written                                                                                                                                    |
| 16 | Lightweight tests or verification harness         | [`tests/`](tests/), [`harness/scripts/`](harness/scripts/)                                           | `uv run pytest`; [evals](#tests-and-evals)                                                                                                                          |
| 17 | 3–5 minute walkthrough video                     | [`VIDEO.md`](VIDEO.md)                                                                                | Full interview, an interruption and a code-switch                                                                                                                    |

## Quick start

You need Docker, an [ElevenLabs](https://elevenlabs.io) API key with a voice ID, and an
[OpenAI](https://platform.openai.com/api-keys) API key.

```sh
cp .env.example .env        # then fill in the three keys
docker compose up --build
```

### Getting the keys

Menu names can move; the links go straight to each page.

**`OPENAI_API_KEY`**
1. Sign in at [platform.openai.com](https://platform.openai.com). API billing is separate from a
   ChatGPT subscription: add a payment method or credits under **Settings → Billing**.
2. Open [API keys](https://platform.openai.com/api-keys) and choose **Create new secret key**.
3. Copy it into `.env` right away; it is shown only once.

**`ELEVENLABS_API_KEY`**
1. Sign in at [elevenlabs.io](https://elevenlabs.io). The free tier's credits run out after a
   few test calls; a paid plan is safer for a full demo.
2. Open [API keys](https://elevenlabs.io/app/settings/api-keys) and create a key. If it asks for
   permissions, allow **Speech to Text**, **Text to Speech** and read access to **Voices**.
3. Copy it into `.env`.

**`ELEVENLABS_VOICE_ID`**
1. Pick a voice in the [Voice Library](https://elevenlabs.io/app/voice-library) and add it to
   **My Voices**. Any voice works: the model, not the voice, speaks Lingala, so the library's
   language filter (often empty for Lingala) isn't needed. Searching by accent helps.
2. In **My Voices**, open the voice's menu and copy its **voice ID** into `.env`.
3. Before a demo, listen to a Lingala line from [`config/lingala.yaml`](config/lingala.yaml) in
   that voice in the ElevenLabs text-to-speech page; voices differ a lot in Lingala.

`.env` is gitignored. Never commit it or paste keys into issues or chats.

Open http://localhost:7860/client, start the call and allow the microphone. The agent greets
you in Lingala. When the call ends, its record is written to `call_records/<call_id>.json`.
Stopping the container ends live calls first, so their records are still written.

Use `localhost`, not the `http://0.0.0.0:7860` the server prints: browsers allow the microphone
only on localhost or HTTPS. The first call after a start can take up to about 30 s to connect;
later calls connect in about a second.

Without Docker: `uv sync`, then `uv run python -m loba.bot`.

**If the page loads but there is no audio:** set `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302`
in `.env` and restart. On macOS, allow incoming connections for Python when the firewall asks.

## Tests and evals

```sh
uv run pytest                   # no keys needed; runs in CI
```

The unit tests prove the rules without audio or an LLM: no consent ends the call, 16 and 17 are
screened out, an unclear age is asked once more and then ends the call, follow-ups stop at the
cap, a provider error ends the call with an apology and a `provider_error` record, and an
interruption counts only when the caller talks over the bot's audio.

The evals use Pipecat's eval tool against the running bot (keys needed; GPT-4o is the judge):

```sh
uv run python -m loba.bot                                         # terminal 1
uv run --group evals python -m pipecat.evals run harness/scripts --logs-dir eval_logs  # terminal 2
```

| Scenario            | Kind      | Checks                                                                              |
| ------------------- | --------- | ----------------------------------------------------------------------------------- |
| `decline`         | scripted  | `record_consent(agreed=false)`, then the decline node; nothing more is asked      |
| `underage`        | scripted  | `record_age(16)`, then the ineligible node, before any question                   |
| `code_switch`     | scripted  | French answers; every reply stays in Lingala, no medical advice                     |
| `hesitant_caller` | simulated | An LLM plays a hesitant respondent who drifts into French; the whole call is judged |

**Results** (4 December 2026, against the Docker container): 4/4 scenarios passed in each of two
full runs. In both, the simulated caller finished the interview: outcome `completed`, all four
questions answered, one or two follow-ups. Each run takes about 1 min 45 s.

The evals caught two real bugs on the way: the LLM once skipped a question after "thank them,
then ask" (fixed by scripting every line word for word) and once asked a leading follow-up,
"don't you think…" (fixed in the follow-up prompt). The judge reads Lingala through GPT-4o, so
borderline replies can be judged either way; criteria name the expected question to limit that.

The evals send text turns, so they test the interview logic and the language rule, not speech.

**Sample call.** [`samples/sample_call.json`](samples/sample_call.json) comes from a full voice
call with a simulated caller, not a person: GPT-4o plays a Kinshasa trader who mixes Lingala and
French, and an ElevenLabs voice speaks her lines into the bot. The bot runs exactly as on a real
call (STT, LLM, TTS), so the record's transcript, detected languages and latency are real.

```sh
uv run --group evals python -m pipecat.evals run harness/sample_call.yaml --audio --record-dir eval_logs  # writes a WAV too
```

What it shows: consent asked again after a bare "Eh", all four questions, two follow-ups, the
warm close, outcome `completed`. The caller said her age in Lingala, *tuku mibale na mibale*
(22, though her persona says 32), and the bot recorded 22. One answer lost its first sentence in
STT. The simulated caller never talks over the bot, so the sample has no interruption; a scripted
audio run did interrupt the greeting, and the bot stopped, re-asked and logged it.

Two bugs came out of building it:

- Interruptions were never logged on real calls: Pipecat closes the bot's turn when the LLM text
  ends, before the audio does. They are now counted from the bot's speaking state.
- ElevenLabs Text-to-Dialogue, the streaming endpoint for v3/v4, sometimes ended a reply with no
  audio, mostly right after an interruption, and the call ended with an apology. The bot now uses
  the HTTP endpoint, one request per sentence; it has not failed since.

## Design choices

**Cascade, not speech-to-speech.** Speech-to-speech models are faster, but their Lingala support is
limited or undocumented, and they hide the stages. A cascade lets each stage use the provider best at Lingala,
lets code enforce the interview rules between turns, and makes per-stage latency measurable.

**Pipecat Flows for the interview.** Each step (consent, age, each question, close) is a node with
its own prompt and functions. The LLM fills in function arguments; [`flow.py`](src/loba/flow.py)
picks the next node with plain rules that are unit-tested. Consent, the 18+ screen, the age
retry and the follow-up cap are decided in code, not by the LLM.

**Code-switching on one engine.** STT runs with Lingala as the primary language and French as a
secondary one, and reports the detected language of each turn; the call record keeps it.
Detection only picks between the two, so a turn in another language (English, say) is
labelled `fr`.

**Turn-taking.** Silero VAD and Smart Turn v3 decide when the caller has finished. While the bot
speaks, interrupting it takes three words, so backchannels like "ee" or "mm" don't cut it off.
If the caller spoke but STT returned no text, the bot asks once, in Lingala, to repeat, instead
of waiting in silence. A finished turn waits up to 1 s for the final Lingala transcript (Pipecat's
default of 0.41 s split turns in real calls); it ends the moment the transcript arrives.

**Scripted lines.** The greeting, the age question, both re-asks and every interview question
come word for word from the profile, so a native speaker can review all of them. Each step tells
the LLM to "say exactly this and nothing else". A looser instruction ("thank them, then ask")
once let it skip a question; the `hesitant_caller` eval now fails if any question is skipped.
Only follow-ups are written by the LLM, and they must be open and neutral.

**One language profile.** Everything Lingala-specific (spoken text, questions, language codes, TTS
model, limits) lives in [`config/lingala.yaml`](config/lingala.yaml), validated by a strict
Pydantic model. Adding Zulu is a new profile file plus `LOBA_PROFILE=config/zulu.yaml`; no code
changes.

**Failures are spoken, not silent.** If any provider errors, the bot says a short apology in
Lingala, ends the call, and the record is marked `provider_error` with the error.

**Typed call record.** [`record.py`](src/loba/record.py) is a Pydantic schema: outcome, consent,
age, transcript with detected language per user turn, answers per question, themes,
interruptions, per-turn latency and P50/P95.

## Provider choice

Lingala benchmarks are sparse and mostly vendor-reported, so each pick is the best *published*
option, with a check built into the harness where evidence is thin. The figures are collected in
[Lingala Model Benchmarks](https://claude.ai/artifact/4DJuyRNavjSUaXXP9NoPB8).

| Stage                             | Choice                                     | Evidence                                                                                                                                                       | Why                                                                                                            |
| --------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| STT                               | ElevenLabs Scribe (realtime v2 in the bot) | 13.9% WER on FLEURS Lingala for Scribe v1 (vendor-reported; next best Gemini Flash 2 at 24.7%, Whisper Large v3 at 69.3%). No published figure for realtime v2 | Lowest published Lingala WER; also handles French, so code-switched turns stay on one engine                   |
| LLM                               | OpenAI GPT-4o                              | IrokoBench AfriMMLU: 61.0 in Lingala vs 87.4 in English (Llama 3.1 70B: 40.0)                                                                                  | Strongest Lingala results published; reliable function calling for Pipecat Flows                               |
| TTS                               | ElevenLabs Eleven v4 Turbo, over HTTP      | No published Lingala score                                                                                                                                     | Lists Lingala, low latency, streams word timings so interrupted turns keep only what the caller heard          |
| TTS fallback (planned, not built) | UBC-NLP Simba-TTS-lin                      | No published Lingala score                                                                                                                                     | CC-BY-4.0, runs offline; it would plug in as another TTS service without touching the flow or call record code |

**Design consequences**

- GPT-4o is at chance (32.7 vs 33.3) on Lingala inference (AfriXNLI), so instructions and
  extraction are in English, replies are in Lingala, and themes are tagged from the answers after
  the call.
- FLEURS is clean read speech; phone audio with code-switching will score worse.
  `harness/` is how I'd build a per-language eval set.
- No TTS benchmark exists for Lingala, so voice quality needs native-speaker ratings (1–5). That
  hasn't been done yet (see [Evaluation plan](#evaluation-plan)).

Not chosen: Deepgram (no Lingala), AssemblyAI (batch only), Meta mms-tts-lin (non-commercial
licence).

Sources: [ElevenLabs Lingala STT](https://elevenlabs.io/speech-to-text/lingala) ·
[IrokoBench](https://arxiv.org/abs/2406.03368) ·
[Simba-TTS-lin](https://huggingface.co/UBC-NLP/Simba-TTS-lin)

## Latency

Pipecat's `UserBotLatencyObserver` splits each turn, from the user going silent to the bot's first
audio, into named parts that sum to the total. [`metrics.py`](src/loba/metrics.py) groups them
into stages.

From the 9 user turns of [`samples/sample_call.json`](samples/sample_call.json), against the
Docker container on a laptop:

| Stage                                   | P50 (s) | P95 (s) |
| --------------------------------------- | ------- | ------- |
| Endpointing (VAD wait + turn detection) | 0.25    | 3.15    |
| STT                                     | 0.32    | 0.43    |
| LLM (to first speakable text)           | 2.12    | 2.37    |
| TTS (to first audio)                    | 0.68    | 1.29    |
| Other (pipeline, transport)             | 0.05    | 0.49    |
| **Total**                               | 3.65    | 6.34    |

- **The LLM is the biggest part.** After each answer GPT-4o makes two requests: one to call
  `record_answer`, then one to say the next scripted line. Speaking scripted lines from code
  would remove the second (see next steps).
- **Endpointing P95 is Smart Turn on Lingala.** On two turns it judged a finished Lingala answer
  incomplete, so the turn ended only at its ~3 s fallback.
- Nine turns is a small sample: these are indicative, not a benchmark.

## Limitations

- **Lingala quality is unmeasured here.** The STT figure is vendor-reported on clean read speech,
  and nobody has yet rated the v4 Turbo voice. Both are likely weaker than for French or English.
- **The Lingala wording needs native review.** A non-native speaker drafted the questions and
  lines in `lingala.yaml` (French glosses beside each).
- **Smart Turn v3 waits too long on some Lingala turns.** In the sample call it judged two finished
  answers incomplete and waited ~3 s. It has not been tuned or tested with native speakers.
- **STT labels every turn French.** The realtime STT tagged all 9 user turns `fr`, including
  Lingala ones, so the per-turn language in the record is not reliable yet.
- **Any provider error ends the call.** There is no failover yet.
- **Themes are LLM-generated** English labels from the answers, not coded by a researcher.
- **The gating evals use text turns**, so they don't cover STT or interruptions; the sample call
  covers speech once, with a synthetic voice. GPT-4o judges a GPT-4o bot, so the judge can share
  the bot's blind spots.
- **Single process, local only.** Records are JSON files; there is no storage or PII redaction.

## Evaluation plan

| What                | How                                                                                                                                                   | Metric                                                                       |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| STT                 | 100+ utterances from native speakers in Kinshasa (age, gender, noise, code-switched), transcribed by native annotators; repeated on 8 kHz phone audio | WER/CER for Lingala and French segments; language-ID accuracy per turn       |
| TTS voice           | At least 5 native listeners rate the interview lines                                                                                                  | Naturalness and intelligibility (1–5); listeners write down what they heard |
| Interview behaviour | Nightly run of the scripted and simulated evals, with more personas                                                                                   | Pass rate per scenario, judge reasons                                        |
| Latency             | Call records from every test call                                                                                                                     | P50/P95 per stage over time                                                  |

## Pipecat vs LiveKit

Both are open-source voice agent frameworks and either could run this interview. Pipecat fit this
brief because three things it needed ship in the library: Flows for a deterministic interview, a
latency observer that splits each turn by stage, and an eval tool for scripted and simulated
calls. LiveKit's strength is its own WebRTC media server and SIP stack for running at scale.

For production I'd decide on:

| Criterion     | Question                                                                                     |
| ------------- | -------------------------------------------------------------------------------------------- |
| Telephony     | Which South African carrier and SIP path, and which framework connects to it with less glue? |
| Hosting       | Self-hosted media and agents, or a managed service?                                          |
| Scale         | How many concurrent calls must one deploy hold, and how are calls drained on deploys?        |
| Observability | Can we keep per-stage latency and per-turn checkpoints?                                      |
| Evals         | Can we keep automated multi-turn simulations in CI?                                          |

## What I'd do next for production

- SIP through a South African carrier, with STT evaluated on 8 kHz phone audio.
- Graceful draining on deploys, and per-turn checkpoints so dropped calls can resume.
- Per-language provider routing with failover, instead of ending the call on an error (for
  Lingala TTS: Simba-TTS-lin, offline).
- Speak scripted lines from code (Flows `tts_say`) instead of through the LLM, saving one GPT-4o
  request per turn. Tried here with ElevenLabs Text-to-Dialogue, which dropped some lines; worth
  retrying now that TTS is on HTTP.
- PII redaction before transcripts are stored.
- A native-speaker evaluation set for each language (see [Evaluation plan](#evaluation-plan)).
- Settle Pipecat vs LiveKit on the criteria above, once the telephony path is fixed.

## Repository layout

| Path                                                  | What                                               |
| ----------------------------------------------------- | -------------------------------------------------- |
| `src/loba/bot.py`                                   | Pipeline, services, record capture, error handling |
| `src/loba/flow.py`                                  | Interview rules and Flows nodes                    |
| `src/loba/config.py`, `config/lingala.yaml`       | Language profile                                   |
| `src/loba/record.py`, `metrics.py`, `themes.py` | Call record, latency stages, themes                |
| `tests/`                                            | Unit tests (no keys)                               |
| `harness/`                                          | Eval scenarios, GPT-4o judge, ElevenLabs caller voice |
