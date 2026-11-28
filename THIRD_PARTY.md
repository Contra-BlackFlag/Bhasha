# Third-party models and runtime

This inventory describes the local non-commercial prototype. Model, training data, conversion and software terms can differ. Keep upstream notices and verify the exact distribution and permitted use before a commercial deployment or redistribution.

| Asset | Published terms and implications |
|---|---|
| [Whisper Small](https://github.com/openai/whisper#license) and [SYSTRAN conversion](https://huggingface.co/Systran/faster-whisper-small) | MIT upstream. The default conversion is pinned; verify the conversion's notices when redistributing it. |
| [AI4Bharat IndicConformer](https://github.com/AI4Bharat/IndicConformerASR) and [Hindi/Marathi INT8 export](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx) | MIT published upstream for the model. Use the pinned conversion with attribution and retain its provenance. |
| [Silero VAD](https://github.com/snakers4/silero-vad) | MIT upstream. The default VAD asset is supplied by faster-whisper, so there is no separate runtime retrieval. |
| [NLLB-200 Distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M) and [INT8 conversion](https://huggingface.co/hong28297/nllb-200-distilled-600m-ct2-int8) | CC BY-NC 4.0 upstream. Quantisation does not remove the non-commercial restriction. Replace it or obtain permission before commercial use. |
| [Marathi MMS-TTS](https://huggingface.co/facebook/mms-tts-mar) and [ONNX export](https://huggingface.co/sriram09764/itantra-tts-onnx) | CC BY-NC 4.0 upstream. Replace or obtain permission before commercial use. |
| [Piper Pratham](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/hi/hi_IN/pratham/medium/MODEL_CARD) | Piper's voice repository carries MIT metadata. The **Pratham dataset** is identified as CC BY-NC-SA 4.0. Treat the Hindi voice as evaluation-only until weight and training-data rights are confirmed. |
| [Piper Cori Medium](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_GB/cori/medium/MODEL_CARD) | Piper repository MIT metadata and LibriVox public-domain recordings listed by the voice card. Verify jurisdiction and exact packaged notices for distribution. |
| [Qwen2.5 1.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) | The exact optional 1.5B checkpoint is Apache-2.0. Default Bhasha neither downloads nor invokes it. |

[IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) publishes MIT checkpoints covering Hindi, Marathi and English. It is a commercial translation candidate. Compare its directed checkpoints against the same regional speech corpus and measure CPU cost before replacing NLLB. [IndicF5](https://huggingface.co/ai4bharat/IndicF5) and [Bol Marathi](https://huggingface.co/shreyask/bol-tts-marathi-onnx) are voice candidates. Verify the exact training data, voice permissions, conversion terms and CPU cost before adopting either. None of these candidates has passed Bhasha's comparative quality and resource checks.

## Software licence inventory

The Python constraints and npm lockfile enumerate the software versions. The inspected Python distribution metadata reported:

- MIT family — annotated-doc, annotated-types, anyio, charset-normalizer, CTranslate2, FastAPI, faster-whisper, filelock, h11, ONNX Runtime, Pydantic, pydantic-core, PyYAML, typing-inspection and urllib3.
- Apache family — flatbuffers, hf-xet, huggingface-hub, opentelemetry-api, sentencepiece, sherpa-onnx, sherpa-onnx-core, tokenizers and uroman. The regex package declares Apache-2.0 AND CNRI-Python. Requests also declares Apache.
- BSD family — PyAV, click, fsspec, idna, NumPy, protobuf, Starlette, Uvicorn and websockets. Packaging offers Apache-2.0 OR BSD-2-Clause.
- Other declared terms — certifi uses MPL-2.0, tqdm declares MPL-2.0 AND MIT, and typing-extensions uses PSF-2.0. The base image includes pip and wheel (MIT) and setuptools, whose installed metadata had no licence field. Consult their accompanying licence files.

The npm lockfile declares licenses for all 166 entries, including platform-specific build packages. It records MIT, Apache-2.0, ISC, 0BSD, BSD-3-Clause, BlueOak-1.0.0, CC BY 4.0 and MPL-2.0. The runtime UI includes React (MIT) and Lucide (ISC). Node, Vite, Tailwind and TypeScript run in the frontend build stage.

The Debian base and binary wheels include additional components. Preserve the image and wheel notices, review [FFmpeg](https://ffmpeg.org/legal.html) terms for the exact PyAV binaries, and review the [eSpeak NG](https://github.com/espeak-ng/espeak-ng/blob/master/COPYING) GPL terms for phonemizer redistribution. Debian's libgomp is a GCC runtime library. Package metadata is an inventory aid and does not replace reviewing bundled binary notices.

## Dependency and repository availability

Bhasha verifies complete pinned snapshots in the local volume first. A warmed cache can run if a model repository disappears. An empty cache requires the pinned weights to remain available. Recovery is to restore a permitted copy of the cache, or update to a reviewed compatible revision and rerun the tests. First-run downloads use Hugging Face; npm, PyPI, Debian repositories and the container registry are build-time dependencies. No paid inference service is needed in the default configuration. Optional LLM traffic goes only to the configured endpoint, which must be local for offline use.
