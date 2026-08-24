# RAG Assistant — Codebase Audit

**Date:** 2026-08-23 · **Scope:** `backend/` (Django 5.2 + DRF + Celery + pgvector) and `frontend/` (Next.js 15 + React 19 + TanStack Query). Read-only investigation; no code was changed.

---

## 1. Architecture overview

**Query path:**
`ChatInput` (chat-input.tsx) → `useQueryStream` hook → `POST /api/conversations/:pk/query/` as an SSE stream (`QueryView`, rag/views.py:213–341) → `generate_answer(question, user_id)` (rag/services/generation.py:122) → `retrieve_relevant_chunks()` (rag/services/retrieval.py:302): hybrid retrieval = pgvector HNSW cosine search **∥** PostgreSQL `websearch_to_tsquery` BM25 run concurrently in a `ThreadPoolExecutor`, fused with Reciprocal Rank Fusion, then optional cross-encoder rerank, then a per-stage score threshold → prompt assembly (RAG prompt with `[Source N]` blocks, or general-knowledge fallback) → Groq streaming completion (`rag/services/llm.py`) → tokens relayed as `event: token` SSE frames → assistant `Message` row persisted **after** the stream ends, including a `sources` JSONField snapshot → `event: done` carries sources; a follow-up `event: title` triggers a second LLM call that auto-names the conversation on first exchange.

**Document path:**
Upload (multipart) → server-side extension/size validation (`DocumentListCreateView.perform_create`, rag/views.py:124–149) → `Document(status=pending)` + `ingest_document_task.delay()` → Celery (thread pool) sets `processing` → best-effort thumbnail/preview (`rag/services/thumbnails.py`) → text extraction (PyMuPDF for PDF, UTF-8 read for TXT/MD; `rag/services/ingestion.py:34`) → structure-aware recursive chunking (section headers → paragraphs → sentences → whitespace, merge to target, overlap tail; `rag/services/chunking.py:144`) → batched embeddings (`intfloat/multilingual-e5-large`) → `bulk_create` chunks with 1024-dim vectors → `ready`. Frontend polls `/documents/` every 3 s while any doc is pending/processing (use-documents.ts:17–25).

**Divergences from a standard RAG setup:**
- **No conversation history reaches the model at all.** Both retrieval and generation receive only the raw current question (views.py:277 → generation.py:130). There is no multi-turn context and no query reformulation; every question is treated as standalone.
- All prompts go in as a **single `user` message** — there is no `system` role (llm.py:41).
- The vector store *is* Postgres (pgvector HNSW) and the keyword index *is* Postgres tsvector — one store for everything. Standard and fine, but it means BM25 quality is tied to the `text_search` generated column's language config (hardcoded French, see §2).
- Generated answers are persisted only **after streaming completes**; a browser disconnect mid-stream is caught via `GeneratorExit` and saved as "[Query was interrupted]" (views.py:303–318) — good touch, unusual for demos.
- Media (uploads, thumbnails) are served by Django's static file serving, not behind authentication (see §5).

---

## 2. Retrieval quality

**Setup:** `intfloat/multilingual-e5-large` (1024-dim), chunk target 1200 chars / 200 overlap (actual `.env` values; the `CHUNK_SIZE=500/overlap=50` defaults in settings.py:137–138 are overridden by `.env`), hybrid mode, `RRF_THRESHOLD=0.013`, `ENABLE_RERANKING=True` with `cross-encoder/ms-marco-MiniLM-L-6-v2`, `RERANK_THRESHOLD=-2.0`, TOP_K=8. HNSW index on `embedding` (migration 0002) and GIN index on `text_search` (migration 0003/0004) both exist.

**Findings:**

1. **E5 input prefixes are missing (High, Medium).** `intfloat/multilingual-e5-large` requires `"query: "` prefixes for queries and `"passage: "` for documents per its model card. Neither is applied: queries are encoded raw (retrieval.py:333) and chunks raw (ingestion.py:83–85). This measurably degrades E5 retrieval quality across the board and also skews all calibrated thresholds below.

2. **The reranker is English-only against a mostly-French corpus (High, Medium).** `ms-marco-MiniLM-L-6-v2` (services/config.py:68) is monolingual English. It is being asked to score (French question, French chunk) pairs; its logits still separate somewhat, but the calibration numbers in services/config.py:44–59 were measured with this mismatch baked in. A multilingual reranker (e.g. `BAAI/bge-reranker-v2-m3`) is the expected choice here.

