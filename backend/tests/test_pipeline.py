import unittest
from unittest.mock import Mock

from backend.app import decode_audio, direction
from backend.models import ConversationRecognition, Pipeline, RepeatTurn, SignalCheck, numbers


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

    def test_marathi_introduction_preserves_name_in_text_and_voice(self):
        self.translation.translate.return_value = "My name is ZXQNAME."
        self.synthesis.speak.return_value = b"audio"
        result, _ = self.pipeline.render("माझं नाव दीपक आहे", "mr", "en")
        self.assertEqual(result, "My name is Deepak.")
        self.translation.translate.assert_called_once_with("माझं नाव ZXQNAME आहे", "mr", "en")
        self.synthesis.speak.assert_called_once_with(result, "en")

    def test_marathi_contact_keeps_name_suffix_for_translation(self):
        self.translation.translate.return_value = "I'm going to meet ZXQNAME."
        result, _ = self.pipeline.render("मी किरणला भेटायला जात आहे", "mr", "en")
        self.assertEqual(result, "I'm going to meet Kiran.")
        self.translation.translate.assert_called_once_with("मी ZXQNAMEला भेटायला जात आहे", "mr", "en")

    def test_marathi_dictionary_meaning_is_preserved_outside_person_context(self):
        self.translation.translate.return_value = "Light the lamp."
        result, _ = self.pipeline.render("दीपक लावा", "mr", "en")
        self.assertEqual(result, "Light the lamp.")
        self.translation.translate.assert_called_once_with("दीपक लावा", "mr", "en")

    def test_question_about_a_name_still_translates_normally(self):
        text = "तुमचं नाव काय आहे?"
        self.translation.translate.return_value = "What is your name?"
        self.pipeline.render(text, "mr", "en")
        self.translation.translate.assert_called_once_with(text, "mr", "en")

    def test_missing_protected_name_requests_repeat_without_audio(self):
        self.translation.translate.return_value = "My name is Lamp."
        with self.assertRaises(RepeatTurn):
            self.pipeline.render("माझं नाव दीपक आहे", "mr", "en")
        self.synthesis.speak.assert_not_called()

    def test_name_only_marathi_output_requests_repeat(self):
        self.translation.translate.return_value = "Deepak."
        with self.assertRaises(RepeatTurn):
            self.pipeline.render("उद्या मला बाजारात जायचे आहे", "mr", "en")
        self.synthesis.speak.assert_not_called()

    def test_protected_full_name_without_the_rest_of_the_sentence_requests_repeat(self):
        self.translation.translate.return_value = "ZXQNAME."
        with self.assertRaises(RepeatTurn):
            self.pipeline.render("माझं नाव दीपक Patil आहे", "mr", "en")
        self.synthesis.speak.assert_not_called()

    def test_numeric_formatting_and_significance(self):
        self.assertEqual(numbers("₹१,२५,०००.५०"), numbers("125000.50 rupees"))
        self.assertEqual(numbers("1 200"), numbers("1200"))
        self.assertNotEqual(numbers("३.५०"), numbers("३ ५०"))
        self.assertNotEqual(numbers("08:30"), numbers("08:03"))
        self.assertNotEqual(numbers("2026-11-28"), numbers("2026-12-28"))
        self.assertNotEqual(numbers("-5"), numbers("5"))
        self.assertNotEqual(numbers("0123456789"), numbers("123456789"))

    def test_short_marathi_translation_is_allowed(self):
        self.translation.translate.return_value = "Sorry."
        answer, _ = self.pipeline.render("कृपया मला माफ करा", "mr", "en")
        self.assertEqual(answer, "Sorry.")
