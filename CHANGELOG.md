# Changelog

All notable changes made in agent sessions are recorded here. Newest entries first.

## 2026-12-13

### Added

- `src/inference/openai_adapter.py` — `OpenAIAdapter` implements the existing `LLMAdapter` interface over the Chat Completions REST API with `httpx` (no new package). Sends `max_completion_tokens` and `reasoning_effort` (from `openai_reasoning_effort`); sends `temperature` only when the effort is `none`, because OpenAI rejects a custom temperature while a model is reasoning. Reuses `_check_response_auth`, so a bad key still surfaces as `LLMAuthError` (HTTP 401 from `/chat`).
- `src/inference/openai_embeddings.py` — `OpenAIEmbeddingService` implements `EmbedderProtocol`. It asks for `dimensions=embed_dim` (384), so the `chunks.embedding vector(384)` column and indexes stay unchanged. Batches requests, keeps input order by the response `index`, and retries 429/5xx and network errors with backoff.
- `src/inference/providers.py` — one place that picks the provider from config (`create_embedder`, `create_judge_adapter`, `judge_available`, `judge_model_name`, `embed_model_name`, `judge_max_tokens`), so routes and eval code no longer name a vendor.
- `src/config.py` — `llm_provider` and `embed_provider` (both `"openai"`), plus `openai_*` settings.
- `.env.example` — groups the AI keys by provider, adds `LLM_PROVIDER`, `EMBED_PROVIDER` and `OPENAI_API_KEY`, notes when `HF_TOKEN` and `CLAUDE_TOKEN` are still needed, and lists the optional OpenAI and rerank overrides, so a new setup knows which key the default config needs.

### Changed

- All LLM calls (chat answers, answer-quality judge, gold-set generation) and all embeddings now go through OpenAI. This is temporary, while the Hugging Face account returns 402 (out of credits). Setting `LLM_PROVIDER=hf` and `EMBED_PROVIDER=hf` restores the old behavior.
- While `llm_provider` is `openai`, the eval page's LLM choice (auto/claude/hf) is ignored and runs record `llm: openai`.
- The default chat and judge model is `gpt-6-luna` with `reasoning_effort` `none`: OpenAI's cheapest current model ($0.10 input / $0.50 output per 1M tokens) and its fastest setting, chosen over `gpt-5.4-nano` (twice the price) and `gpt-6.3-astra` (flagship, more than this app needs). With effort `none` the configured `llm_temperature` (0.2) is still sent, so judge scores stay as steady as before. Raising the effort turns temperature off and adds hidden reasoning tokens to cost and delay.
- `tests/retriever-evaluation/answer_quality.py` builds its judge with `create_judge_adapter`.
- `rerank_enabled` now defaults to false. OpenAI has no reranking API, and the Hugging Face reranker silently returns search order when it fails, so leaving it on would report fake rerank results.
- `HuggingFaceEmbeddingService._validate_embeddings` now calls a shared `validate_embedding_batch` function so both embedders check vectors the same way. The HF retry loop was not merged with the OpenAI one, to keep the HF code and its tests untouched; a shared retry helper is deferred.
- `main.py`, `answer_quality.py`, `gold_set.py` and the eval/context routes use `providers` instead of Hugging Face classes and settings.

### Known limitations

- Chunks already in the database were embedded with `all-MiniLM-L6-v2`. OpenAI query vectors are not comparable with them, so search over old chunks returns poor results without any error. Every document must be re-uploaded (deleted and uploaded again) after switching.
- A light model answers simple, grounded questions well but may be weaker on long multi-part answers and on judging; set `OPENAI_CHAT_MODEL` / `OPENAI_JUDGE_MODEL` (and `OPENAI_REASONING_EFFORT`) for a stronger setup. With effort above `none`, `max_completion_tokens` also covers hidden reasoning tokens, so a low limit can produce empty answers.
- Like the existing adapters, the judge and eval generator create a new HTTP client per call and do not close it.
- Still bypassing OpenAI: `tests/retriever-evaluation/generate_gold_set.py` (calls Claude directly), the reranker (Hugging Face, now off by default), and the top_k sweep script from the separate sweep PR (builds the HF embedder directly; to be switched to `create_embedder` once both PRs land).
- No auth yet: the OpenAI key is shared by every caller; per-user keys or quotas are not supported.

## 2026-09-26

