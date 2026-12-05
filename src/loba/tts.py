"""ElevenLabs HTTP TTS that replays scripted sentences from disk instead of synthesizing them.

Every scripted line (greeting, questions, follow-ups, closes) is fixed text, so after its first
call it plays with no TTS round trip. The audio is stored with its word timings, so an
interrupted line still keeps only the words the caller heard. LLM text is never cached.
"""

import base64
import hashlib
import json
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path

from pipecat.frames.frames import ErrorFrame, Frame, TTSAudioRawFrame
from pipecat.services.elevenlabs.tts import ElevenLabsHttpTTSService
from pipecat.utils.context.word_timestamp_tracker import WordTime


class CachedLinesTTS(ElevenLabsHttpTTSService):
    """ElevenLabs HTTP TTS that replays scripted sentences from a disk cache.

    Relies on two fields of ElevenLabsHttpTTSService in Pipecat 1.17, ``_cumulative_time`` and
    ``_previous_text``, which have no public API. tests/test_tts.py fails if they are renamed.
    """

    def __init__(self, *, scripted: list[str], cache_dir: str | Path, **kwargs):
        """Initialize the service.

        Args:
            scripted: The fixed lines whose sentences may be cached.
            cache_dir: Folder for the cached audio; created if missing.
            **kwargs: Arguments for ElevenLabsHttpTTSService.
        """
        super().__init__(**kwargs)
        self._scripted = scripted
        self._dir = Path(cache_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._recording: list | None = None

    def cacheable(self, text: str) -> bool:
        """A sentence of a scripted line: the TTS splits lines into sentences before it speaks."""
        text = text.strip()
        return bool(text) and any(text in line for line in self._scripted)

    def _path(self, text: str) -> Path:
        """Cache file for a sentence: keyed by voice, model, language and sample rate too."""
        s = self._settings
        key = f"{s.voice}|{s.model}|{s.language}|{self.sample_rate}|{text.strip()}"
        return self._dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    async def add_word_timestamps(
        self,
        word_times: Sequence[WordTime],
        context_id: str | None = None,
        includes_inter_frame_spaces: bool | None = None,
        pre_merge_tokens: bool = False,
    ):
        """Record word timings during a synthesis that will be cached, then pass them on."""
        if self._recording is not None:
            self._recording.append([list(word_times), includes_inter_frame_spaces])
        await super().add_word_timestamps(
            word_times, context_id, includes_inter_frame_spaces, pre_merge_tokens
        )

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        """Play a cached sentence, or synthesize it and cache it if it is scripted.

        Args:
            text: One sentence to speak.
            context_id: The audio context the sentence belongs to.

        Yields:
            Audio frames, and any error frame from the synthesis.
        """
        path = self._path(text) if self.cacheable(text) else None
        start = self._cumulative_time  # word times run on across a turn's sentences
        if path and path.exists():
            cached = json.loads(path.read_text())
            await self.stop_ttfb_metrics()
            audio = base64.b64decode(cached["audio"])
            yield TTSAudioRawFrame(audio, self.sample_rate, 1, context_id=context_id)
            for words, spaces in cached["words"]:
                shifted = [(w[0], start + w[1]) for w in words]
                await super().add_word_timestamps(shifted, context_id, spaces)
            self._cumulative_time += cached["duration"]
            self._previous_text = f"{self._previous_text} {text}".strip()
            return

        self._recording = [] if path else None
        audio, failed = bytearray(), False
        try:
            async for frame in super().run_tts(text, context_id):
                if isinstance(frame, TTSAudioRawFrame):
                    audio.extend(frame.audio)
                failed = failed or isinstance(frame, ErrorFrame)
                yield frame
        finally:
            recording, self._recording = self._recording, None
        # Only a complete, error-free synthesis is kept; an interrupted one never gets here.
        if path and audio and not failed:
            words = [[[(w[0], w[1] - start) for w in ws], sp] for ws, sp in recording]
            cached = {
                "audio": base64.b64encode(bytes(audio)).decode(),
                "words": words,
                "duration": self._cumulative_time - start,
            }
            # Written aside, then swapped in: a reader never sees half a file, and a crash
            # mid-write leaves no broken entry for later calls.
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(cached, ensure_ascii=False))
            tmp.replace(path)
