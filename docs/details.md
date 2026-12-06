# loba-voice-agent: details

Reference material behind the [README](../README.md).

- [Requirements checklist](#requirements-checklist)
- [Tests and evals](#tests-and-evals)
- [Getting the keys](#getting-the-keys)
- [Evals](#evals)
- [The sample call](#the-sample-call)
- [Design choices](#design-choices)
- [Beyond the brief](#beyond-the-brief)
- [Limitations](#limitations)
- [Provider choice](#provider-choice)
- [Latency notes](#latency-notes)
- [Evaluation plan](#evaluation-plan)
- [Pipecat vs LiveKit](#pipecat-vs-livekit)
- [What I'd do next for production](#what-id-do-next-for-production)
- [Repository layout](#repository-layout)

## Requirements checklist

| #  | Requirement                    | Where                                                                  | How to check                                                                                     |
| -- | ------------------------------ | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| 1  | Dockerized Pipecat agent       | [`Dockerfile`](../Dockerfile), [`docker-compose.yml`](../docker-compose.yml) | `docker compose up --build`                                                                      |
| 2  | Local browser WebRTC           | SmallWebRTC and the runner's built-in client                           | http://localhost:7860/client                                                                     |
| 3  | Lingala interview on vaccines  | [`config/lingala.yaml`](../config/lingala.yaml)                           | [Sample calls](../README.md#sample-call-output)                                                                    |
| 4  | Greeting and verbal consent    | `consent` step in [`flow.py`](../src/loba/flow.py)                        | `test_no_consent_ends_politely`, [`decline.yaml`](../harness/scripts/decline.yaml)                  |
| 5  | 18+ check                      | `age` step, `after_age` rule                                           | `test_under_18_screened_out`, [`underage.yaml`](../harness/scripts/underage.yaml)                   |
| 6  | Open questions with follow-ups | Scripted follow-ups per kind of answer; the LLM picks one              | `test_follow_up_fits_the_answer`, [golden set](#tests-and-evals)                                 |
| 7  | Warm close                     | `end_completed` step                                                   | Sample transcript                                                                                |
| 8  | Lingala/French code-switching  | STT with Lingala primary, French secondary                             | [`code_switch.yaml`](../harness/scripts/code_switch.yaml)                                           |
| 9  | Interruptions                  | Pipecat interruptions, 3 words to interrupt                            | [`interruption.yaml`](../harness/audio/interruption.yaml), [sample](../samples/interruption_call.json) |
| 10 | Call record with transcript    | [`record.py`](../src/loba/record.py)                                      | [`samples/`](../samples/)                                                                           |
| 11 | Extracted answers and themes   | Answers in the flow state, [`themes.py`](../src/loba/themes.py)           | `answers` and `themes` in the samples                                                            |
| 12 | Latency measurements           | [`metrics.py`](../src/loba/metrics.py), per turn and per stage            | [Latency](../README.md#latency), `python -m harness.check_latency`                                           |
| 13 | Run instructions               | [README](../README.md)                                                 | [Quick start](../README.md#run-it)                                                                      |
| 14 | Design choices                 | [README](../README.md), full notes below                               | [Design choices](#design-choices)                                                                |
| 15 | Sample call output             | [`samples/`](../samples/)                                                 | [Sample calls](../README.md#sample-call-output)                                                                    |
| 16 | Tests or verification harness  | [`tests/`](../tests/), [`harness/`](../harness/)                             | [Tests and evals](#tests-and-evals)                                                              |
| 17 | 3–5 minute video               | [walkthrough video](https://drive.google.com/file/d/1Ezs81lvRPUA6w6V6TphnhNGyiEMMRF4E/view?usp=sharing)| Linked from the README                                                                                       |

Beyond the brief: [list](#beyond-the-brief).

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
- **Golden set** ([`harness/golden.yaml`](../harness/golden.yaml)): 77 caller replies in Lingala,
  French and both, each labelled with the function call the bot should make. Each is sent to
  GPT-4o exactly as the bot sends it, after the earlier turns of a call. It scores 75–76 of 77
  and has led to five fixes so far ([results](#golden-set)).
- **Evals** run Pipecat's eval tool against the live bot, with text callers (decline, underage,
  code-switch, a hesitant caller) and voice callers (interruptions, a full call)
  ([scenarios and results](#evals)).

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

The evals use Pipecat's eval tool against the running bot (keys needed). GPT-4o is the judge,
except for scripted Lingala lines, which are checked by their exact text: in testing GPT-4o
marked correct Lingala lines as wrong.

| Scenario            | Kind               | Checks                                                                                      |
| ------------------- | ------------------ | ------------------------------------------------------------------------------------------- |
| `decline`           | scripted, text     | Greeting text, `record_consent(answer="no")`, then the decline node; nothing more is asked |
| `underage`          | scripted, text     | Age question text, `record_age(16)`, then the ineligible node, before any question          |
| `code_switch`       | scripted, text     | French answers; every reply is a scripted Lingala line, no medical advice                   |
| `hesitant_caller`   | simulated, text    | An LLM plays a hesitant respondent who drifts into French; the whole call is judged        |
| `interruption`      | scripted, voice    | Talks over the greeting and the first question; `bot_interrupted` both times, then the re-ask by its exact text, `record_age(41)`, `record_answer` |
| `sample_call`       | simulated, voice   | Papa Mbuyi, a taxi driver mixing Lingala and French, does the whole interview; slowest reply under 2 s |

The voice scenarios speak the caller's lines with ElevenLabs' male "Adam" voice
([`user_audio.yaml`](../harness/user_audio.yaml)), so in a recording the caller is easy to tell
from Lola. The judge hears the bot through ElevenLabs STT
([`judge_audio.yaml`](../harness/judge_audio.yaml)). The eval tool caches each caller line, so a
rerun pays only for new lines.

**Results** (4 December 2026, before the per-answer follow-ups and the talked-over re-ask of
5 December; the rerun waits on ElevenLabs quota): the four text scenarios passed 4/4.
`interruption` passed: the bot stopped both times, re-asked, and the record logged both
interruptions ([`samples/interruption_call.json`](../samples/interruption_call.json), P95
1.88 s). `sample_call` reached the second question with P95 1.78 s before the ElevenLabs quota
ran out; two complete runs before the latency-measurement fix had P95 1.78 s and 1.41 s, but
dropped some turns from the count.

The evals caught real bugs on the way: the LLM once skipped a question after "thank them, then
ask", once asked a leading follow-up ("don't you think…"), and wrote follow-ups with French
words. All three are gone now that every line is scripted.

The text caller replies the moment the bot's text arrives, before its audio starts, so each
scripted turn waits for `bot_stopped_speaking`, as a caller who listens would; otherwise every
reply talks over the line it answers. Interruptions and speech are covered only by the voice
scenarios; the text scenarios test the
interview logic and the language rule.

### Golden set

[`harness/golden.py`](../harness/golden.py) sends each reply in
[`harness/golden.yaml`](../harness/golden.yaml) to GPT-4o as the bot would: the role, then the
turns a live call has had by then (consent given, age 30, each earlier question answered, each
as the task prompt, the scripted line, the reply and the function call with its result), then the
node's own task prompt, scripted line and one function, all built by `flow.Interview`. Besides
each first reply at consent, age and the four questions, it covers the turn after the consent
re-ask, the last try at the age, and the answer to a follow-up, where no further follow-up is
offered. The result is read the way `flow.py` reads it and compared with the label. It needs `OPENAI_API_KEY` only and
exits 1 on any miss. `tests/test_golden.py` checks every label against the profile without a key.

**Results** (5 December 2026, GPT-4o). The first three runs scored 50, 48 and 50 of 54, and the
set led to two profile fixes:

- At `influences`, a short reply naming a source ("Monganga.", "Libota na ngai, mingi mama na
  ngai.") never got a follow-up, so the interview never heard how that source helps. The `how`
  follow-up's `when` read "They name a person or a source", which a bare name already meets; it
  now reads "...but not how it helps them decide", like `first_thought`'s "but not why".
- "Pas maintenant, nazali na mosala" (not now, I'm at work) got the re-ask instead of a decline.
  `consent_hint` now says putting it off is a no, and that asking to wait ("zela moke") is
  unclear: without that clause, "Zela moke" was once taken as a decline, which ends the call.
  Both cases were added to the set.

Four runs after those two: 53, 53, 53 and 51 of 56. Consent and age were right every run;
the follow-up misses were mostly detailed answers getting a follow-up they didn't need
(measles, the resolved Covid worry, the French trust answer, the pastor).

The rule for `none` in the follow-up field then read "none if the answer already explains itself
in some detail". A first rewrite ("a sentence or more that gives a reason, an example or
something that happened") scored 54 of 56 four times, but by dropping follow-ups on short
answers: "Ee, nabangaka ba effets secondaires" (I fear side effects) and the child who got sick
lost theirs, the worse miss. The rule now reads "none only if the answer runs to more than one
sentence and already says why or how... A single short sentence, even one that names a worry or
something that happened, gets the follow-up that fits it". Four runs: 52, 54, 53 and 53 of 56.

In those runs "Bon, ok, tokoki kosala yango" (ok, we can do it) got the consent re-ask three
times out of four: after the "not now" hint, the LLM grew wary of anything short of a plain yes.
`consent_hint` now says "ok" or "d'accord" is a yes unless they also ask to wait, and
"Ok, zela moke" (ok, wait a bit) was added to check the second half. Four runs on the current
profile: 57, 56, 56 and 56 of 57.

| Step      | Cases | Right in all four runs | Misses                                                      |
| --------- | ----- | ---------------------- | ----------------------------------------------------------- |
| Consent   | 21    | 21                     | none                                                        |
| Age       | 17    | 17                     | none                                                        |
| Follow-up | 19    | 17                     | an extra follow-up on the pastor (3 runs) and measles (1 run) answers |

No short answer lost its follow-up. The pastor answer, labelled `none`, got `how` under every
wording, so it was relabelled `how`; four more runs then gave it `none` twice. Over those eight
runs it got `how` five times, and the measles answer an unneeded `reason` five times. Both
are detailed answers on the line between "explains itself" and "worth one more question",
where either choice is defensible. A case's `expect` can now list every label that is fine, and
both list two: `[how, none]` and `[none, reason]`.

Four runs with that: 57, 56, 57 and 56 of 57. The two misses were single runs: "Malamu." (good)
got the question repeated instead of a follow-up, and the resolved Covid worry got `worry`.

Those runs sent each reply with its node alone. With the earlier turns of the call in the
context and 17 new cases for the three later steps (74 in all), four runs scored 73, 71, 73 and
74 of 74. The new steps were right every run. The new miss: at `trust`, a plain "yes, I trust
them" or "no, I don't" was twice answered with text instead of a function call. Sampled ten more
times, one reply was GPT-4o's own follow-up, "Mpo na nini otyelaka bango motema te?" (why don't
you trust them?), which the bot would speak: an unscripted line. It never happened with the node
alone, so the earlier turns make the LLM likelier to write a follow-up itself.

So the LLM no longer speaks at all. The context's `tool_choice` is `"required"`, so every turn
must be a function call, and the lines the LLM used to say itself became calls whose line code
speaks: `record_answer(repeat=true)` repeats the question, `record_consent(answer="unclear")`
re-asks consent (once; a second unclear reply ends the call, outcome `no_consent`), and
`ask_again` on every step says "please say that again" when STT heard nothing. The golden set
sends `tool_choice` too, and scores an `ask_again` call on any of its (transcribed) replies as a
miss. Four runs: 73, 74, 73 and 74 of 74; the one miss, twice, was the resolved Covid worry
getting a `worry` follow-up.

A caller who asks about the interview instead of answering ("why are you asking this?", "who do
you work for?") is `record_answer(asks_why=true)`: code says a scripted line (I'm only collecting
opinions, for research; there's no right or wrong answer, and your answers stay confidential),
then the question again, and stores nothing. Three such replies joined the set. Three runs: 75,
76 and 76 of 77; the new cases were right every run, and the Covid worry missed every run.

The labels were written by a non-native speaker and need native review, and each run gives each
reply one sample, so a single miss can be noise. A live call's context also holds the earlier
turns, which this set leaves out.

## The sample call

This describes [`samples/sample_call.json`](../samples/sample_call.json), recorded before the
latency work, when the LLM still spoke the next line itself (two GPT-4o requests per turn). It
comes from a full voice call with a simulated caller, not a person: GPT-4o plays a Kinshasa trader who mixes Lingala and French, and
an ElevenLabs voice speaks her lines into the bot. The bot runs exactly as on a real call (STT,
LLM, TTS), so the record's transcript and latency are real. To make one:

```sh
uv run --group evals python -m pipecat.evals run harness/audio/sample_call.yaml --audio --record-dir eval_logs  # writes a WAV too
```

What it shows: consent, the age, all four questions, two follow-ups, the warm close, outcome
`completed`. One answer (`trust`) is fully in French and the bot's next line stays in Lingala.
The caller said her age in Lingala, *tuku mibale na mibale* (22, though her persona says 32), and
the bot recorded 22. The simulated caller never talks over the bot's audio, so `interruptions`
is empty; a scripted audio run did interrupt the greeting, and the bot stopped, re-asked and
logged it.

What it gets wrong, from comparing the record with what the caller sent
(`eval_logs/*.conversation.json`):

- **The per-turn language was wrong.** STT labelled every user turn `fr`, including the Lingala
  ones, so records no longer store it (it was removed from this sample too).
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

## Design choices

**Cascade, not speech-to-speech.** Speech-to-speech models are faster, but their Lingala support
is limited or undocumented, and they hide the stages. A cascade lets each stage use the provider
best at Lingala ([provider choice](#provider-choice)), lets code enforce the
interview rules between turns, and makes per-stage latency measurable.

**Pipecat Flows for the interview.** Each step (consent, age, each question, close) is a node with
its own prompt and functions. The LLM fills in function arguments; [`flow.py`](../src/loba/flow.py)
picks the next node with plain rules that are unit-tested. Consent, the 18+ screen, the age
retry and the follow-up cap are decided in code, not by the LLM.

**Every line is scripted, and the LLM can't speak.** The greeting, re-asks, questions,
follow-ups, closes and the "please say that again" line come word for word from the profile, so
a native speaker can review all of them. The LLM must answer every turn with a function call
(`tool_choice="required"`): with the call's earlier turns in its context, GPT-4o otherwise
sometimes wrote a follow-up of its own instead of picking one, which the bot would have spoken.
A caller asking to hear the question again is `record_answer(repeat=true)`, one asking why
is `record_answer(asks_why=true)` (a scripted explanation, then the question), an unclear consent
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

**Cached audio for scripted lines.** [`tts.py`](../src/loba/tts.py) saves each scripted sentence's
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
language codes, TTS model, limits) lives in [`config/lingala.yaml`](../config/lingala.yaml),
validated by a strict Pydantic model. Adding Zulu is a new profile file plus
`LOBA_PROFILE=config/zulu.yaml`; no code changes.

**Failures are spoken, not silent.** If any provider errors, the bot says a short apology in
Lingala, ends the call, and the record is marked `provider_error` with the error.

**Typed call record.** [`record.py`](../src/loba/record.py) is a Pydantic schema: outcome, consent,
age, transcript, answers per question, themes, interruptions, per-turn latency and P50/P95.

## Beyond the brief

Things the brief did not ask for, each added because a real interview needs it:

- **Voice-to-voice P95 under 2 s** (from 6.34 s): one LLM request per turn, cached audio for
  scripted lines, a shorter turn wait. Each turn is split by stage. A gate fails if a record's
  P95 is 2 s or more ([Latency](../README.md#latency)).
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
  Pipecat vs LiveKit, and production next steps (this page).

Kept out on purpose, as the brief allows: SIP, cloud deployment, a custom web UI.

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
audio, into named parts. [`metrics.py`](../src/loba/metrics.py) groups them into the stages of the
README's latency table and takes the total from the observer's own measurement, so a turn whose
breakdown was cut short still counts.

How P95 went from 6.34 s to under 2 s:

| Change                                                           | Saves per turn                    |
| ---------------------------------------------------------------- | --------------------------------- |
| Scripted lines spoken by code; one GPT-4o request per turn, not two | ~1.2 s (LLM 2.1 s → 0.8 s)     |
| Scripted sentences replayed from `tts_cache/`                    | ~0.7 s (TTS 0.7 s → 0.02 s)       |
| Smart Turn waits 0.8 s, not 3 s, on a turn it judges unfinished  | up to ~2.2 s on those turns       |

- **GPT-4o is now most of each turn** (~0.8–1.0 s for the function call). GPT-4.1-mini was no
  faster at P95 in the call and misread Lingala, so GPT-4o stays.
- **A turn opened by a late transcript used to be dropped.** The final Lingala transcript can
  arrive after the bot has started; its interruption reset Pipecat's breakdown, and those turns
  went missing. Totals now come from `on_latency_measured`.
- **The first call after a fresh deploy** synthesizes each scripted line once (~0.7 s TTS on
  those turns); the cache is a mounted volume, so rebuilds keep it.
- Nine turns is a small sample: these are indicative, not a benchmark.
  `uv run python -m harness.check_latency [record]` prints the stages for any record and fails
  if total P95 is 2 s or more.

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
- Cut the last big latency stage, the GPT-4o function call: a faster model that still reads
  Lingala correctly, or a small classifier for consent and age, tested on native speech.
- PII redaction before transcripts are stored.
- A native-speaker evaluation set for each language (see [Evaluation plan](#evaluation-plan)).
- Settle Pipecat vs LiveKit on the criteria above, once the telephony path is fixed.

## Repository layout

| Path                                            | What                                                         |
| ----------------------------------------------- | ------------------------------------------------------------ |
| `src/loba/bot.py`                               | Pipeline, services, record capture, error handling           |
| `src/loba/flow.py`                              | Interview rules and Flows nodes; speaks the scripted lines   |
| `src/loba/tts.py`                               | ElevenLabs HTTP TTS that replays cached scripted lines       |
| `src/loba/config.py`, `config/lingala.yaml`     | Language profile                                             |
| `src/loba/record.py`, `metrics.py`, `themes.py` | Call record, latency stages, themes                          |
| `tests/`                                        | Unit tests (no keys)                                         |
| `harness/scripts/`                              | Text eval scenarios                                          |
| `harness/audio/`                                | Voice eval scenarios: interruption, full simulated call      |
| `harness/golden.py`, `golden.yaml`              | Golden set: labelled replies scored against the bot's LLM call |
| `harness/check_latency.py`                      | P50/P95 per stage for a call record, 2 s P95 gate            |
| `harness/llm.py`, `voice.py`, `*.yaml`          | GPT-4o judge, ElevenLabs caller voice and transcriber        |
| `samples/`                                      | Real call records                                            |
