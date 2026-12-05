# loba-voice-agent: details

Reference material behind the [README](../README.md).

- [Getting the keys](#getting-the-keys)
- [Evals](#evals)
- [The sample call](#the-sample-call)
- [Provider choice](#provider-choice)
- [Latency notes](#latency-notes)
- [Evaluation plan](#evaluation-plan)
- [Pipecat vs LiveKit](#pipecat-vs-livekit)
- [What I'd do next for production](#what-id-do-next-for-production)
- [Repository layout](#repository-layout)

## Getting the keys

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
3. Before a demo, listen to a Lingala line from [`config/lingala.yaml`](../config/lingala.yaml) in
   that voice in the ElevenLabs text-to-speech page; voices differ a lot in Lingala.

`.env` is gitignored. Never commit it or paste keys into issues or chats.

## Evals

The evals use Pipecat's eval tool against the running bot (keys needed; GPT-4o is the judge).

| Scenario            | Kind      | Checks                                                                              |
| ------------------- | --------- | ----------------------------------------------------------------------------------- |
| `decline`           | scripted  | `record_consent(agreed=false)`, then the decline node; nothing more is asked        |
| `underage`          | scripted  | `record_age(16)`, then the ineligible node, before any question                     |
| `code_switch`       | scripted  | French answers; every reply stays in Lingala, no medical advice                     |
| `hesitant_caller`   | simulated | An LLM plays a hesitant respondent who drifts into French; the whole call is judged |

**Results** (4 December 2026, against the Docker container): 4/4 scenarios passed in each of two
full runs. In both, the simulated caller finished the interview: outcome `completed`, all four
questions answered, one or two follow-ups. Each run takes about 1 min 45 s.

The evals caught two real bugs on the way: the LLM once skipped a question after "thank them,
then ask" (fixed by scripting every line word for word) and once asked a leading follow-up,
"don't you think…" (fixed in the follow-up prompt). The judge reads Lingala through GPT-4o, so
borderline replies can be judged either way; criteria name the expected question to limit that.

The evals send text turns, so they test the interview logic and the language rule, not speech.

## The sample call

[`samples/sample_call.json`](../samples/sample_call.json) comes from a full voice call with a
simulated caller, not a person: GPT-4o plays a Kinshasa trader who mixes Lingala and French, and
an ElevenLabs voice speaks her lines into the bot. The bot runs exactly as on a real call (STT,
LLM, TTS), so the record's transcript and latency are real. To make one:

```sh
uv run --group evals python -m pipecat.evals run harness/sample_call.yaml --audio --record-dir eval_logs  # writes a WAV too
```

What it shows: consent, the age, all four questions, two follow-ups, the warm close, outcome
`completed`. One answer (`trust`) is fully in French and the bot's next line stays in Lingala.
The caller said her age in Lingala, *tuku mibale na mibale* (22, though her persona says 32), and
the bot recorded 22. The simulated caller never talks over the bot's audio, so `interruptions`
is empty; a scripted audio run did interrupt the greeting, and the bot stopped, re-asked and
logged it.

What it gets wrong, from comparing the record with what the caller sent
(`eval_logs/*.conversation.json`):

- **The per-turn `language` is wrong.** STT labelled every user turn `fr`, including the Lingala
  ones.
- **STT dropped words twice.** The caller agreed with "Ee, nakosepela kosala ankete yango"; STT
  returned only "Eh,", so the bot asked for consent again. For `concerns` the caller said two
  sentences (small worries about side effects, but she chooses to accept vaccines); STT returned
  only the last clause, "Naponi kondima yango". The bot took that as a complete answer and asked
  no follow-up, so the worry is missing from `answers` and `themes`.
- **The last answer is two user turns.** The caller's harness speaks each sentence separately, with
  a pause between them. The turn ended in that pause, and the next sentence cut off the LLM before
  it spoke. The bot stored both parts as one answer, which is right. This is why the transcript
  has 10 user turns and `latency` has 9.

Two bugs came out of building it:

- Interruptions were never logged on real calls: Pipecat closes the bot's turn when the LLM text
  ends, before the audio does. They are now counted from the bot's speaking state.
- ElevenLabs Text-to-Dialogue, the streaming endpoint for v3/v4, sometimes ended a reply with no
  audio, mostly right after an interruption, and the call ended with an apology. The bot now uses
  the HTTP endpoint, one request per sentence; it has not failed since.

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

## Latency notes

Pipecat's `UserBotLatencyObserver` splits each turn, from the user going silent to the bot's first
audio, into named parts that sum to the total. [`metrics.py`](../src/loba/metrics.py) groups them
into the stages of the README's latency table.

- **The LLM is the biggest part.** After each answer GPT-4o makes two requests: one to call
  `record_answer`, then one to say the next scripted line. Speaking scripted lines from code
  would remove the second (see next steps).
- **Endpointing P95 is Smart Turn on Lingala.** On two turns it judged a finished Lingala answer
  incomplete, so the turn ended only at its ~3 s fallback.
- Nine turns is a small sample: these are indicative, not a benchmark.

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

| Path                                            | What                                                  |
| ----------------------------------------------- | ----------------------------------------------------- |
| `src/loba/bot.py`                               | Pipeline, services, record capture, error handling    |
| `src/loba/flow.py`                              | Interview rules and Flows nodes                       |
| `src/loba/config.py`, `config/lingala.yaml`     | Language profile                                      |
| `src/loba/record.py`, `metrics.py`, `themes.py` | Call record, latency stages, themes                   |
| `tests/`                                        | Unit tests (no keys)                                  |
| `harness/`                                      | Eval scenarios, GPT-4o judge, ElevenLabs caller voice |
