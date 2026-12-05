"""ElevenLabs over HTTP for audio-mode evals: the simulated caller's voice, and the judge's ears.

Scenario files point here with `factory: harness.voice.elevenlabs` (user.speech) and
`factory: harness.voice.transcriber` (judge.transcription). The eval harness caches each
synthesized caller line on disk, so a rerun costs nothing for lines it has already spoken.
"""

import os

import aiohttp
from pipecat.services.elevenlabs.stt import ElevenLabsSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService


class _CallerVoice(ElevenLabsHttpTTSService):
    async def cleanup(self):
        await super().cleanup()
        await self._session.close()


class _Transcriber(ElevenLabsSTTService):
    async def cleanup(self):
        await super().cleanup()
        await self._session.close()


def elevenlabs(config: dict) -> ElevenLabsHttpTTSService:
    return _CallerVoice(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        aiohttp_session=aiohttp.ClientSession(),
        settings=ElevenLabsHttpTTSService.Settings(
            model=config.get("model", "eleven_v3"), voice=config["voice"]
        ),
    )


def transcriber(config: dict) -> ElevenLabsSTTService:
    return _Transcriber(
        api_key=os.environ["ELEVENLABS_API_KEY"], aiohttp_session=aiohttp.ClientSession()
    )
