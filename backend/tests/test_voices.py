import unittest

from backend.voices import speech_text


class VoiceTextTests(unittest.TestCase):
    def test_marathi_voice_can_read_digits_in_both_scripts(self):
        self.assertEqual(speech_text("क्रमांक ९2", "mr"), "क्रमांक नऊ दोन")

    def test_marathi_voice_speaks_the_decimal_separator(self):
        self.assertEqual(speech_text("२.५", "mr"), "दोन पूर्णांक पाच")

    def test_piper_voices_keep_numbers_for_the_phonemizer(self):
        self.assertEqual(speech_text(" Meet   me at 5. ", "en"), "Meet me at 5.")
        self.assertEqual(speech_text("5 बजे मिलो।", "hi"), "5 बजे मिलो।")
