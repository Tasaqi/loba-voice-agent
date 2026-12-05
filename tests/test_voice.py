"""The eval harness services close the HTTP session they were given."""

from pipecat.services.elevenlabs.stt import ElevenLabsSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService

from harness import voice


async def test_harness_services_close_their_session(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "x")
    for factory, config, base in (
        (voice.elevenlabs, {"voice": "v"}, ElevenLabsHttpTTSService),
        (voice.transcriber, {}, ElevenLabsSTTService),
    ):
        service = factory(config)
        assert isinstance(service, base)
        await service.cleanup()
        assert service._own_session.closed
