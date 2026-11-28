# Bhasha submission audit

## Prioritised findings

| Priority | Finding | Verification target |
|---|---|---|
| Critical | Compose publishes only to loopback. A remote evaluator may see no service even when the container is healthy. | Default port 3000 on all IPv4 interfaces, with an explicit loopback override. |
| High | Startup has one attempt and generic error text. Hugging Face cache lookups can still contact the network on warm runs. | Real progress stages, actionable errors, guarded retry and an isolated offline smoke test. |
| High | The dependency graph floats below direct pins. Existing verification used a warmed cache. | npm lockfile, Python constraints, uncached build and separate named volume. |
| High | One stalled socket can hold partial data. During audio interruptions the interface can continue to show Listening. | Bound WebSocket reads and inference queue waits, recover from audio interruption and release capture and playback resources. |
| High | The current smoke test verifies routing metadata and WAVs but does not measure signal isolation or test interrupted turns. | Browser stereo rendering and conversation lifecycle checks, plus real-model speech tests. |
| High | Numeric validation rejects some equivalent outputs and the Marathi length heuristic also rejects valid short translations. | Preserve written values and significant decimal, time and identifier punctuation while allowing equivalent digit scripts and grouping. |
| Medium | Optional LLM validates script and digits, but same-script code-switching is missed and invalid endpoint configuration can escape fallback. | Bounded, explicit opt-in evaluation, validation and reliable NLLB fallback. No default LLM dependency. |
| Medium | Automatic handoff is easily misread as speaker identification. Partial speech is discarded on a speaker switch without feedback. | Preserve manual selection and correction, clarify turn ownership and playback interruption behavior. |
| Medium | Model redistribution and voice/dataset license provenance are incomplete. | Document verified restrictions, unverified provenance and replacement options. |
| Low | Previous startup and hardware figures lack an accompanying measurement record. | Record actual Docker timings, disk, memory and inference results with test scope. |

## Execution order

1. Fix default deployment, lock dependencies and make startup recoverable.
2. Verify clean model downloads, then exercise the entire pipeline with networking disabled.
3. Harden conversation playback and translation safeguards, run regression and browser checks, and document the remaining limits.

## Changes completed

