# TRENDORA AI — AI, Media & Resource Performance Plan

**Status:** Static source audit completed; profiling and implementation pending.  
**Branch:** `perf/ai-media-resource-audit`  
**Architecture:** React/Vite frontend, FastAPI backend, SQLAlchemy database, optional local Ollama, FFmpeg rendering and external authorized publishing providers.

## Preserve the multi-service architecture

TRENDORA combines web UI, database/API, local or remote AI inference, media downloads, FFmpeg video rendering, speech synthesis, analytics and publishing. These workloads have very different CPU/RAM profiles. Keep expensive work in bounded background jobs and do not load AI models or media into the web process unnecessarily.

## Source-audit findings

- Frontend uses React 18 and Vite 6; production build includes TypeScript and Vite bundling.
- Backend imports many optional workflow integrations (AI, analytics, publishing, rendering, stock media, email) through a broad FastAPI application.
- Video rendering and speech synthesis can be substantially more resource-intensive than ordinary API requests.
- Ollama is an optional external local inference service; the API must not silently substitute fake generated content when it is unavailable.
- Media uploads have a configured maximum size; retain request limits and owner-scoped media access.
- Provider integrations require authorized Google/Meta applications and accounts; performance work must not bypass publishing policy, copyright checks or user authorization.

## Resource management rules

1. Keep model loading outside ordinary API workers; use Ollama or dedicated bounded worker processes for inference.
2. Limit concurrent render jobs and voice-generation jobs according to measured CPU, RAM and GPU capacity.
3. Stream or chunk large uploads/downloads and avoid duplicate full-size byte buffers.
4. Enforce FFmpeg duration, resolution, bitrate, frame-rate, output-size and temporary-disk limits.
5. Clean temporary files on success, failure, cancellation and worker restart; use bounded retention for generated media.
6. Keep job queues bounded, support cancellation/timeouts and expose progress without frequent high-volume polling.
7. Avoid loading full analytics history into memory; aggregate in SQL and paginate result sets.
8. Keep the frontend route-split/lazy-load heavy media/editor panels; avoid loading chart/editor libraries on the initial route.
9. Keep API workers responsive; move blocking provider SDK or CPU-bound work to bounded executors/workers.
10. Preserve fact/copyright quality gates, media rights confirmation, OAuth security, audit logs and policy-checked publishing.

## Measurement plan

Record separate baselines for:
- API idle and concurrent request memory/latency.
- Frontend initial JS bundle and route-level chunk sizes.
- Ollama model warm/cold load time and inference memory (per model/hardware).
- FFmpeg render peak RSS, CPU/GPU utilization, temporary disk and render duration for each supported profile.
- TTS engine warm/cold startup and peak memory.
- Concurrent worker count, queue wait time, failure/retry rates and cancellation cleanup.
- Analytics query time and result memory with representative synthetic data.

Record CPU/GPU, RAM, OS, model/engine versions, video duration/resolution/codec and concurrency. Never promise one RAM ceiling across all deployment hardware.

## Proposed acceptance gates

These are goals, not current measurements:
- API health/auth endpoints remain responsive while render jobs run.
- Worker concurrency and memory remain bounded under queue pressure.
- Upload and render limits are enforced before expensive work begins.
- Temporary media is cleaned after failed/cancelled jobs.
- No model is loaded into API memory unless explicitly required.
- No regression in rights, fact/copyright checks, authorization, audit or publishing idempotency.
- Frontend initial route does not load heavy workflow code unnecessarily.

## Safe implementation sequence

1. Capture baseline for API, frontend, model inference, TTS and FFmpeg independently.
2. Audit task queue and worker concurrency, upload streaming and temp-file cleanup.
3. Add/verify bounded worker resource policies and cancellation behavior.
4. Split/lazy-load frontend routes only where bundle analysis supports it.
5. Profile SQL analytics and paginate large result sets.
6. Run backend tests, frontend production build, integration tests and provider-mocked workflow tests.
7. Re-run authorization, copyright, media rights and publishing-policy tests before deployment.

## Non-goals

No automatic increase in concurrency, no unbounded model cache, no fake fallback content, no bypass of publishing policy, and no resource improvement claims without measured evidence.