3. **The similarity-threshold fallback gate is effectively inert in the shipped configuration (High, Small).** `_has_relevant_context` (generation.py:14–37) applies `RAG_SIMILARITY_THRESHOLD=0.55` **only** in pure-vector mode with reranking off. With `RETRIEVAL_MODE=hybrid` + `ENABLE_RERANKING=True` (the actual `.env`), it returns `True` whenever any chunk survived retrieval — i.e., the RAG/fallback decision rests entirely on the retrieval-stage thresholds (RRF 0.013, rerank −2.0). Empirically, stored source scores in the live DB (10 entries, cross-encoder logits ranging −0.71…2.54, median 1.12) all clear −2.0 comfortably, so the fallback fires only when retrieval returns *zero* chunks. The calibration methodology documented in services/config.py:42–62 is genuinely good — but note it was calibrated **without** E5 prefixes (finding 1), so the thresholds are anchored to a degraded score distribution.

4. **Duplicate chunks pollute the index (Critical, Small).** Live data: document 14 has **302 Chunk rows but `chunk_count=151`** — every position exists twice (confirmed via `values('document_id','position').annotate(n=Count('id'))`). Root cause: `ingest_document()` (ingestion.py:133–145) inserts chunks without ever clearing pre-existing ones, while `ingest_document_task` auto-retries up to 5× on any exception (tasks.py:5–12). One failure after a partial insert (or a double dispatch) duplicates the whole document into the index. Duplicated candidates waste top-k slots, double-cite the same passage, and skew RRF. `reindex.py:43–44` does delete before inserting — the production path does not.

5. **Broad-query detection is naive substring matching (Low, Small).** `_is_broad_query` (retrieval.py:107–115) checks substrings like `"tout"` — matching "toutefois", "toute personne" — and `"key"`/`"points"` in French documents. Wrong classification flips top_k between 8 and 10 and toggles the (disabled) expansion path; low blast radius but noisy.

6. **No evaluation harness has ever been run (Medium, Medium).** `EVAL_RESULTS.md` contains placeholder zeroes; `evaluate_retrieval.py`'s `LABELED_QA` set has no labeled chunk IDs. Recall@k for hybrid vs vector vs bm25 is therefore unknown. The infrastructure exists; the labels don't.

7. Minor: BM25 language hardcoded to `"french"` (services/config.py:88) — an English PDF in the corpus gets French stemming; not exposed via settings/.env unlike its siblings.

---

## 3. Generation quality

**RAG prompt** (generation.py:51–83), quoted key parts:

> *"Answer using ONLY the information found in the context below. Do not use outside knowledge…"*
> *"If the provided context is not actually relevant to answering the question, ignore it and answer using your own knowledge instead. Never tell the user the context was irrelevant — just answer naturally."*
> *"Always cite your sources by referring to [Source N] immediately after the relevant statement…"*
> Plus anti-hallucination guardrails ("NEVER claim completeness", "reproduce the EXACT list"), Markdown formatting rules, and "Answer in the same language as the question."

**Fallback prompt** (generation.py:92–108): direct-answer instructions, honesty rule, same formatting/language rules, no mention of search. Clean.

**Flags:**

1. **Direct contradiction between rule 1 and rule 2 (High, Medium).** "ONLY the context" followed by "ignore it and answer from your own knowledge, and hide that you did so" gives the model license to answer ungrounded while the UI renders clickable `[Source N]` chips next to those sentences. Citation accuracy — the core promise of this app — is undermined whenever rule 2 wins. At minimum the model should be told *not to emit [Source N] markers* for claims derived from its own knowledge.

