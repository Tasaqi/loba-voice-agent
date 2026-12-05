"""ElevenLabs over HTTP for audio-mode evals: the simulated caller's voice, and the judge's ears.

Scenario files point here with `factory: harness.voice.elevenlabs` (user.speech) and
`factory: harness.voice.transcriber` (judge.transcription). The eval harness caches each
synthesized caller line on disk, so a rerun costs nothing for lines it has already spoken.
"""

import os

import aiohttp
from pipecat.services.elevenlabs.stt import ElevenLabsSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService


class _ClosesSession:
    """Closes the HTTP session it was given when the service is cleaned up."""

    def __init__(self, *, aiohttp_session: aiohttp.ClientSession, **kwargs):
        """Initialize the service and keep its own handle on the session.

        Args:
            aiohttp_session: The session to pass on, and to close on cleanup.
            **kwargs: Arguments for the ElevenLabs service.
        """
        super().__init__(aiohttp_session=aiohttp_session, **kwargs)
        self._own_session = aiohttp_session

    async def cleanup(self):
        """Clean up the service, then close the session."""
        await super().cleanup()
        await self._own_session.close()


class _CallerVoice(_ClosesSession, ElevenLabsHttpTTSService):
    pass


class _Transcriber(_ClosesSession, ElevenLabsSTTService):
    pass


def elevenlabs(config: dict) -> ElevenLabsHttpTTSService:
    """Build the simulated caller's voice.

    Args:
        config: The scenario's ``user.speech`` config: ``voice``, and optionally ``model``.

    Returns:
        An ElevenLabs HTTP TTS that closes its session on cleanup.
    """
    return _CallerVoice(
        api_key=os.environ["ELEVENLABS_API_KEY"],
        aiohttp_session=aiohttp.ClientSession(),
        settings=ElevenLabsHttpTTSService.Settings(
            model=config.get("model", "eleven_v3"), voice=config["voice"]
        ),
    )


def transcriber(config: dict) -> ElevenLabsSTTService:
    """Build the judge's transcriber.

    Args:
        config: The scenario's ``judge.transcription`` config (unused).

    Returns:
        An ElevenLabs batch STT that closes its session on cleanup.
    """
    return _Transcriber(
        api_key=os.environ["ELEVENLABS_API_KEY"], aiohttp_session=aiohttp.ClientSession()
    )
