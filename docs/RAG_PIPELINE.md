# RAG_PIPELINE.md

## 1. Knowledge Ingestion Pipeline
1. **Supported Formats:** `.md`, `.txt`, `.pdf` (extracted cleanly via `pypdf` without OCR bloat).
2. **Corpus Manifest & Incremental Rebuild:** Hash every file in `knowledge/` (`SHA-256`). Only re-chunk and re-embed when files are added, modified, or removed, or when the ChromaDB index is missing on startup.
3. **Chunking Strategy:** Recursive paragraph/sentence chunking targeting **450–500 tokens** with **80-token overlap** so diagnostic symptoms stay attached to safe management steps.
4. **Metadata Enrichment:** Derive `friendly_name` (`tomato_care_guide.md` -> `"Tomato care guide"`), `crop`, `topic`, and `page` per chunk.

## 2. Hybrid Retrieval Architecture (BM25 + ChromaDB + RRF)
Why hybrid retrieval is essential for Indian agriculture:
- Farmers ask in **Telugu**, **Hindi**, or **English**, or use exact crop/pest terms (`"early blight"`, `"bollworm"`, `"AWD"`).
- **Dense Vector Path (ChromaDB PersistentClient):** Embeds the query with **Gemini multilingual embeddings** (`gemini-embedding-001`) and retrieves top-`K_dense` chunks matching `cosine_similarity >= RAG_SIMILARITY_THRESHOLD` (`~0.62–0.64`).
- **Lexical Path (BM25):** Scores exact domain terms, crop names, and English/romanized tokens over the indexed chunk corpus (`top-K_bm25`).
- **Reciprocal Rank Fusion (RRF):** Combines dense and BM25 rankings using:
  $$\text{RRF}(d) = \sum_{r \in \{\text{dense}, \text{bm25}\}} \frac{1}{k + \text{rank}_r(d)} \quad (k = 60)$$
  Returns top-`4` fused candidate chunks.
- **Optional FlashRank Reranker (Disabled Initially):**
  - Controlled by `ENABLE_FLASHRANK=false` in config.
  - Keep disabled in production unless multilingual QA benchmarks show measurable precision gains outweighing CPU/RAM cost on Render.

## 3. Grounding, Citation & Fallback Rules
1. **Small Talk Bypass:** Greetings/thanks (`"hi"`, `"namaste"`, `"ధన్యవాదాలు"`, `"धन्यवाद"`) skip RAG retrieval and answer warmly in 1 short sentence with a 1–2 word greeting headline and zero source/warning.
2. **Strict Crop/Topic Relevance Check:** Retrieved chunks are passed to the LLM with structured JSON output (`used_guide: true|false`). If the chunk does **not** cover the asked crop or topic (e.g., asking about saffron/tea/strawberry when guides cover tomato/paddy/chilli/cotton/soil), `used_guide` MUST be `false`.
3. **Source Attribution:** Cite **only** when `used_guide == true` and validated against the retrieved `friendly_name` list (`Source: Paddy cultivation guide`). Strip any hallucinated or unretrieved filenames server-side.
4. **Ungrounded Escalation:** When `used_guide == false`:
   - Prefix with localized fallback disclaimer (no source, no dosages, no specific numbers):
     - `en`: *"This isn't in my guides, so check with a local agriculture officer."*
     - `te`: *"ఇది నా మార్గదర్శకాలలో లేదు, దయచేసి స్థానిక వ్యవసాయ అధికారిని అడగండి."*
     - `hi`: *"यह मेरी मार्गदर्शिका में नहीं है, कृपया स्थानीय कृषि अधिकारी से सलाह लें।"*
   - Cap final answer at **45 words** and headline at **4 words** in the selected language only.
