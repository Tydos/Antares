# Changelog

All notable changes made in agent sessions are recorded here. Newest entries first.

## 2026-12-13

### Added

- `src/evaluation/top_k_sweep.py` — `sweep_top_k` runs retrieval at several `top_k` values for each search variant (`hybrid`, `semantic`, `keyword`, optional `+rerank`) and scores each with the existing `score_retrieval` / `aggregate_scores`. It reuses `runner._retrieve_chunks` so the rerank pool rule (`top_k × multiplier`, capped) stays in one place. `suggest_top_k` picks the smallest k within a tolerance of the best recall. Questions are embedded once in a single batch and served to every run by `PrecomputedEmbedder`, instead of once per k per variant.
- `src/evaluation/top_k_chart.py` — renders the sweep as a self-contained HTML page with an SVG line chart (recall vs k, light and dark mode, hover tooltips, direct end labels, dashed line for rerank variants) and a full table. Built with the stdlib because the project has no plotting library and adding one needs approval. Only the first four variants are drawn; all are in the table.
- `tests/retriever-evaluation/sweep_top_k.py` — CLI that builds the DB, embedder and reranker directly (as `main.py` lifespan does) and writes `sweep-<time>.json` and `.html` into `eval_sweep_out_dir`. It does not call `/chat`, so no LLM answer is generated per question. Records the QA file hash so runs can be compared.
- `tests/test_top_k_sweep.py` — tests for variant parsing, k suggestion, single embedding call, recall rising with k, and HTML output.
- `src/config.py` — `eval_sweep_k_values`, `eval_sweep_variants`, `eval_sweep_knee_tolerance`, `eval_sweep_out_dir`.
- `.gitignore` — ignores the sweep output folder.

### Known limitations

- Hybrid and rerank results depend on k (fusion and rerank pools scale with k), so every k is searched separately; semantic and keyword could reuse one large search but do not, for simplicity. Rerank variants make one Hugging Face call per question per k.
- A failed search for a question counts as recall 0 (same as `run_retrieval_eval`); the `failed` column in the output shows how many.
- `HuggingFaceReranker` silently returns search order when it fails, so the sweep counts rerank fallbacks (chunks without `rerank_score`) per point and shows them in the table and CLI output; otherwise a failed reranker would plot as believable rerank numbers.
- Not yet run on real data: Hugging Face returned 402 Payment Required (inference credits used up), and there is no gold set file yet.
- The sweep is a local offline script with no auth; it is not exposed as an API route.
- The pre-existing `test_run_retrieval_eval_smoke` failure and the `F841` lint warning in `src/routes/chat.py` were not touched.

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
