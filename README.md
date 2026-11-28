# Bhasha

Bhasha is a voice-first interpreter for two people sharing a pair of stereo earphones. Each person chooses Hindi, Marathi, or English and wears the earbud shown on their side of the screen. One microphone captures both participants. The translation plays only in the listener's channel, then the app hands them the next turn.

## Run the prototype

```sh
docker compose up --build
```

Open [http://localhost:3000](http://localhost:3000). Compose publishes port **3000** on all IPv4 interfaces so evaluators can connect. No account, API keys or `.env` file are required. Use `BHASHA_BIND=127.0.0.1 docker compose up --build` for loopback-only use. The default port is reachable by other machines according to your firewall. Use a trusted demo network. The prototype has no authentication.

The first run downloads approximately **1.78 GB** of model data into the Compose volume. The UI is usable during download and shows the active preparation step. Start conversation becomes available when the full pipeline is ready. `/api/health` checks HTTP availability. `/api/models` reports `loading`, `ready`, or `error` for inference. A healthy container can still be downloading models.

A recent browser with AudioWorklet support, a microphone and stereo earbuds are needed for the demo. The audit used a Linux amd64 Docker VM with a **3.565 GiB** memory limit and CPU-only inference. Allow **about 4 GB for Docker** and **5 GB free disk** as planning estimates. These are estimates for this prototype, with measured results in [AUDIT.md](AUDIT.md). An NVIDIA GPU is unnecessary.

### Demo

1. Assign the left earbud to Participant 1 and the right earbud to Participant 2. Choose each person's language independently.
2. Play both earbud tests and confirm each sample comes from one side only. After models are ready, each test plays a neural voice in the selected language. During loading, a tone can be used to check the channel. If both sides play, inspect the system's mono or Bluetooth audio settings.
3. Choose **Start conversation** and grant microphone permission. Participant 1 starts. Try a short question such as “रेलवे स्टेशन कहाँ है?” when Participant 1 speaks Hindi and Participant 2 speaks English.
4. Wait for playback to finish, then have Participant 2 reply. Tap either participant to select the next speaker or interrupt playback. Speak one at a time. Use **Correct last speaker** if the last phrase was assigned to the wrong person. If a name was misheard, choose **Edit original** in the last turn’s captions, fix the spelling, then choose **Translate and play**.
5. Use **Pause**, **Resume**, **Repeat audio**, and **Captions** as needed. **End** returns to setup so you can change languages and clears the last turn.

### Run offline after the first download

The named Docker volume keeps model weights between restarts. Once ready, use `HF_HUB_OFFLINE=1 docker compose up -d --no-build` to run from cache. Keep the built image and named volume. `docker compose down` preserves the volume. `docker compose down -v` deletes the cache.

Inference runs in the **local FastAPI server**, typically on the same computer that runs the browser. This is a browser prototype of the proposed Android product. Android on-device inference would require a native runtime, device profiling, and an Android audio implementation. For a separate browser device, microphone access requires a trusted HTTPS origin and a deployment configured for that network. The browser sends each utterance to the configured Bhasha server. On a remote deployment that audio travels to the remote server.

## Architecture

```text
Mic → AudioWorklet (PCM16) → browser turn detector → WebSocket
  → FastAPI → resample to 16 kHz → signal check → Silero VAD → speech recognition
  → NLLB translation → neural speech synthesis → WAV
  → browser AudioBuffer → two-output ChannelMerger → listener's earbud
```

- React, TypeScript, Vite and Tailwind render setup and conversation. The browser groups short microphone frames into bounded turns using signal level, pre-roll, and about 680 ms of trailing silence. FastAPI receives one utterance over WebSocket, emits stage updates, and sends captions followed by WAV bytes.
- Speaker identity comes from explicit turn ownership. The selected participant's language guides recognition and translation. On completed playback, ownership moves to the listener. Manual correction re-runs the last audio under the other language and routes the result to the other listener.
- Capture tracks are disabled during processing, playback and pause. A short cooldown after playback also drops stale microphone frames. The selected route connects mono audio to exactly one input of a two-channel merger. Device-change notifications pause active sessions where the browser exposes them.
- The state machine covers Ready, Listening, Recognising, Translating, Playing Audio, Paused and Error. Quiet, distorted, or low-confidence turns prompt for a repeat. Microphone denial, device loss, connection failures and unavailable models each show recovery guidance.
- Only the current or last turn is kept in memory for captions, repeat and speaker correction. Ending or refreshing clears it. The Docker volume contains model weights. Server logs omit audio and transcripts.

## Models and design decisions

| Component | Selection and compatibility |
|---|---|
| Recognition | [AI4Bharat IndicConformer](https://models.ai4bharat.org/) INT8 for Hindi and Marathi via a [pinned Sherpa-ONNX export](https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/tree/9721eb71eea141fae0982cfcdb9dd2e3d4953c4a), about 380 MB total. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) Small (about 465 MB on disk) recognises English. Silero filters audio without clear speech. The app uses the selected speaker's language for recognition. |
| Translation | [Meta NLLB-200 Distilled 600M](https://huggingface.co/facebook/nllb-200-distilled-600M) covers all six directed pairs with a single checkpoint. The [INT8 CTranslate2 weights](https://huggingface.co/hong28297/nllb-200-distilled-600m-ct2-int8) use about 630 MB of disk space with the tokenizer. In a small conversational comparison, NLLB preserved details such as Pune station and a morning bus that the previous M2M100 model changed or dropped. Model weights are licensed CC BY-NC 4.0. |
| Speech synthesis | [Piper Pratham](https://huggingface.co/csukuangfj/vits-piper-hi_IN-pratham-medium) for Hindi, [Piper Cori](https://huggingface.co/csukuangfj/vits-piper-en_GB-cori-medium) for English, and [MMS VITS](https://huggingface.co/facebook/mms-tts-mar) for Marathi via a [CPU ONNX export](https://huggingface.co/sriram09764/itantra-tts-onnx). Startup generates a greeting for each language. The Marathi checkpoint is CC BY-NC 4.0. |
| Alternative translation | [AI4Bharat IndicTrans2](https://github.com/AI4Bharat/IndicTrans2) explicitly covers Marathi, Hindi and English. The distilled family uses separate 200M English→Indic, 200M Indic→English and 320M Indic→Indic checkpoints. It is a follow-up option for Indic quality evaluation. NLLB uses one CPU checkpoint for all directions. |
| Contextual translation | [Qwen2.5-1.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) has a CPU-friendly Q4_K_M variant of about 1 GB. Marathi and code-switching quality need pairwise evaluation. It is disabled by default. |

The backend defines separate contracts for recognition, voice activity, translation, contextual understanding and synthesis in `backend/models.py`.

### Optional local LLM evaluation

With llama.cpp installed, serve the Qwen Q4_K_M checkpoint with `llama-server -m /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf -c 2048 --port 8080`. Set `LLAMA_URL` to an OpenAI-compatible base URL reachable **from the app container**, such as `http://host.docker.internal:8080/v1` on Docker Desktop when the server listens on a Docker-reachable interface. On native Linux, use a local service on the Compose network or configure a host gateway and bind the server to an interface reachable from Docker.

The adapter tries contextual translation only for transcripts containing both Latin and Devanagari text. It sends the current utterance only and asks for a direct translation preserving names, locations, numbers, and meaning. Timeout, malformed output, unexpected script, long output or changed digits fall back to NLLB. Set `LLAMA_SCOPE=all` to explicitly try same-script and mixed-script turns. As this is a script heuristic, transliterated Hinglish can still evade automatic selection. The default pipeline checks written numbers across scripts and accepts unambiguous digit grouping. Qwen quality and resource use were not validated on this machine, so it remains opt-in with NLLB fallback. Script and digit checks are limited heuristics. Evaluate meaning and entity preservation with bilingual speakers before enabling this path for a demo.

## Verification

```sh
docker compose config --quiet
docker compose exec app python -m unittest discover -s backend/tests
docker compose exec app python -m backend.tests.smoke
cd frontend
npm ci
npm test
npm run build
```

The smoke test uses all three neural previews as reproducible speech and exercises all six directed pairs through the live WebSocket. It verifies stereo route metadata, playable WAVs, silence, malformed or interrupted turns, name preservation, transcript correction and recovery.

For a browser audit, launch a current WebDriver BiDi-capable Firefox browser with a fresh profile and a remote debugging port of 9226. Run `node frontend/tests/browser.mjs` from the repo root with a Node runtime that provides WebSocket, such as Node 22. `BIDI_URL` and `BHASHA_URL` override the default test endpoints. This runs setup and conversation at phone widths, measures digital stereo signal isolation, and uses a synthetic mic stream to test lifecycle and correction. Physical hardware still needs the demo checks.

Read [THIRD_PARTY.md](THIRD_PARTY.md) for licence and dependency risks and [AUDIT.md](AUDIT.md) for the submission evidence.

## Troubleshooting

| Symptom | Recovery |
|---|---|
| Page loads with models still preparing | Review the current step or run `docker compose logs -f app`. The first download can take several minutes. |
| Download or storage error | Check Docker DNS and HTTPS access to Hugging Face and available disk space. Free space without deleting the warmed model volume, then choose **Retry model setup**. |
| Offline cache incomplete | Start once with internet access and `HF_HUB_OFFLINE=0`. Wait for the Start button before going offline. |
| Microphone permission denied | Allow microphone access in the browser’s site settings, then start again. Use localhost or trusted HTTPS on another device. |
| Both earbuds play or stereo is unavailable | Turn off mono audio. For Bluetooth, use the computer's built-in microphone to avoid headset call mode or use wired earphones. Run both earbud tests again. |
| Wrong speaker or incorrect name | Tap the correct participant before speaking, use **Correct last speaker** for the last recording, or **Edit original** to replace a misheard word. |
| WebSocket disconnected | Check Docker and tap **Resume**. The next turn opens a new connection. |

## Limitations

- A shared mono mic cannot reliably separate overlapping voices or confirm who spoke. Speak one at a time, close to the mic. Sustained background speech can be mistaken for a participant. Short turns work best.
- Marathi introductions and clear personal-name cues protect names from literal translation. English captions use conventional spellings where available and approximate romanization elsewhere. Recognition can still miss accents, names, or words within mixed-language speech. Selecting the wrong speaker can produce a plausible-sounding transcript in the wrong language. Captions let listeners inspect the recognised and translated phrase.
- Translation may alter proper nouns or contextual meaning. Written numbers are checked conservatively, so spelled-out or reformatted numbers can prompt a repeat. Neural voices can still mispronounce uncommon names and mixed-language text. The Marathi voice reads written digits individually.
- Browser audio-device notifications and Bluetooth channel behaviour vary. Some OS routing and mono accessibility settings can mix stereo channels. The two earbud samples are the practical check.
- Inference is turn-based and CPU time varies by machine. Only one inference request runs at a time. Use short phrases and wait until **Listening** returns.
