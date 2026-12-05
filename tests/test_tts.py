"""Scripted-line audio cache: scripted sentences replay from disk, LLM follow-ups never do."""

from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame
from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService

from loba.config import DEFAULT_PROFILE, load_profile
from loba.tts import CachedLinesTTS

PROFILE = load_profile(DEFAULT_PROFILE)


def test_only_scripted_sentences_are_cached(tmp_path):
    tts = CachedLinesTTS(
        scripted=[f"{PROFILE.text.thanks} {q.text}" for q in PROFILE.questions],
        cache_dir=tmp_path,
        api_key="x",
        aiohttp_session=None,
    )
    assert tts.cacheable(PROFILE.text.thanks)
    assert tts.cacheable(PROFILE.questions[1].text.split("?")[0] + "?")  # one sentence of it
    assert not tts.cacheable("Okoki kopesa ndakisa moko?")  # an LLM follow-up
    assert not tts.cacheable("  ")


def test_pipecat_fields_the_cache_relies_on_still_exist(tmp_path):
    """The cache reads two ElevenLabsHttpTTSService fields with no public API (Pipecat 1.17).
    A Pipecat upgrade that renames them must fail here, not silently mistime interruptions."""
    tts = CachedLinesTTS(scripted=[], cache_dir=tmp_path, api_key="x", aiohttp_session=None)
    assert tts._cumulative_time == 0
    assert tts._previous_text == ""


async def test_scripted_line_replays_from_disk_with_shifted_word_times(tmp_path, monkeypatch):
    """First call synthesizes and saves; a later call replays the same audio, no request,
    with word times moved to where the line falls in the turn (what interruptions rely on)."""
    synth_calls, heard = [], []

    async def fake_synth(self, text, context_id):
        synth_calls.append(text)
        start = self._cumulative_time
        await self.add_word_timestamps([("Matondi.", start + 0.1)], context_id)
        self._cumulative_time += 0.5
        yield TTSAudioRawFrame(b"\x01\x02", 16000, 1, context_id=context_id)

    async def fake_words(self, word_times, context_id=None, spaces=None, pre_merge=False):
        heard.append(list(word_times))

    monkeypatch.setattr(ElevenLabsHttpTTSService, "run_tts", fake_synth)
    monkeypatch.setattr(ElevenLabsHttpTTSService, "add_word_timestamps", fake_words)
    tts = CachedLinesTTS(
        scripted=["Matondi."], cache_dir=tmp_path, api_key="x", aiohttp_session=None
    )

    first = [f async for f in tts.run_tts("Matondi.", "c1")]
    assert synth_calls == ["Matondi."] and len(list(tmp_path.glob("*.json"))) == 1
    assert not list(tmp_path.glob("*.tmp"))

    tts._cumulative_time = 2.0  # the line now starts 2 s into the turn
    replay = [f async for f in tts.run_tts("Matondi.", "c2")]
    assert synth_calls == ["Matondi."]  # served from disk
    assert replay[0].audio == first[0].audio
    assert heard[-1] == [("Matondi.", 2.1)]
    assert tts._cumulative_time == 2.5


async def test_failed_synthesis_is_not_cached(tmp_path, monkeypatch):
    async def failing(self, text, context_id):
        yield TTSAudioRawFrame(b"\x01", 16000, 1, context_id=context_id)
        yield ErrorFrame(error="quota exceeded")

    monkeypatch.setattr(ElevenLabsHttpTTSService, "run_tts", failing)
    tts = CachedLinesTTS(
        scripted=["Matondi."], cache_dir=tmp_path, api_key="x", aiohttp_session=None
    )
    _ = [f async for f in tts.run_tts("Matondi.", "c1")]
    assert not list(tmp_path.iterdir())
