# loba-voice-agent

[![CI](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Tasaqi/loba-voice-agent/actions/workflows/ci.yml)

A Lingala voice agent, built with [Pipecat](https://github.com/pipecat-ai/pipecat), that runs a
five-minute interview about vaccines: consent, an 18+ check, four open questions with a
follow-up, and a warm close. It understands French, handles interruptions, and saves a record of
every call.

**Walkthrough video:** [watch on Google Drive](https://drive.google.com/file/d/1Ezs81lvRPUA6w6V6TphnhNGyiEMMRF4E/view?usp=sharing)

## Run it

You need Docker, an [ElevenLabs](https://elevenlabs.io) API key and voice ID, and an
[OpenAI](https://platform.openai.com/api-keys) API key ([how to get them](docs/details.md#getting-the-keys)).

```sh
cp .env.example .env        # fill in the three keys
docker compose up --build
```

Open http://localhost:7860/client, start the call and talk. The record is saved to
`call_records/<call_id>.json` when the call ends.

No audio? Add `PIPECAT_ICE_SERVERS=stun:stun.l.google.com:19302` to `.env` and restart.
Tests: `uv run pytest` (no keys needed); more in [tests and evals](docs/details.md#tests-and-evals).

## Design choices

- **STT → LLM → TTS, not speech-to-speech.** Speech-to-speech models have limited or
  undocumented Lingala support. A cascade picks the best Lingala provider for each stage and
  shows where the time goes.
- **The rules live in code, not the prompt.** The LLM only reads each reply through a function
  call: yes or no, the age, which follow-up fits. Python decides the next step, so consent and
  the 18+ check can't be skipped.
- **The LLM listens; code speaks.** The LLM understands what the caller meant, through STT
  misspellings, Lingala number words and French ("tuku misato na minei" is 34). Every line the
  bot says comes word for word from [`config/lingala.yaml`](config/lingala.yaml), so a native
  speaker can review it all, and its audio is cached, so replies start in under 2 s.
- **Follow-ups are picked, not written.** Each question has two scripted follow-ups and the LLM
  picks the one that fits the answer, or none. So a follow-up can't quote a detail the caller
  said; the trade is reviewable wording, cached audio and sub-2 s replies. LLM-written
  follow-ups were slower and sometimes wrong (French words, a leading "don't you think…").
- **French needs nothing extra.** STT accepts Lingala and French, and the bot always answers in
  Lingala.
- **A new language is a new YAML file**, with no code changes.

Full reasoning: [design choices](docs/details.md#design-choices).

## Sample call output

A full call by a simulated caller ([full record](samples/sample_call.json)), trimmed:

```json
{
  "outcome": "completed",
  "consent": true,
  "age": 22,
  "transcript": [
    { "role": "bot",  "text": "Mbote! Nkombo na ngai Lola. … Olingi kosala ankete oyo?" },
    { "role": "user", "text": "Eh. Nalengi Kosala Ankete." },
    { "role": "bot",  "text": "Matondi. Ozali na mibu boni?" },
    { "role": "user", "text": "Eh, nazalina mbula tuku mibale na mibale." },
    { "role": "bot",  "text": "Matondi. Ntango okanisi mangwele, likanisi nini eyaka liboso na motó na yo?" },
    "…"
  ],
  "answers": {
    "trust": ["Je fais confiance au vaccin à la clinique parce que les infirmières sont très professionnelles. …"]
  },
  "themes": ["family influence", "trust in health workers", "concerns about side effects",
             "positive health worker experience"],
  "latency_summary": { "total": { "p50": 3.645, "p95": 6.337 } }
}
```

This call was recorded before the latency work; see [Latency](#latency) for the current figures.

A second call, a caller mixing Lingala and French
([full record](samples/mixed_language_call.json)), trimmed:

```json
{
  "outcome": "completed",
  "consent": true,
  "age": 41,
  "transcript": [
    { "role": "user", "text": "J'ai 41 ans." },
    { "role": "bot",  "text": "Matondi. Ntango okanisi mangwele, likanisi nini eyaka liboso na motó na yo?" },
    { "role": "user", "text": "Mangwele. Na kanisi lolenge ekoki kosalisa na kokima maladi. C'est important pour la santé, mais toujours, il y a des soucis." },
    { "role": "bot",  "text": "Okoki koyebisa ngai mingi? Mpo na nini likanisi yango eyaka liboso?" },
    "…"
  ],
  "themes": ["importance of vaccines", "trust issues", "fear of side effects", "family influence"],
  "interruptions": [82.97],
  "latency_summary": { "total": { "p50": 1.406, "p95": 1.411 } }
}
```

The caller answers in French and the bot stays in Lingala. This call ran before the last fixes:
its build dropped the latency of turns opened by a late transcript, so only 4 of the bot's 8
replies are measured.

## Latency

Seconds from the caller going silent to the bot's first audio, measured on a laptop. "Before" is
the first sample call above; "now" is 9 turns from two calls on the current design.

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

More detail (requirements checklist, evals, golden set, limitations, provider research):
[docs/details.md](docs/details.md).