### Changed

- `Dockerfile` — stopped installing from removed `requirements.txt`; now installs prod deps with `uv sync --frozen --no-dev --no-install-project` from `pyproject.toml` + `uv.lock` (same toolchain as local `uv sync` in README). Keeps `python:3.10-slim`, copies pinned `uv` `0.12.19` from the official image, puts `.venv/bin` on `PATH`, and only copies `src/` + `static/` into the image (no full-repo `COPY . .`). Healthcheck and `uvicorn src.main:app` entrypoint unchanged.

### Added

- `.dockerignore` — excludes git/IDE/venv/test/docs/env secrets and markdown so image builds stay small and do not bake in `.env` or local `venv/`.

### Known limitations

- Image still needs a populated `.env` (via `docker compose` `env_file`) for Supabase `DATABASE_URL` / `S3_*` / `HF_TOKEN`; no DB or object storage in the compose file.
- CI (`.github/workflows/test.yaml`) still references `requirements-dev.txt` and was not updated in this change.

## 2026-09-25

### Removed

- `docker-compose.yml` — dropped local `postgres`, `minio`, and `minio-init` services and their volumes. Local and containerized runs now expect `DATABASE_URL` and `S3_*` from Supabase (or any compatible Postgres/S3 backend) via `.env`; no in-repo Docker images for database or object storage.

### Changed

