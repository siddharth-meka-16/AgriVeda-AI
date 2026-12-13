# RAG_PIPELINE.md

## 1. Knowledge Ingestion Pipeline (`scripts/ingest_knowledge.py`)
1. **Approved Traceable Manifest (`knowledge/sources_manifest.json`):** Contains **15 verified official agricultural sources** across **PPQS** (`tomato.pdf`, `rice.pdf`, `cotton.pdf`, `maize.pdf`, `groundnut.pdf`) and **TNAU Agritech** (tomato irrigation/diseases, paddy cultivation/protection, chilli cultivation/diseases, cotton irrigation/protection, general irrigation critical stages, nutrient management). Checked 404/unavailable items (e.g., missing PPQS `chilli.pdf`, TNAU maize/groundnut season 404 HTML URLs, ANGRAU flipbook-only Panchangam, missing native Telugu/Hindi official PDFs) are explicitly documented in `missing_or_inaccessible`.
2. **Supported Formats:** Official `.pdf` (`pypdf` per page) and `.html` (stdlib HTML text extraction stripping nav/script/style chrome).
3. **Chunking & Deduplication:** Section-aware recursive chunking targeting **`400` tokens** with **`60`-token overlap**, `NFC` Unicode normalization, `SHA-256` content deduplication, and deterministic chunk IDs (`{source_id}_p{page}_c{idx}_{hash8}`). Produces **373 validated chunks** in `knowledge/processed/corpus_v1.json`.
4. **Metadata Validation:** Preserves `source_id`, `title`, `friendly_name`, `institution`, `crop`, `region`, `topic`, `language`, `url`, `page` (PDFs), explicit `publication_date` (never inferred if missing), `retrieval_date`, and `doc_checksum`.

## 2. Hybrid Retrieval Architecture (`BM25 + ChromaDB + RRF`)
Why hybrid retrieval is essential for Indian agriculture:
- Farmers ask in **Telugu**, **Hindi**, or **English**, or use exact crop/pest terms (`"early blight"`, `"bollworm"`, `"AWD"`).
- **Embeddings Model Policy:** Configured for **`gemini-embedding-2`** (`outputDimensionality=768`, no `taskType` parameter; separate model-bound collection `agriveda_knowledge_gemini_embedding_2_v1`, `embedding_function=None`). Refuses to mix embedding models inside an existing collection.
- **Dense Vector Path (`ChromaDB PersistentClient`):** Embeds the normalized query and retrieves top-`10` chunks (`>= 0.55` cosine similarity) filtered by crop/region. **Status:** Live Chroma collection currently contains **`0` dense vectors** pending `GEMINI_API_KEY` configuration.
- **Lexical Path (`Okapi BM25`):** Pure-Python Unicode tokenizer + English/Telugu/Hindi crop & topic aliases (`backend/services/rag_text.py`, `backend/services/bm25.py`) retrieves top-`10` over all **373** prepared chunks seamlessly whenever semantic search is unavailable or alongside it.
- **Reciprocal Rank Fusion (RRF):** Combines dense and BM25 rankings (`k = 60` configurable via `Settings.rag_rrf_k`), deduplicates passages, and returns top `4` (`3–5`) passages.
- **Optional FlashRank Reranker:** Controlled by `ENABLE_FLASHRANK=false` by default; remains disabled until benchmarked.

## 3. Grounding, Security & Safety Rules (`backend/services/grounding.py`)
1. **Prompt Injection Isolation:** Retrieved passages pass through `sanitize_untrusted_chunk()` and wrap in `<evidence_doc>` untrusted-data delimiters; instruction-like payloads are scrubbed before LLM context assembly.
2. **Unsupported Crop Gate:** Uncovered crop queries (e.g., `strawberry`, `saffron`) abstain (`grounded=False`) instead of matching irrelevant crop guides.
3. **Strict Citation & Conflict Checks:** `validate_citations()` rejects any citation not matching an actually retrieved chunk; `detect_source_conflicts()` prefers current official dated guidance cleanly.
4. **High-Risk Chemical Dosage Guard:** `strip_unverified_dosages()` prevents inventing pesticide/chemical quantities or spray rates.
