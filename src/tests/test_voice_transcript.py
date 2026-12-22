"""La voz se pasa a texto una sola vez por vídeo, también cuando no se dice nada."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from shorts import pipeline as pipeline_module
from shorts.analysis import VideoSignals
from shorts.config import Settings, SpeechSettings
from shorts.pipeline import ShortsPipeline
from shorts.speech import Word, stored_words


class _Transcriber:
    calls = 0

    def __init__(self, *_):
        pass

    def transcribe(self, _wav):
        _Transcriber.calls += 1
        return []          # pista de voz en silencio


class _FFmpeg:
    def extract_audio(self, video, track, wav):
        wav.write_bytes(b"")


class VoiceOnceTest(unittest.TestCase):
    def test_a_silent_voice_track_is_not_transcribed_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "partida.mkv"
            video.write_bytes(b"x" * 10)
            settings = replace(Settings(), output_dir=Path(tmp) / "salida",
                               speech=SpeechSettings(subtitles=True))
            signals = VideoSignals(duration=60, loudness_db=[-30.0] * 60, voice_track=1)
            log = []
            pipeline = ShortsPipeline(settings, ffmpeg=_FFmpeg(), log=log.append)
            _Transcriber.calls = 0
            with mock.patch.object(pipeline_module.transcriber, "available", return_value=True), \
                    mock.patch.object(pipeline_module.transcriber, "WhisperTranscriber", _Transcriber):
                self.assertEqual(pipeline._words_for(video, signals), [])
                self.assertEqual(pipeline._words_for(video, signals), [])
            self.assertEqual(_Transcriber.calls, 1)
            self.assertIn("transcripción guardada (0 palabras)", log[-1])


class StoredWordsTest(unittest.TestCase):
    def test_missing_broken_or_other_settings_mean_not_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.voz.json"
            self.assertIsNone(stored_words(path, {}))
            path.write_text("[1, 2]", encoding="utf-8")
            self.assertIsNone(stored_words(path, {}))
            path.write_text('{"model": "a", "words": [[1, 2, "hola"]]}', encoding="utf-8")
            self.assertIsNone(stored_words(path, {"model": "b"}))
            self.assertEqual(stored_words(path, {"model": "a"}), [Word(1.0, 2.0, "hola")])


if __name__ == "__main__":
    unittest.main()
