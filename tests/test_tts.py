"""Scripted-line audio cache: scripted sentences replay from disk, LLM follow-ups never do."""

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