- **Deployment** — default `0.0.0.0:3000`, with a loopback override for private use. Docker runs the frontend tests, TypeScript checks and production build in the Node stage. The runtime contains no Node toolchain. npm uses `npm ci`; Python resolves the constrained graph from binary wheels and runs `pip check`. Debian and the base image tags can still receive upstream updates. Only Linux amd64 was exercised here.
- **HTTP dependencies** — upgraded FastAPI and Starlette from the previous Starlette 0.46.2, which was affected by [GHSA-7f5h-v6xp-fcq8](https://github.com/Kludex/starlette/security/advisories/GHSA-7f5h-v6xp-fcq8). Removed unused Uvicorn extras and retained the explicit WebSocket implementation. This was a targeted dependency review, not a complete binary or OS security scan.
- **Initialization** — kept HTTP health separate from inference readiness. Added actual model preparation steps, an actionable error and a single-flight retry. Model revisions are pinned, complete cached snapshots are checked before network requests, and the cache includes only the assets used by the default model stack. The default initialization still downloads roughly the same model weight bytes to preserve quality.
- **Conversation** — bounded WebSocket frame reads, buffering and time spent waiting for the shared inference lock. Explicitly selecting a participant can interrupt playback and set the next turn. Capture tracks mute during inference, playback and pause. Audio context loss pauses the session, and end closes the context and releases the capture track, nodes, timers, WebSocket and last-turn data.
- **Translation** — kept IndicConformer, Whisper, NLLB and neural synthesis. Numeric checks accept digit scripts and unambiguous group separators, keeping signs, decimals, times and leading zeroes significant. Removed the blanket Marathi short-answer rejection. A recognized transcript remains editable when translation is rejected. Names remain protected in supported contexts. Source recognition can still mishear them.
- **Optional LLM** — mixed-script detection remains a heuristic. `LLAMA_SCOPE=all` explicitly enables same-script trials. Requests are bounded, invalid endpoints and responses fall back to NLLB, and the default app makes no LLM calls. Qwen2.5 1.5B Q4 is a candidate, but no llama.cpp runtime was available and this Docker VM has limited memory headroom. Contextual accuracy, memory and latency were not validated with real Qwen inference.
- **Privacy** — no raw recording or transcript files are written by the default pipeline. Only current/last-turn data is held in memory. Access logs are disabled and processing errors omit utterance data. Requests already inside a CPU inference call may finish after a browser disconnect. The backend is a local server, not native smartphone inference.

## Measured results

Test machine used Docker Compose 5.7.1, Linux amd64 on Docker Desktop, 3.565 GiB Docker VM memory and four configured CPU threads. Figures are observations from this machine and its network.

| Measurement | Observed |
|---|---|
| Initial isolated `--no-cache --pull` application build | 108.94 s, before the subsequent HTTP dependency patch |
| Final dependency-pinned build | 79.13 s with base/frontend dependency layers cached and Python dependencies installed again |
| Cold model preparation from a newly created audit volume | 381.76 s. The HTTP service was accessible and Docker health was green during this interval |
| Model cache size | 1,774,583,967 bytes (1.77 GB) |
| Final runtime image | Approximately 918 MB as shown by Compose |
| Warm online model initialization | 7.75–8.06 s over two observed runs |
| Warm offline initialization with read-only cache and networking disabled | 9.04 s |
| Warm memory snapshot | 2.124 GiB |
| Offline run cgroup peak | 2,905,509,888 bytes (2.71 GiB), including startup and integration drivers |
| CPU used during the instrumented offline smoke interval | 45.29 aggregate CPU seconds, including the smoke driver and overlapping backend unit tests |
| Six offline speech turns, request to returned WAV | 0.64–3.72 s, median 1.35 s. Excludes browser capture, endpointing and playback |

## Accuracy probes

- **Six directed pairs** passed using reproducible neural speech. Each produced source text, translated text, a WAV and the correct listener channel.
- **Names, location and price** — Deepak was retained in the Marathi introduction. Pune was recognised as “Puna” by English ASR in a fare sample, and that spelling reached the translation. The 250-rupee fare was preserved.
- **Phone numbers, dates and time** — a ten-digit Marathi phone number survived as Hindi digit words in order. A spoken Hindi date required correction under the numeric safeguard. On the final build, the rejected turn retained the original transcript and entering the exact date produced “I will go to Mumbai on 28th November.” A time sample retained 8:30 as “8.30” in recognized speech, but the Marathi translation added “morning,” which the speaker had not specified. The numeric check cannot validate that kind of semantic change.
- **Hinglish** — an office-meeting sample with Latin words was recognized in Devanagari and translated accurately to English. A different Hindi-to-Marathi meeting sample dropped “today.” Script choice is insufficient to detect or validate code-switching.
- **Human speech** — streamed four short [Google FLEURS](https://huggingface.co/datasets/google/fleurs) Hindi/Marathi clips with no audio file retained. Two Marathi clips returned spoken English. One included a wording drift and the other preserved the crash and injury details. One Hindi clip was rejected for level or distortion and one for numeric fidelity. This is qualitative evidence and does not establish robust regional-accent coverage or a word error rate.

## Automated verification

- Compose config validation, uncached installation with no project `.env` or secrets, public port binding and warm cache reuse were exercised.
- Vite production build, TypeScript checks, 5 frontend unit tests, 27 final backend unit tests, `pip check` and the deployed smoke test all passed. The final online smoke run also passed all six routes alongside the browser verifier. `npm audit` reported zero advisories for the locked graph at the time of the audit.
- Offline smoke ran with `HF_HUB_OFFLINE=1`, Docker `network_mode: none`, a read-only model volume, and an external socket check returning `ENETUNREACH`. All six routes and correction cases passed. A separate empty offline cache returned an actionable error while HTTP health stayed green. Same-origin retry returned 202 and an unrelated origin received 403.
- The headless browser audit checked 320, 390 and 430 px widths, touch targets, both preview channels, captured speech, playback, caption edit, speaker correction, socket loss, permission denial, synthetic device removal, pause, resume, repeat, interruption and end. The digital probe saw nonzero signal only on the intended channel for both previews and both translation channels. Early runs exposed timing assumptions in the browser harness: asynchronous audio close and simulated device events must settle before checking. The rerun passed.
- Browser input came from a synthetic MediaStream. No physical microphone, earbud, iOS, Android or Bluetooth isolation result is claimed.

## Submission checklist

- [x] One-command Compose launch with port 3000, no secret keys and no required environment file.
- [x] First-run status and retry, distinct HTTP/model health, and offline voice pipeline verified.
- [x] Six translation directions, correction and digital stereo checked.
- [x] Exact model links, dependency pins, known limitations and non-commercial terms documented.
- [x] Source and configuration reviewed without model weights, secrets or recording artifacts.
- [ ] Run both earbud previews on the judging hardware. Remove each earbud in turn and confirm the opposite one stays silent. Repeat after a real translated turn.
- [ ] Test microphone denial, real unplug/reconnect, Bluetooth call-mode behaviour, and OS mono settings on the presenting browser. Use trusted HTTPS for a separate phone.
- [ ] Have two speakers run a short live exchange with a repeat turn, a name and a number. Verify browser captions before relying on sensitive translations.
- [ ] Authorize the GitHub push and complete the submission portal.

## Files changed

| Area | Files |
|---|---|
| Deployment | `Dockerfile`, `docker-compose.yml`, `.env.example`, `backend/requirements.txt`, `backend/constraints.txt`, `frontend/package-lock.json` |
| Models, API and safeguards | `backend/app.py`, `backend/assets.py`, `backend/models.py`, `backend/names.py`, `backend/voices.py` |
| Browser | `frontend/src/main.tsx`, `frontend/src/session.ts`, `frontend/src/audio.ts` |
| Tests | `backend/tests/test_assets.py`, `backend/tests/test_runtime.py`, `backend/tests/test_pipeline.py`, `backend/tests/smoke.py`, `frontend/tests/browser.mjs` |
| Documentation | `README.md`, `AUDIT.md`, `THIRD_PARTY.md` |