- `.env.example` — replaced MinIO/localhost Postgres defaults with Supabase-oriented placeholders while keeping the same variable names (`DATABASE_URL`, `S3_ENDPOINT`, `S3_PUBLIC_URL`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`, `S3_REGION`).
- `README.md` — setup docs now describe Supabase-backed dev; optional `docker compose up` runs only the app image. Application storage and DB code unchanged (`src/ingestion/storage.py`, `src/storage/database.py` still read the same settings).

### Known limitations

- GitHub Actions still uses a ephemeral `pgvector` service for DB integration tests (not bundled in `docker-compose.yml`). CI does not require Supabase secrets for those tests.
- Supabase bucket must exist and be configured for public read if you rely on `S3_PUBLIC_URL` URLs returned after upload.

## 2026-08-25

### Fixed

- `src/routes/chat.py` — removed the broad `except Exception` wrapper around `run_rag()` so `HTTPException`s raised by `src/services/rag.py` propagate to FastAPI unchanged. Previously, embedding failures (503) and LLM auth failures (401) were rewritten as 500; clients and tests now receive the status codes `run_rag` already defines. Reused existing error mapping in `run_rag` (no new exception types or route-level handlers).

### Changed

- `src/routes/chat.py` — dropped unused imports (`typing.Any`, `DBManager`); minor import reorder and whitespace cleanup.

## 2026-08-24

### Changed

- `src/inference/embeddings.py` — extended existing `HuggingFaceEmbeddingService` (no new module): added an `HFError` exception hierarchy (`MissingHFToken`, `HFAuthError`, `HFTimeoutError`, `InvalidEmbeddingDimensions`) so embedding failures can be caught under one base type, similar in spirit to `LLMAuthError` in `llm_adapters.py`.
- `src/inference/embeddings.py` — `_fetch_embeddings` now retries transient Hugging Face Inference API failures (HTTP 429, 502, 503, 504) up to three times with exponential backoff (`2**attempt` seconds); 401/403 fail immediately as `HFAuthError` without retry; timeouts and connection errors retry then raise `HFTimeoutError` or `HFError`.
- `src/inference/embeddings.py` — missing `HF_TOKEN` is checked in `__init__` and raises `MissingHFToken` at service construction time (app lifespan), replacing the previous per-call `RuntimeError` in `embed()`; callers that instantiate the service without a token will fail at startup rather than on first embed.
- `src/inference/embeddings.py` — `embed()` validates batch size (`size < 1` → `ValueError`) and adds Google-style docstrings on the module, exception classes, service, and methods; removed redundant `pass` and narrating comments; applied Ruff formatting (PEP 8 spacing, line wraps).

### Added

- `src/inference/embeddings.py` — `_validate_embeddings` checks API responses against input count and ``settings.embed_dim``; raises ``InvalidEmbeddingDimensions`` before vectors reach ingestion or search (reuses existing config and exception class).
- `tests/test_inference.py` — updated embedding tests for `MissingHFToken` at construction time; added coverage for `HFAuthError`, exhausted 429/timeout retries, 429-then-success, invalid batch size, non-retryable HTTP errors, and embedding dimension validation.

### Fixed

- `src/inference/embeddings.py` — success path returns inside the retry loop so a failed-then-success path no longer risks referencing an unassigned `data` variable after exhausted retries.

### Known limitations

- Retry attempt count and backoff remain hardcoded in `_fetch_embeddings` (not yet in `src/config.py`).
- Non-retryable HTTP errors (e.g. 400, 500) still propagate as `httpx.HTTPStatusError` from `raise_for_status()`, not wrapped in `HFError`.

## Prior history

1. Migrated from Minio to Vercel blob storage for deploying, added code for creating a secure upload token that the frontend can use for directly uploading to blob store.
2. ElasticSearch server coudn't be setup/run on a serverless setup and hence migrated to PostgreSQL ts-vector based searching (alternative for traditional keyword search - less accurate/fast compared to ES but deployment was a priority for me).
3. Generators experimented were Gemini, Claude and HuggingFace Llama3.2-7B. I decided to go with HF because Gemini Free tier is unreliable, Claude would rack up on costs long term.
4. Chat persistence was added using a new messages table for the LLM to have persistent context (last 6 messages).
5. Split up requirements into prod/dev requirements for a cleaner codebase. pyproject.toml was required for configuring test paths and build setups on vercel.
6. Added LLM assisted gold-generation set for evaluating the RAG system. I chose haiku over Llama for better gold generation. RAGAS addition would be the next steps.
7. PDF parser class was updated to only upload clean text chunks to DB for improving RAG system. Tiktoken offers better performance for splitting tokens.
8. Added LLM as a judge logic for evaluating whether am i getting the right answers, and checked metrics such as answer faithfulness.
9. Used Claude Impeccable skills to polish exisiting UI into more accessible and clean UI/UX. Added a evaluation page to reduce the clutter and made upload section drag-and-drop.
10. Read the documentation for Connection Pooling, it is not suited for a serverless instances which get turned off after use, hence removed psyopg connection pool setup.
11. Added cross-encoder reranking via HuggingFace Inference API (retrieve wider pool, rerank to top-k) and wired an in-app Evaluation dashboard with persisted eval runs, retrieval metrics, and optional Claude-as-judge answer quality scoring.

## 2026-08-22

### Changed

- Split monolithic `src/main.py` into domain routers (`src/routes/pages.py`, `chat.py`, `documents.py`, `eval.py`, `health.py`), shared deps (`src/deps.py`), template context helpers (`src/routes/context.py`), and RAG orchestration (`src/services/rag.py`); `main.py` now only wires app, lifespan, middleware, and `include_router`.
- `AGENT.md` — require all constants and config values in `src/config.py`; no `os.getenv()` outside config; import via `settings` (and shared path constants like `PROJECT_ROOT`).
- `src/config.py` — centralize upload limit, CORS origins, eval list limits, gold-set sample cap, and `PROJECT_ROOT`; add `cors_origin_list` property.
- `src/main.py` — remove local `BASE_DIR`, `MAX_UPLOAD_BYTES`, and `os.getenv("CORS_ORIGINS")`; use `settings` and `PROJECT_ROOT` instead.
- `AGENT.md` — code review requests must read `AGENT.md` and the target files first, then reply verbosely against the full checklist (no drive-by nits; no code edits unless asked).
- `AGENT.md` — require designing for concurrent requests and future authentication (shared state, races, fail-closed, scoped data, document auth gaps).
- `AGENT.md` — require verbose session replies explaining what changed, why, reuse, risks, deferrals, and verification.
- `AGENT.md` — require explicit user approval before adding any new Python dependency.
- `AGENT.md` — require searching existing code before new implementations; verbose edge-case/error/optimization notes in session replies; no monoliths; no patch/workaround comments in code; all rationale in `CHANGELOG.md`.
- `AGENT.md` — added design guidance to prioritize small files, KISS, and DRY when structuring `src/` code.

### Added

- `AGENT.md` — Python style guide for `src/` changes (Ruff, pytest, PEP 8, Google docstrings).
- `CHANGELOG.md` — agent-maintained log of session changes; prior history migrated from `docs/CHANGE.md`.

### Removed

- `docs/CHANGE.md` — content moved into `CHANGELOG.md` prior history section.
