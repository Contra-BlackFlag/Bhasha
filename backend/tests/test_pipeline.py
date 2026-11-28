import unittest
from unittest.mock import Mock

from backend.app import decode_audio, direction
from backend.models import ConversationRecognition, Pipeline, RepeatTurn, SignalCheck


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.recognition = Mock()
        self.translation = Mock()
        self.understanding = Mock()
        self.understanding.contextual_translation.return_value = None
        self.synthesis = Mock()
        self.pipeline = Pipeline(SignalCheck(), self.recognition, self.translation,
                                 self.understanding, self.synthesis)

    def test_all_translation_directions(self):
        for first in ("en", "hi", "mr"):
            for second in ("en", "hi", "mr"):
                self.assertEqual(direction([first, second], 0), (first, second, "right"))
                self.assertEqual(direction([first, second], 1), (second, first, "left"))

    def test_bad_metadata(self):
        for languages, speaker in ((["fr", "mr"], 0), (["en", []], 1), (["en"], 0),
                                   (["en", "mr"], True), (["en", "mr"], 2)):
            with self.assertRaises(ValueError):
                direction(languages, speaker)
        with self.assertRaises(ValueError):
            decode_audio(b"x", 16000)

    def test_translator_and_synthesizer_receive_correct_languages(self):
        self.translation.translate.return_value = "नमस्कार"
        self.synthesis.speak.return_value = b"audio"
        source, target, _ = direction(["mr", "en"], 1)
        self.assertEqual(self.pipeline.render("Hello", source, target), ("नमस्कार", b"audio"))
        self.translation.translate.assert_called_once_with("Hello", "en", "mr")
        self.synthesis.speak.assert_called_once_with("नमस्कार", "mr")

    def test_same_language_skips_translation(self):
        self.pipeline.render("Hello", "en", "en")
        self.translation.translate.assert_not_called()
        self.synthesis.speak.assert_called_once_with("Hello", "en")

    def test_quiet_audio_requests_repeat(self):
        with self.assertRaises(RepeatTurn):
            self.pipeline.recognise(decode_audio(bytes(16000), 16000), "mr")
        self.recognition.transcribe.assert_not_called()

    def test_changed_number_requests_repeat_without_playback(self):
        self.translation.translate.return_value = "Bus 8"
        with self.assertRaises(RepeatTurn):
            self.pipeline.render("बस ९", "hi", "en")
        self.synthesis.speak.assert_not_called()

    def test_untranslated_sentence_requests_repeat(self):
        self.translation.translate.return_value = "This is a phrase."
        with self.assertRaises(RepeatTurn):
            self.pipeline.render("This is a phrase.", "en", "mr")
        self.synthesis.speak.assert_not_called()

    def test_recognizer_uses_the_configured_speaker_language(self):
        english, indic = Mock(), Mock()
        recognizer = ConversationRecognition(english, indic)
        recognizer.transcribe(b"audio", "en")
        english.transcribe.assert_called_once_with(b"audio", "en")
        for language in ("hi", "mr"):
            recognizer.transcribe(b"audio", language)
            indic.transcribe.assert_called_with(b"audio", language)

    def test_microphone_resampling_filters_frequencies_above_the_speech_sample_rate(self):
        import numpy as np

        rate = 48000
        time = np.arange(rate) / rate
        tone = (np.sin(2 * np.pi * 12000 * time) * 15000).astype("<i2")
        resampled = decode_audio(tone.tobytes(), rate)
        self.assertEqual(len(resampled), 16000)
        self.assertLess(np.sqrt(np.mean(resampled[100:-100] ** 2)), 0.01)