2. **Multi-turn memory absent (High, Medium — already roadmap item #3).** Nothing passes prior turns to retrieval or generation; `generate_answer(question, user_id)` (generation.py:122) and `QueryView` (views.py:277) see only the bare question. A realistic follow-up like *"Et quand est-il mort ?"* after a Darwin question embeds to garbage and either retrieves nothing (→ silent general-knowledge fallback about the wrong referent) or wrong passages. There is no reformulation step to test — it does not exist yet.

3. **Sampling params tuned for creativity, not factual QA (Medium, Small).** `temperature=1, top_p=1, reasoning_effort="medium"` (llm.py:42–45). For grounded citation-heavy answers, temperature ≈0.2–0.7 is the usual choice.

4. The anti-hallucination block mixes French examples ("tous les pays mentionnés") into an otherwise-English instruction set — harmless but inconsistent; the language-match rule covers output language, so this is cosmetic.

---

## 4. Data & document handling

| Type | Upload accepted | Extracted | Thumbnail | Verdict |
|---|---|---|---|---|
| pdf | ✅ (ext+size checked) | ✅ PyMuPDF plain-text | ✅ rasterized page 1 | End-to-end |
| txt | ✅ | ⚠️ strict `encoding="utf-8"` (ingestion.py:69) | preview text | Latin-1/Windows-1252 .txt **crashes ingestion** → ERROR |
| md | ✅ | ✅ (read as txt) | preview text | End-to-end |

Note thumbnails.py:46 opens with `errors="replace"` while ingestion.py:69 doesn't — the same file succeeds at preview time and fails at indexing time.

- **Scanned/image PDF:** `extract_text` returns `""` → clean `status=error` with "Document contains no extractable text" (ingestion.py:108–112). Good.
- **Corrupt PDF:** `fitz.open` raises → task catches, sets `error_message=str(e)`, retries ×5 first (each retry redoes thumbnail+extraction+chunking wastefully). Ends in ERROR with a raw Python exception string shown to the user.
- **Failed embedding call:** local model, so failures are OOM/runtime errors → same retry path; see finding 4 in §2 (duplicate-insert risk on retry).
- **Stuck states are possible (High, Medium).** If the worker process is killed mid-task or Redis loses the message before pickup, the document stays `processing`/`pending` forever, and `useDocuments` polls every 3 s indefinitely. There is no staleness watchdog or timeout reset.
- **Duplicate uploads:** no hash/dedup check — the same PDF uploaded twice creates two full indexes. Silent, by design.
- **Status accuracy otherwise good:** transitions pending→processing→ready/error are explicit; thumbnails are deliberately generated before heavy work so cards preview even on failure (thumbnails.py:50–89, tested).

---

## 5. Security & correctness

1. **Media files have zero access control (High, Small-to-Medium).** `static(settings.MEDIA_URL, ...)` serves uploads and thumbnails with no auth check (config/urls.py:33–34) — active because `DEBUG` defaults to `True` and docker-compose sets nothing else. Paths are guessable: thumbnails are literally `media/thumbnails/<Y>/<M>/doc<id>_thumb.png` (thumbnails.py:70) and originals `media/documents/%Y/%m/<filename>`. Any unauthenticated user who knows/guesses a URL downloads another user's raw documents. The `/documents/[id]` viewer even sends an `Authorization` header to this endpoint (documents/[id]/page.tsx:46–48) — the header is ignored; the auth is theater.

2. **Server-side upload validation exists and is correct (✅):** extension whitelist + size cap enforced in `perform_create` (views.py:128–142), not just the dropzone. Content sniffing isn't done (a renamed file passes), minor.

3. **Auth isolation is solid at the API layer (✅):** every view scopes `get_queryset` by `owner=request.user`; `IsOwner` guards objects; `QueryView` and `MessageListView` join through `conversation__owner`. I found no cross-user leak in API code. The media hole above is the exception.

4. **JWTs in localStorage (Medium, Small):** access+refresh tokens and a cached `user` blob in localStorage (auth.ts:24–27, auth-provider.tsx:37) — readable by any XSS. Standard demo tradeoff; flag if this deploys publicly.

5. **Secrets hygiene (Medium, Small):** `SECRET_KEY` falls back to a literal insecure default (settings.py:11); `DEBUG` defaults True (settings.py:13); DB credentials `rag_user/rag_password` are hardcoded defaults in settings.py:68–72, `.env.example`, *and* docker-compose.yml. Real secrets live in `.env`, which `.gitignore` covers — good — though the project isn't currently a git repo at all.

6. **No rate limiting anywhere (High, Small).** `REST_FRAMEWORK` defines no throttle classes; login (brute force), `/query/` (Groq cost abuse — each query burns two LLM calls plus a cross-encoder pass), and upload endpoints are unlimited.

7. **Prompt injection surface (Medium, Medium).** Retrieved chunk text is interpolated verbatim into the prompt with only `[Source N] (title, position):` framing (generation.py:40–49). A malicious document containing "Ignore previous instructions…" is delivered straight to the model. No delimiters, no escaping, no instruction-hierarchy defense. The user-question itself is length-capped at 2000 chars (serializers.py:89) but otherwise raw too (lower risk).

8. **Internal error strings leak to users (Low, Small):** `str(e)` is embedded in saved assistant messages (views.py:322) and `error_message` — can expose paths/hostnames.

9. **Dead auth middleware:** `frontend/src/middleware.ts` is a no-op — both branches `NextResponse.next()`. Route protection is purely client-side (`useRequireAuth`).

---

## 6. Performance

- **No query-path latency instrumentation exists (Medium, Small).** Ingestion logs rich timings ([EXTRACT]/[CHUNK]/[EMBED]/[INSERT], ingestion.py), but nothing times retrieval vs rerank vs LLM first-token vs total for queries. Worse, **settings.py contains no `LOGGING` config**, so Django's default shows WARNING+ only — all those `logger.info()` calls in retrieval.py/ingestion.py are invisible even where they exist.
- **N+1 queries (Small fixes):**
  - `ConversationSerializer.get_message_count` → one `COUNT(*)` per conversation row (serializers.py:75–76) on every sidebar render.
  - `_vector_search` fetches Chunks without `select_related("document")` (retrieval.py:172–178) but `get_formatted_sources` touches `chunk.document.title` per result (views.py:266) → up to 8 extra queries per question. The BM25 branch *does* `select_related` (retrieval.py:229) — inconsistent.
- **Frontend render behavior (Medium, Medium):**
  - Every streamed token triggers a `setStreaming` state update (use-query-stream.ts:46–50) that re-renders the entire message list — `MessageBubble`/`SourcesBlock` are not memoized (no `React.memo` anywhere in components/chat), and react-markdown re-parses every bubble each token.
  - `scrollIntoView({behavior:"smooth"})` fires on *every* token (chat-view.tsx:53–55) — competing smooth-scroll animations per frame.
  - History rendering is unbounded (no virtualization) — combined with the pagination bug below, long conversations get heavy fast.
  - Thumbnails: properly lazy via IntersectionObserver, one-shot, cached (document-thumb.tsx:15–43) ✅.
- **Blocking LLM calls inside request handlers:** each active query holds a threadpool slot for up to 300 s (llm.py:48, GROQ_GENERATION_TIMEOUT); fine at demo scale, a capacity ceiling at real scale.

---

## 7. Code quality & maintainability

- **Config duplication with drifting values (Medium, Small).** Every RAG constant is defined twice: `getattr(settings, …)` fallbacks in services/config.py vs `os.environ.get(…)` defaults in settings.py — and they disagree (`CHUNK_SIZE` 1200 vs 500, overlap 200 vs 50). Today `.env` wins; tomorrow someone edits the wrong one. Also `BM25_LANGUAGE`, `BROAD_QUERY_KEYWORDS`, `CHUNK_MIN/MAX_SIZE` exist only in services/config.py (not env-tunable), while `MAX_FILE_SIZE_MB`/`ALLOWED_FILE_TYPES` are duplicated a *third* time in the frontend (upload-dropzone.tsx:8–9) — necessary there, but a third copy of the type list lives at settings.py:153 as a literal ignoring the env var pattern used for everything else.
- **Dead code:** no-op middleware.ts; `ConversationDetailSerializer` imported, never used (views.py:14); `Conversation.is_archived` field + serializer exposure with zero UI; `debug_task` (celery.py); legacy `FAISS_INDEX_PATH` keys in `.env`/`.env.example` (FAISS is long gone from the stack); root-level scratch scripts (`rag_skeleton.py`, `test_pipeline.py`, `benchmark_ingestion.py`, `create_sample_pdf.py`, sample PDFs); `EVAL_RESULTS.md` placeholder content.
- **Inconsistent patterns:** `/documents/[id]` page hand-rolls fetching + auth-redirect logic (documents/[id]/page.tsx:36–99) instead of using `apiFetch`/`useRequireAuth` used everywhere else, sits outside AppShell, and has no token-refresh handling. The interrupted-message banner hardcodes Tailwind `amber-500/600/400` (message-bubble.tsx:124–133) while every other status color goes through tokens (`--status-processing` etc.). Vector vs BM25 search differ in `select_related` usage (see §6).
- **Test coverage (Medium, Medium):** 13 tests, all `SimpleTestCase`, covering fallback branching, threshold gating, prompt content, and thumbnails well. **Nothing** tests: the actual retrieval pipeline (vector/BM25/RRF/rerank/thresholds), citation correctness end-to-end, views/auth/permissions, SSE format, task idempotency (the bug that produced duplicate chunks), pagination interactions, or the frontend. The most fragile, highest-value logic (retrieval) has zero tests.
- **Positives worth keeping:** consistent owner-scoping discipline; per-stage threshold design with documented calibration; graceful SSE interrupt handling; lazy thumbnails; the dual-layer config intent (env → settings → service defaults) is right, just drifted.

---

## 8. UX / completeness gaps

1. **Silent 20-item caps (Medium, Small).** Global DRF pagination (PAGE_SIZE=20) + frontend reading only `.results`: conversations sidebar shows max 20 conversations, library grid max 20 documents, and — critically — **chat history loads only the first 20 messages of a conversation**, older turns vanish with no indicator (use-conversations.ts:39–50). See Critical item in §9.
2. **Invisible logout button (Small fix, Small).** In conversation-list.tsx the footer button uses `opacity-0 group-hover:opacity-100` but no ancestor carries the `group` class — Sign-out stays fully transparent (still clickable by keyboard/accident).
3. **Expired-session dead-end during chat (Medium, Small).** `apiStream` bypasses `doFetch`'s refresh-on-401 logic (api.ts:127–156 vs :64–74). After the 15-minute access-token TTL, sending a question yields `HTTP 401` → error handler clears the streaming bubble and refetches — no redirect, no toast, no retry. The user's question appears to vanish.
4. **Empty/loading states are good ✅** — chat empty state explains what to do, library/sidebar empty states exist, spinners on loading, upload toasts, polling badges for processing docs, interrupted-response banner with a recovery action (message-bubble.tsx:123–139).
5. **Theme consistency ✅** — no hardcoded hex/rgb colors in app components (grep-clean); all surfaces route through tokens defined for both modes in globals.css. Exceptions: the amber banner above, and syntax-highlight colors (intentional GitHub palette, dark variants provided).
6. **Accessibility (Medium, Medium):**
   - Icon-only buttons (copy, relaunch, theme toggle, new-chat) rely on `title=` attributes — no `aria-label`s.
   - Conversation rows are `<div onClick>` with no `role`/`tabIndex`/keyboard support (conversation-list.tsx:~107); keyboard users cannot switch conversations except through links elsewhere.
   - Thumbnails use `alt=""` (document-thumb.tsx:99) — acceptable as decorative, but card names aren't programmatically associated with images either.
   - Muted text tokens (`#6b6a64` on `#f5f4ee`, `#9c9a92` on `#1f1e1c`) clear AA for body sizes; the smallest text (`text-[10px]`/`[11px]` labels at `/50`-opacity muted variants) likely dips below AA.
   - `prefers-reduced-motion` honored for the theme cross-fade only; fade/slide/pulse animations run unconditionally.

---

## 9. Prioritized findings

Sorted by severity, then effort (lowest effort first within each severity).

| # | Severity | Effort | Finding | Where |
|---|----------|--------|---------|-------|
| 1 | **Critical** | Small | Chat history truncated to first 20 messages; conversations/docs lists capped at 20 with no load-more | use-conversations.ts:39–50; views.py MessageListView (global PAGE_SIZE=20) |
| 2 | **Critical** | Small | Non-idempotent ingestion duplicates entire documents into the index (doc 14: 302 rows / 151 positions); retries amplify it | ingestion.py:133–145; tasks.py:5–12 |
| 3 | **High** | Small | No rate limiting/throttling on any endpoint (login brute force, Groq cost abuse) | settings.py REST_FRAMEWORK |
| 4 | **High** | Small | Media served unauthenticated with guessable URLs (`doc{id}_thumb.png`) → cross-user document access | config/urls.py:33–34; thumbnails.py:70 |
| 5 | **High** | Small | E5 `query:`/`passage:` prefixes missing → degraded embeddings, miscalibrated thresholds | retrieval.py:333; ingestion.py:83 |
| 6 | **High** | Small | apiStream has no 401-refresh → silent dead-end after token expiry mid-chat | api.ts:127–156 |
| 7 | **High** | Small | DEBUG defaults True; insecure SECRET_KEY fallback; DB creds hardcoded in three places | settings.py:11,13,68–72; docker-compose.yml |
| 8 | **High** | Medium | Fallback gate inert in default hybrid+rerank mode; thresholds calibrated on prefix-less embeddings; eval harness never run | generation.py:35–37; services/config.py:44–64; EVAL_RESULTS.md |
| 9 | **High** | Medium | English-only cross-encoder reranking French corpus | services/config.py:68 |
| 10 | **High** | Medium | Stuck `pending`/`processing` states (worker kill/broker loss) with infinite 3 s polling; no watchdog | tasks.py; use-documents.ts:17–25 |
| 11 | **High** | Medium | Prompt self-contradiction permits ungrounded claims wearing [Source N] citations | generation.py:54–58 |
| 12 | **Medium** | Small | Invisible logout button (`group-hover` without `group`) | conversation-list.tsx footer |
| 13 | **Medium** | Small | Missing `select_related("document")` in vector search → N+1 per query; `get_message_count` N+1 on sidebar | retrieval.py:172; serializers.py:75 |
| 14 | **Medium** | Small | Strict UTF-8 read crashes Latin-1 TXT at ingest (preview path tolerates it) | ingestion.py:69 vs thumbnails.py:46 |
| 15 | **Medium** | Small | No LOGGING config → existing pipeline instrumentation invisible | settings.py |
| 16 | **Medium** | Small | Config drift: duplicated constants disagree between layers; several knobs not env-exposed | services/config.py vs settings.py:134–171 |
| 17 | **Medium** | Small | `str(e)` leaked into user-visible messages | views.py:322; tasks.py:27 |
| 18 | **Medium** | Small | JWTs + user blob in localStorage (XSS-readable) | auth.ts:24–27 |
| 19 | **Medium** | Medium | Streaming re-render storm: unmemoized bubbles re-parse markdown per token; smooth-scroll per token; no list virtualization | chat-view.tsx:53–55,131; use-query-stream.ts:46 |
| 20 | **Medium** | Medium | Prompt injection via retrieved chunk text (no delimiting/defense) | generation.py:40–49 |
| 21 | **Medium** | Medium | A11y: div-based conversation rows (no keyboard), icon buttons lack aria-labels, smallest text likely sub-AA | conversation-list.tsx; various |
| 22 | **Medium** | Medium | Zero test coverage on retrieval pipeline, views/auth, SSE, task idempotency | tests.py |
| 23 | **Low** | Small | temperature=1.0 for factual QA | llm.py:42 |
| 24 | **Low** | Small | Dead code: no-op middleware.ts, unused serializer import, `is_archived` feature-less field, FAISS env leftovers, root scratch scripts | listed §7 |
| 25 | **Low** | Small | `/documents/[id]` page outside AppShell, hand-rolled auth/fetch, inconsistent with rest of app | documents/[id]/page.tsx |
| 26 | **Low** | Small | Broad-query keyword substring false positives | services/config.py:78–85 |
| 27 | **Low** | Small | No duplicate-upload dedup; no user registration endpoint (users created via admin only) | views.py |

*(Not counted as issues but verified healthy: owner-scoped querysets everywhere, HNSW/GIN indexes present, server-side upload validation, lazy thumbnails, graceful SSE interruption with persisted partial answers, consistent theme tokens.)*

---

## 10. Summary

This is a well-architected demo-grade RAG system whose hybrid retrieval design (pgvector + Postgres BM25 + RRF + cross-encoder, per-stage calibrated thresholds) and thoughtful details (graceful stream interruption, lazy thumbnails, documented calibration methodology) are well above typical prototype quality. However, it currently ships with two critical defects: users silently lose access to their own chat history beyond 20 messages because nobody reconciled DRF's global pagination with the frontend, and a non-idempotent ingestion path has already duplicated an entire document's chunks in the live index, degrading every retrieval that touches it. The security posture is acceptable for localhost but not beyond it — unauthenticated media serving with guessable URLs, no rate limiting, and insecure-by-default secrets need addressing before any deployment. Retrieval quality has headroom that cheap fixes would unlock: adding the mandatory E5 query/passage prefixes and swapping in a multilingual reranker would improve grounding for the French corpus more than any prompt tuning. Generation quality is held back primarily by the absence of multi-turn memory (already planned as roadmap item #3) and a prompt that licenses ungrounded answers dressed in citations. The single most important thing to fix next is the pair of Critical items (#1 pagination, #2 idempotent ingestion) — both are small, verifiable changes that eliminate silent data loss and index corruption users are experiencing today.
