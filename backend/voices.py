"""Local neural voices with the same mono WAV contract as other synthesizers."""

import io
import re
import unicodedata
import wave

VOICE_MODELS = {
    "hi": (
        "csukuangfj/vits-piper-hi_IN-pratham-medium",
        "94517289ea9291e9a76ace527d8c34d6b170aa97",
        "hi_IN-pratham-medium.onnx", "tokens.txt", "espeak-ng-data",
    ),
    "en": (
        "csukuangfj/vits-piper-en_GB-cori-medium",
        "e304c95c578725ba9cab0cff451c4e5d9aaf889e",
        "en_GB-cori-medium.onnx", "tokens.txt", "espeak-ng-data",
    ),
    "mr": (
        "sriram09764/itantra-tts-onnx",
        "d1ab0f5bbebd864ddc754e3f28e51cae1fc28c44",
        "mr/model.onnx", "mr/tokens.txt", "",
    ),
}

VOICE_SAMPLES = {
    "hi": "नमस्ते! क्या आपको मेरी आवाज़ सुनाई दे रही है?",
    "mr": "नमस्कार! तुम्हाला माझा आवाज ऐकू येतोय का?",
    "en": "Hello! Can you hear me clearly?",
}

MARATHI_DIGITS = ("शून्य", "एक", "दोन", "तीन", "चार", "पाच", "सहा", "सात", "आठ", "नऊ")


def speech_text(text, language):
    # Spell digits out to keep every digit audible in the Marathi voice.
    if language == "mr":
        text = re.sub(r"(?<=\d)\.(?=\d)", " पूर्णांक ", text)
        text = re.sub(r"\d+", lambda match: " " + " ".join(
            MARATHI_DIGITS[unicodedata.decimal(char)] for char in match.group()
        ) + " ", text)
    return " ".join(unicodedata.normalize("NFC", text).split())


class MarathiVits:
    """The Marathi export accepts pre-tokenized text as its single ONNX input."""

    def __init__(self, model, tokens, threads):
        import onnxruntime

        self.tokens = {}
        for line in tokens.read_text(encoding="utf-8").splitlines():
            token, token_id = line.rsplit(" ", 1)
            self.tokens[token] = int(token_id)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.model = onnxruntime.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"],
        )
        self.sample_rate = int(self.model.get_modelmeta().custom_metadata_map["sample_rate"])

    def generate(self, text):
        import numpy as np

        # This VITS model was trained with a blank (ID zero) between characters.
        audio = []
        for sentence in re.split(r"[.!?।॥]+", text.lower()):
            ids = [self.tokens[char] for char in sentence.strip() if char in self.tokens]
            if not ids or all(token == self.tokens[" "] for token in ids):
                continue
            encoded = np.zeros((1, len(ids) * 2 + 1), dtype=np.int64)
            encoded[0, 1::2] = ids
            waveform, = self.model.run(["audio"], {"x": encoded})
            if audio:
                audio.append(np.zeros(int(self.sample_rate * 0.12), dtype=np.float32))
            audio.append(waveform.flatten())
        if not audio:
            raise ValueError("The Marathi voice received no pronounceable text.")
        return np.concatenate(audio), self.sample_rate


class NeuralVoices:
    def __init__(self, threads):
        from pathlib import Path

        import sherpa_onnx
        from huggingface_hub import snapshot_download

        self.voices = {}
        self.samples = {}
        phonemizer_data = None
        for language, (repo, revision, model, tokens, data) in VOICE_MODELS.items():
            patterns = [model, tokens]
            if data and phonemizer_data is None:
                patterns.append(f"{data}/**")
            path = Path(snapshot_download(repo, revision=revision, allow_patterns=patterns))
            if data and phonemizer_data is None:
                phonemizer_data = path / data
            voice_threads = max(1, min(threads, 2))
            if data:
                config = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=str(path / model), tokens=str(path / tokens),
                            data_dir=str(phonemizer_data),
                        ),
                        num_threads=voice_threads,
                        provider="cpu",
                    ),
                    max_num_sentences=2,
                )
                if not config.validate():
                    raise RuntimeError(f"Neural voice configuration is invalid for {language}.")
                self.voices[language] = sherpa_onnx.OfflineTts(config)
            else:
                self.voices[language] = MarathiVits(path / model, path / tokens, voice_threads)
            self.samples[language] = self.speak(VOICE_SAMPLES[language], language)

    def speak(self, text, language):
        import numpy as np

        voice = self.voices[language]
        text = speech_text(text, language)
        if language == "mr":
            samples, sample_rate = voice.generate(text)
        else:
            generated = voice.generate(text, sid=0, speed=1.0)
            samples, sample_rate = generated.samples, generated.sample_rate
        samples = np.asarray(samples, dtype=np.float32)
        if samples.size == 0 or not np.isfinite(samples).all() or np.max(np.abs(samples)) < 0.001:
            raise RuntimeError("The neural voice did not generate audible speech.")
        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm.tobytes())
        return output.getvalue()
