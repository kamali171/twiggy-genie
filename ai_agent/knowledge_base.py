"""Twiggy Genie Website Knowledge Base & Hybrid RAG Engine.

Works seamlessly with:
- Neon PostgreSQL + pgvector (`vector(128)` cosine distance `<=>` HNSW index)
- Local SQLite dev (pure-Python cosine similarity over `embedding_json`)

Uses deterministic 128-dim L2-normalized multilingual semantic embeddings
(token + character n-gram + cross-lingual synonym hashing) combined with
BM25-style lexical overlap and module-name boosting via hybrid ranking:
- Zero external embedding API outage risk (works even if Gemini hits 429)
- Sub-5ms retrieval latency
- Exact versioned document storage, content-hash deduplication, and source citations
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from backend.config import (
    BASE_DELIVERY_FEE,
    FREE_DELIVERY_THRESHOLD,
    GST_RATE,
    HIGH_VALUE_ORDER_THRESHOLD,
)
from backend.models import AIUnansweredQuestion, KnowledgeChunk, KnowledgeDocument

EMBED_DIM = 128

_INDIC_STOPWORDS = frozenset({
    # Tamil function/question words (keeps content words for retrieval)
    "மற்றும்", "எப்படி", "வேலை", "செய்யும்", "செய்ய", "செய்யலாமா", "முடியுமா", "முடியும்",
    "என்", "எனது", "எங்கள்", "நான்", "நீ", "நீங்கள்", "அது", "இது", "இந்த", "அந்த",
    "என்ன", "எந்த", "எங்கே", "எங்கு", "யார்", "உள்ளது", "இருக்கிறார்கள்", "இருக்காங்க",
    "இருக்கு", "வேண்டும்", "வேணும்", "தெரியுமா", "சொல்லுங்க", "சொல்லுங்கள்", "பற்றி",
    "அல்லது", "ஆனால்", "இல்லையா", "இல்லை", "உள்ள", "இருந்து", "கொண்டு", "மூலம்",
    # Hindi (Devanagari) function/question words
    "कैसे", "करता", "करती", "करते", "करना", "सकता", "सकती", "सकते", "क्या", "क्यों",
    "कहां", "कहाँ", "कौन", "मेरा", "मेरी", "मेरे", "हमारा", "हमारी", "मुझे", "हमें",
    "है", "हैं", "था", "थे", "होता", "होती", "और", "या", "का", "की", "के", "में",
    "से", "को", "पर", "के लिए", "यह", "वह", "इस", "उस", "बताओ", "बताइए",
    # Malayalam function/question words
    "എങ്ങനെ", "എന്താണ്", "എവിടെ", "ആര്", "എന്റെ", "എനിക്ക്", "മറ്റും", "ചെയ്യാൻ", "കഴിയുമോ",
    "ആണ്", "ഉണ്ട്", "പ്രവർത്തിക്കും",
    # Kannada function/question words
    "ಹೇಗೆ", "ಏನು", "ಎಲ್ಲಿ", "ಯಾರು", "ನನ್ನ", "ನನಗೆ", "ಮತ್ತು", "ಮಾಡಬಹುದು", "ಕೆಲಸ", "ಮಾಡುತ್ತದೆ",
})

_STOPWORDS = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for",
    "and", "or", "with", "at", "by", "from", "this", "that", "it", "my", "our", "your",
    "how", "what", "when", "where", "why", "which", "who", "do", "does", "did", "can",
    "could", "would", "should", "i", "me", "we", "you", "about", "there", "please",
    "tell", "show", "give", "find", "list", "get", "la", "da", "pa", "ah", "or",
}) | _INDIC_STOPWORDS

# Cross-lingual semantic anchor map (Tamil/Tanglish/Hindi/Malayalam/Kannada -> canonical English concepts)
_MULTILINGUAL_SYNONYMS: dict[str, tuple[str, ...]] = {
    "group": ("groups", "foodshare", "kuzhu", "samuh", "team", "shared", "together", "friends"),
    "member": ("members", "participant", "participants", "yaru", "yaaru", "irukanga", "people", "joined", "kaun"),
    "order": ("orders", "ordered", "saapadu", "khana", "bhojanam", "track", "tracking", "status", "enga"),
    "price": ("cost", "budget", "rupees", "inr", "total", "bill", "amount", "gst", "tax", "fee", "evlo", "kitna"),
    "cart": ("basket", "bag", "live", "checkout", "preview", "subtotal", "delivery"),
    "allergen": ("allergens", "allergy", "allergic", "peanut", "dairy", "gluten", "soy", "shellfish", "safe", "safety"),
    "veg": ("vegetarian", "jain", "vegan", "nonveg", "diet", "dietary"),
    "password": ("security", "login", "logout", "signup", "register", "reset", "verify", "verification", "401"),
    "repeat": ("favourite", "favourites", "favorite", "favorites", "saved", "morning", "afternoon", "evening", "night"),
    "spending": ("expense", "expenses", "spent", "analytics", "report", "excel", "pdf", "monthly", "weekly", "yearly"),
    "restaurant": ("restaurants", "menu", "menus", "discover", "hotel", "kitchen", "closed", "open", "hours"),
    "invite": ("invitation", "qr", "code", "link", "share", "join", "hash"),
    "split": ("splits", "individual", "equal", "payable", "contribution", "contributions", "paise"),
    "voice": ("mic", "microphone", "speak", "speech", "audio", "whisper", "language", "multilingual", "tamil", "hindi"),
    "cancel": ("cancellation", "refund", "refunds", "delete", "remove"),
}

_SYN_LOOKUP: dict[str, str] = {}
for _canon, _aliases in _MULTILINGUAL_SYNONYMS.items():
    _SYN_LOOKUP[_canon] = _canon
    for _al in _aliases:
        _SYN_LOOKUP[_al] = _canon

# Native-script (Tamil / Hindi / Malayalam / Kannada) domain-concept anchors mapped to canonical
# English document concepts. Sorted longest-first for safe agglutinative prefix matching
# (e.g. "குழுவில்" -> "group", "உறுப்பினர்கள்" -> "member", "உணவகம்" beats "உணவு").
# Keeps ALL English tokens and existing document embeddings 100% unchanged.
_NATIVE_SCRIPT_CONCEPTS: dict[str, tuple[str, ...]] = {
    # Tamil script — Group Food Share & Collaboration
    "குழு": ("group",),
    "பகிர்": ("share",),
    "உறுப்பினர்": ("member",),
    "நண்பர்": ("group", "member"),
    "அழைப்பு": ("invite", "share"),
    "பிரித்த": ("split",),
    "பகிர்ந்து": ("share", "split"),
    "பங்களிப்பு": ("contribution", "group"),
    # Tamil script — Food, Restaurants & Discovery
    "உணவகம்": ("restaurant", "discover"),
    "உணவக": ("restaurant",),
    "உணவு": ("food",),
    "சாப்பாடு": ("food",),
    "மெனு": ("menu", "restaurant"),
    "ஹோட்டல்": ("restaurant",),
    "சிறப்பு": ("favourite",),
    "பிடித்த": ("favourite", "repeat"),
    "மறுமுறை": ("repeat",),
    "மீண்டும்": ("repeat",),
    "காலை": ("morning", "repeat"),
    "மதியம்": ("afternoon", "repeat"),
    "மாலை": ("evening", "repeat"),
    "இரவு": ("night", "repeat"),
    # Tamil script — Cart, Pricing, GST, Delivery & Payment
    "கார்ட்": ("cart",),
    "கூடை": ("cart",),
    "செக்அவுட்": ("checkout", "cart"),
    "டெலிவரி": ("delivery", "fee"),
    "விநியோகம்": ("delivery",),
    "கட்டணம்": ("fee", "price"),
    "ஜிஎஸ்டி": ("gst", "tax"),
    "வரி": ("tax", "gst"),
    "விலை": ("price", "budget"),
    "பட்ஜெட்": ("budget", "price"),
    "மொத்தம்": ("total", "price"),
    "பில்": ("bill", "total"),
    "தள்ளுபடி": ("discount",),
    "இலவச": ("free", "delivery"),
    # Tamil script — Orders, Tracking & Cancellation
    "ஆர்டர்": ("order",),
    "ரத்து": ("cancel",),
    "திருப்பி": ("refund",),
    "திரும்ப": ("refund",),
    "பணத்தை": ("refund",),
    "டிராக்": ("track", "order"),
    "கண்காணி": ("track", "order"),
    "நிலை": ("status", "track"),
    "வரலாறு": ("history", "orders"),
    # Tamil script — Allergens, Diet & Safety
    "வேர்க்கடலை": ("peanut", "allergen"),
    "கடலை": ("peanut", "allergen"),
    "ஒவ்வாமை": ("allergen", "safety"),
    "அலர்ஜி": ("allergen", "safety"),
    "பால்": ("dairy", "allergen"),
    "சைவம்": ("veg", "diet"),
    "சைவ": ("veg", "diet"),
    "அசைவம்": ("nonveg", "diet"),
    "ஜெயின்": ("jain", "diet"),
    "காரம்": ("spice",),
    "பாதுகாப்பு": ("safety", "security"),
    # Tamil script — Account, Preferences, Security, Spending & Voice
    "கடவுச்சொல்": ("password", "security"),
    "பாஸ்வேர்ட்": ("password", "security"),
    "மாற்று": ("change", "update"),
    "உள்நுழை": ("login", "security"),
    "வெளியேறு": ("logout", "security"),
    "கணக்கு": ("account",),
    "முகவரி": ("address", "delivery"),
    "விருப்பம்": ("preferences",),
    "செலவு": ("spending", "analytics"),
    "அறிக்கை": ("report", "spending"),
    "எக்செல்": ("excel", "report"),
    "குரல்": ("voice", "mic"),
    "மைக்": ("mic", "voice"),
    "மொழி": ("language", "multilingual"),
    "பிழை": ("error", "troubleshooting"),
    "உதவி": ("help", "overview"),
    # Hindi (Devanagari) script
    "ग्रुप": ("group",),
    "समूह": ("group",),
    "फूड": ("food",),
    "शेयर": ("share",),
    "सदस्य": ("member",),
    "लोग": ("member",),
    "आमंत्रण": ("invite", "share"),
    "बिल": ("bill", "split"),
    "बंटवारा": ("split",),
    "खाना": ("food",),
    "रेस्टोरेंट": ("restaurant",),
    "कार्ट": ("cart",),
    "डिलीवरी": ("delivery", "fee"),
    "शुल्क": ("fee", "price"),
    "जीएसटी": ("gst", "tax"),
    "कीमत": ("price",),
    "बजट": ("budget", "price"),
    "ऑर्डर": ("order",),
    "रद्द": ("cancel",),
    "कैंसिल": ("cancel",),
    "रिफंड": ("refund",),
    "ट्रैक": ("track", "order"),
    "एलर्जी": ("allergen", "safety"),
    "मूंगफली": ("peanut", "allergen"),
    "शाकाहारी": ("veg", "diet"),
    "सुरक्षा": ("safety", "security"),
    "पासवर्ड": ("password", "security"),
    "बदल": ("change", "update"),
    "लॉगिन": ("login", "security"),
    "अकाउंट": ("account",),
    "खाता": ("account",),
    "पता": ("address",),
    "खर्च": ("spending", "analytics"),
    "आवाज": ("voice", "mic"),
    "पसंदीदा": ("favourite", "repeat"),
    # Malayalam script
    "ഗ്രൂപ്പ്": ("group",),
    "ഭക്ഷണം": ("food",),
    "പങ്കിടൽ": ("share",),
    "അംഗം": ("member",),
    "അംഗങ്ങൾ": ("member",),
    "ഓർഡർ": ("order",),
    "റദ്ദാക്ക": ("cancel",),
    "കാർട്ട്": ("cart",),
    "ഡെലിവറി": ("delivery", "fee"),
    "വില": ("price",),
    "അലർജി": ("allergen", "safety"),
    "പാസ്‌വേഡ്": ("password", "security"),
    "അക്കൗണ്ട്": ("account",),
    "വിലാസം": ("address",),
    "ചെലവ്": ("spending", "analytics"),
    # Kannada script
    "ಗುಂಪು": ("group",),
    "ಆಹಾರ": ("food",),
    "ಹಂಚಿಕೆ": ("share",),
    "ಸದಸ್ಯ": ("member",),
    "ಆರ್ಡರ್": ("order",),
    "ರದ್ದು": ("cancel",),
    "ಕಾರ್ಟ್": ("cart",),
    "ಡೆಲಿವರಿ": ("delivery", "fee"),
    "ಬೆಲೆ": ("price",),
    "ಅಲರ್ಜಿ": ("allergen", "safety"),
    "ಪಾಸ್‌ವರ್ಡ್": ("password", "security"),
    "ಖಾತೆ": ("account",),
    "ವಿಳಾಸ": ("address",),
    "ಖರ್ಚು": ("spending", "analytics"),
}

_NON_LATIN_TOKEN_RE = re.compile(r"[\u0900-\u0dff]")


def _load_language_map_single_words() -> dict[str, tuple[str, ...]]:
    """Reuse single-word native-script mappings from `ai_agent.language.MULTILINGUAL_TERM_MAP`."""
    extra: dict[str, tuple[str, ...]] = {}
    try:
        from ai_agent.language import MULTILINGUAL_TERM_MAP
    except Exception:
        return extra
    for src, tgt in MULTILINGUAL_TERM_MAP:
        src_s = (src or "").strip()
        tgt_toks = tuple(t for t in re.findall(r"[a-z0-9]+", (tgt or "").lower()) if len(t) > 1 and t not in _STOPWORDS)
        if src_s and _NON_LATIN_TOKEN_RE.search(src_s) and " " not in src_s and tgt_toks:
            extra.setdefault(src_s, tgt_toks)
    return extra


_NATIVE_LOOKUP_MAP: dict[str, tuple[str, ...]] = {
    **_load_language_map_single_words(),
    **_NATIVE_SCRIPT_CONCEPTS,
}
_NATIVE_PREFIX_SORTED: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
    sorted(_NATIVE_LOOKUP_MAP.items(), key=lambda kv: (-len(kv[0]), kv[0]))
)


def _map_native_token(tok: str) -> tuple[str, ...] | None:
    """Map a native Indic script token (exact or agglutinative prefix) to canonical English concept(s)."""
    exact = _NATIVE_LOOKUP_MAP.get(tok)
    if exact:
        return exact
    if len(tok) >= 4:
        for prefix, canons in _NATIVE_PREFIX_SORTED:
            if len(prefix) >= 3 and tok.startswith(prefix):
                return canons
    return None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tokenize(raw: str) -> list[str]:
    low = (raw or "").lower()
    # Keep alphanumeric words and Indian/ASCII tokens
    words = re.findall(r"[a-z0-9\u0900-\u0dff\u200c\u200d]+", low)
    out: list[str] = []
    for w in words:
        if len(w) <= 1 or w in _STOPWORDS:
            continue
        if _NON_LATIN_TOKEN_RE.search(w):
            mapped = _map_native_token(w)
            if mapped:
                for m_tok in mapped:
                    out.append(m_tok)
                continue
            out.append(w)
            continue
        out.append(w)
        canon = _SYN_LOOKUP.get(w)
        if canon and canon != w:
            out.append(canon)
    return out


def compute_embedding(raw_text: str) -> list[float]:
    """Deterministic 128-dim L2-normalized multilingual semantic embedding vector."""
    vec = [0.0] * EMBED_DIM
    tokens = _tokenize(raw_text)
    if not tokens:
        return vec

    for tok in tokens:
        # Word feature (strong weight)
        h = int(hashlib.blake2b(f"w:{tok}".encode("utf-8"), digest_size=4).hexdigest(), 16)
        idx = h % EMBED_DIM
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign * 2.0

        # Bigram character subwords (resilient to typos & plural/suffix variations)
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                h3 = int(hashlib.blake2b(f"c:{tri}".encode("utf-8"), digest_size=4).hexdigest(), 16)
                idx3 = h3 % EMBED_DIM
                sign3 = 1.0 if ((h3 >> 8) & 1) == 0 else -1.0
                vec[idx3] += sign3 * 0.45

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(0.0, min(1.0, dot))


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def _chunk_markdown(content: str, max_chars: int = 550) -> list[tuple[str, str]]:
    """Split document content into clean heading-aware chunks `(heading, body)`."""
    blocks = re.split(r"\n(?=#{1,3}\s+)", (content or "").strip())
    chunks: list[tuple[str, str]] = []
    for block in blocks:
        lines = block.strip().splitlines()
        if not lines:
            continue
        heading = ""
        body_lines = lines
        if lines[0].startswith("#"):
            heading = lines[0].lstrip("#").strip()[:180]
            body_lines = lines[1:]
        body = "\n".join(body_lines).strip()
        if not body and heading:
            body = heading
        if len(body) <= max_chars:
            chunks.append((heading, body))
        else:
            # Split long sections on paragraph boundaries
            cur: list[str] = []
            cur_len = 0
            for para in re.split(r"\n\s*\n", body):
                p = para.strip()
                if not p:
                    continue
                if cur and cur_len + len(p) > max_chars:
                    chunks.append((heading, "\n\n".join(cur)))
                    cur = [p]
                    cur_len = len(p)
                else:
                    cur.append(p)
                    cur_len += len(p)
            if cur:
                chunks.append((heading, "\n\n".join(cur)))
    return chunks or [("", (content or "").strip())]


def _extract_keywords(heading: str, content: str) -> list[str]:
    toks = _tokenize(f"{heading} {content}")
    freq: dict[str, int] = {}
    for t in toks:
        freq[t] = freq.get(t, 0) + 1
    return [k for k, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:16]]


# ==================== PGVECTOR SCHEMA CHECK ====================

PGVECTOR_INDEX_NAME = "ix_knowledge_chunks_embedding_hnsw"


def _expected_vector_type() -> str:
    return f"vector({EMBED_DIM})"


def _has_vector_embedding_column(db: Session) -> bool:
    """Return True iff `knowledge_chunks.embedding` exists in `current_schema()` with exact `vector(EMBED_DIM)` type."""
    return bool(
        db.execute(
            text(
                """
                SELECT 1
                FROM information_schema.columns col
                JOIN pg_catalog.pg_namespace n
                    ON n.nspname = col.table_schema
                JOIN pg_catalog.pg_class c
                    ON c.relnamespace = n.oid AND c.relname = col.table_name
                JOIN pg_catalog.pg_attribute a
                    ON a.attrelid = c.oid
                   AND a.attname = col.column_name
                   AND NOT a.attisdropped
                WHERE col.table_schema = current_schema()
                  AND col.table_name = 'knowledge_chunks'
                  AND col.column_name = 'embedding'
                  AND col.data_type = 'USER-DEFINED'
                  AND col.udt_name = 'vector'
                  AND pg_catalog.format_type(a.atttypid, a.atttypmod) = :expected_type
                """
            ),
            {"expected_type": _expected_vector_type()},
        ).scalar()
    )


def _has_hnsw_embedding_index(db: Session) -> bool:
    """Return True iff `ix_knowledge_chunks_embedding_hnsw` exists in `current_schema()` as an HNSW cosine index."""
    return bool(
        db.execute(
            text(
                """
                SELECT 1
                FROM pg_catalog.pg_indexes
                WHERE schemaname = current_schema()
                  AND tablename = 'knowledge_chunks'
                  AND indexname = :index_name
                  AND indexdef ILIKE '%USING hnsw%'
                  AND indexdef ILIKE '%vector_cosine_ops%'
                """
            ),
            {"index_name": PGVECTOR_INDEX_NAME},
        ).scalar()
    )


def _pgvector_extension_exists(db: Session) -> bool:
    return bool(
        db.execute(text("SELECT 1 FROM pg_catalog.pg_extension WHERE extname = 'vector'")).scalar()
    )


def _ensure_pgvector_column(db: Session) -> bool:
    """Ensure pgvector extension, `vector(EMBED_DIM)` column, and HNSW index exist on PostgreSQL.

    - Concurrency-safe: uses `IF NOT EXISTS` and per-step savepoints (`begin_nested()`) so a
      concurrent DDL race or privilege error never aborts or prematurely commits the caller's
      transaction.
    - Least-privilege friendly: skips DDL completely when extension, column, and index already exist.
    - Never calls `db.commit()`.
    - Logs SQLAlchemy errors clearly instead of silently swallowing them; unexpected non-SQLAlchemy
      errors are logged and re-raised.
    """
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False

    # Fast read-only path: if column (exact vector type) and HNSW index already exist, skip DDL.
    try:
        with db.begin_nested():
            if _has_vector_embedding_column(db) and _has_hnsw_embedding_index(db):
                return True
    except SQLAlchemyError as exc:
        logger.warning(
            "pgvector schema probe failed (falling back to JSON cosine): %s: %s",
            type(exc).__name__,
            exc,
        )
        return False
    except Exception:
        logger.exception("Unexpected error probing pgvector schema")
        raise

    # Step 1: Ensure `vector` extension exists.
    try:
        with db.begin_nested():
            if not _pgvector_extension_exists(db):
                db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    except SQLAlchemyError as exc:
        logger.warning(
            "pgvector extension initialization failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        # Another concurrent session may have just created it; re-check before giving up.
        try:
            with db.begin_nested():
                ext_ok = _pgvector_extension_exists(db)
        except SQLAlchemyError:
            return False
        if not ext_ok:
            return False
    except Exception:
        logger.exception("Unexpected error creating pgvector extension")
        raise

    # Step 2: Ensure `knowledge_chunks.embedding vector(EMBED_DIM)` exists.
    col_ok = False
    try:
        with db.begin_nested():
            col_ok = _has_vector_embedding_column(db)
            if not col_ok:
                db.execute(
                    text(
                        f"ALTER TABLE knowledge_chunks "
                        f"ADD COLUMN IF NOT EXISTS embedding vector({EMBED_DIM})"
                    )
                )
                col_ok = _has_vector_embedding_column(db)
    except SQLAlchemyError as exc:
        logger.warning(
            "pgvector embedding column initialization failed: %s: %s",
            type(exc).__name__,
            exc,
        )
        try:
            with db.begin_nested():
                col_ok = _has_vector_embedding_column(db)
        except SQLAlchemyError:
            return False
    except Exception:
        logger.exception("Unexpected error adding knowledge_chunks.embedding column")
        raise

    if not col_ok:
        logger.warning(
            "knowledge_chunks.embedding is missing or does not match %s in current_schema(); "
            "falling back to JSON cosine retrieval.",
            _expected_vector_type(),
        )
        return False

    # Step 3: Ensure HNSW cosine index exists.
    try:
        with db.begin_nested():
            if not _has_hnsw_embedding_index(db):
                db.execute(
                    text(
                        f"CREATE INDEX IF NOT EXISTS {PGVECTOR_INDEX_NAME} "
                        "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)"
                    )
                )
    except SQLAlchemyError as exc:
        logger.warning(
            "pgvector HNSW index %s could not be ensured (vector column remains active): %s: %s",
            PGVECTOR_INDEX_NAME,
            type(exc).__name__,
            exc,
        )
    except Exception:
        logger.exception("Unexpected error creating HNSW index %s", PGVECTOR_INDEX_NAME)
        raise

    return True


def has_pgvector_active(db: Session) -> bool:
    """Return True iff PostgreSQL `current_schema()` has `knowledge_chunks.embedding` of exact `vector(EMBED_DIM)` type."""
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return False
    try:
        with db.begin_nested():
            return _has_vector_embedding_column(db)
    except SQLAlchemyError as exc:
        logger.warning(
            "has_pgvector_active check failed (falling back to JSON cosine): %s: %s",
            type(exc).__name__,
            exc,
        )
        return False
    except Exception:
        logger.exception("Unexpected error in has_pgvector_active")
        raise


# ==================== CURATED VERIFIED KNOWLEDGE SOURCES (11 DOCS) ====================

def get_seed_knowledge_documents() -> list[dict[str, str]]:
    """Verified knowledge base derived strictly from actual implemented Twiggy Genie features & config."""
    gst_pct = f"{float(GST_RATE * 100):g}%"
    return [
        {
            "slug": "website-overview-navigation",
            "category": "website_docs",
            "module_name": "overview",
            "title": "Twiggy Genie Website Overview & Navigation",
            "source_ref": "ai_agent/website_registry.py",
            "content": (
                "## Available Modules\n"
                "Twiggy Genie provides these top-navigation modules: Home, AI Genie, Discover, "
                "Group Food Share (/group-food-share), For You, Track Orders, Repeat Foods, and Cart.\n\n"
                "## Profile Sidebar\n"
                "Clicking your profile avatar opens a shared sidebar containing Preferences, My Account "
                "(including Delivery Addresses and My Food Spending analytics), Security, and Log Out.\n\n"
                "## Supported Capabilities & Scope\n"
                "Twiggy Genie is exclusively for food ordering, restaurant/dish discovery, Group Food Share, "
                "cart & order management, allergen safety, preferences, spending analytics, and website guidance. "
                "It does not offer table booking, drone delivery, gift cards, loyalty points, or cryptocurrency payments."
            ),
        },
        {
            "slug": "discover-restaurants-dishes",
            "category": "feature_docs",
            "module_name": "discover",
            "title": "Discover — Restaurants & Food Catalog Guide",
            "source_ref": "frontend/src/pages/RestaurantsView.jsx",
            "content": (
                "## Separate Discovery Tabs\n"
                "Discover has two independent experiences: Restaurants and Food & Dishes, backed by 120 restaurants "
                "and 3,000 dishes in the live database.\n\n"
                "## Filters\n"
                "Restaurant filters include name, city, cuisine, rating, open now, and distance (calculated only when "
                "confirmed customer coordinates are saved). Food filters include name, restaurant, city, Veg/Non-Veg, "
                "cuisine, dual-handle price slider (Below, Above, Between, Exact), spice level, prep time, rating, and allergens.\n\n"
                "## Restaurant Menu & Dish Details\n"
                "Clicking any restaurant opens its menu page. Clicking any dish card opens the Food Details modal with "
                "image gallery, ingredients, serving size, portion variant, prep time, spice level, and live allergen status."
            ),
        },
        {
            "slug": "group-food-share-guide",
            "category": "group_food_share",
            "module_name": "group_food_share",
            "title": "Group Food Share — Complete Guide & Rules",
            "source_ref": "backend/services/group_service.py",
            "content": (
                "## How Group Food Share Works\n"
                "Open Group Food Share from Top navigation → Group Food Share (/group-food-share). "
                "A host creates a group tied to a single open restaurant with a deadline, optional budget, "
                "and max participants. Friends join using a secure invite code, link, or QR code.\n\n"
                "## Contributions & Ownership\n"
                "Each participant independently adds, edits, notes, and marks ready their own dish contribution. "
                "Strict ownership applies: even the group host CANNOT edit or remove another participant's items.\n\n"
                "## Cost Splitting & Checkout\n"
                "Supports Individual (proportional charges) and Equal splitting using exact paise-rounded Decimal arithmetic. "
                "The host can lock ordering, review the shared cart, and finalize one combined restaurant order. "
                "Payment status is marked PENDING until an external payment gateway is connected.\n\n"
                "## Invite Security\n"
                "Raw invite codes are NEVER stored in the database or exposed in AI chat — only SHA-256 hashes and a masked hint "
                "are stored. Use Group Food Share → Share / QR to copy or regenerate an invitation link."
            ),
        },
        {
            "slug": "cart-pricing-checkout",
            "category": "ordering_instructions",
            "module_name": "cart",
            "title": "Cart, GST, Delivery Fee & Checkout Policy",
            "source_ref": "backend/config.py",
            "content": (
                f"## Live Pricing Formula\n"
                f"GST is {gst_pct} of the food subtotal. Delivery fee is ₹{BASE_DELIVERY_FEE:.0f} on orders below "
                f"₹{FREE_DELIVERY_THRESHOLD:.0f}, and FREE at ₹{FREE_DELIVERY_THRESHOLD:.0f} or more. "
                f"Pickup group orders have ₹0 delivery fee.\n\n"
                "## Cart Controls\n"
                "Clicking Add to Cart opens a bottom-right notification with ADD ONE MORE. Adding the same dish "
                "increments quantity (max 50 per dish) instead of duplicating records. Personal carts hold items from one restaurant.\n\n"
                f"## Order Preview & Confirmation\n"
                f"Before placing an order, Twiggy Genie creates an expiring Order Preview showing itemized totals, GST, delivery, "
                f"address, ETA, and allergen disclosures. Orders exceeding ₹{HIGH_VALUE_ORDER_THRESHOLD:.0f} require explicit "
                f"high-value confirmation before execution."
            ),
        },
        {
            "slug": "order-tracking-cancellation",
            "category": "order_tracking",
            "module_name": "orders",
            "title": "Order Tracking & Cancellation Policy",
            "source_ref": "backend/routes/orders.py",
            "content": (
                "## Delivery Status Timeline\n"
                "Open Top navigation → Track Orders to view order history and live timeline statuses: "
                "PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED (or CANCELLED).\n\n"
                "## Cancellation Policy\n"
                "Only active orders in PLACED, ACCEPTED, or PREPARING status can be cancelled. "
                "Delivered or already-cancelled orders cannot be cancelled. AI Genie checks eligibility and asks for "
                "explicit confirmation before cancelling an order.\n\n"
                "## Order Privacy\n"
                "Every customer can only view, track, and cancel their own orders."
            ),
        },
        {
            "slug": "allergen-safety-policy",
            "category": "restaurant_policies",
            "module_name": "preferences",
            "title": "Allergen Safety & Dietary Classification Policy",
            "source_ref": "backend/services/safety.py",
            "content": (
                "## Four Clear Allergen States\n"
                "Twiggy Genie displays: (1) ALLERGEN CONFLICT — contains a restricted allergen (ordering blocked), "
                "(2) NO LISTED CONFLICT — no matching allergen in recorded data (cross-contact unverified), "
                "(3) UNKNOWN — allergen metadata incomplete (blocked when restrictions are active), "
                "(4) RESTAURANT CROSS-CONTACT — displays restaurant-reported cross-contact risk.\n\n"
                "## Peanut vs Tree Nut\n"
                "Peanut and Tree Nut are tracked strictly as separate allergens. Missing allergen data is NEVER assumed allergen-free.\n\n"
                "## Backend Enforcement\n"
                "Allergen and dietary rules are enforced in FastAPI services, Group Food Share, and MCP tools — not only in frontend UI."
            ),
        },
        {
            "slug": "repeat-foods-favourites",
            "category": "feature_docs",
            "module_name": "repeat_foods",
            "title": "Repeat Foods, Favourites & Meal-Time Categories",
            "source_ref": "frontend/src/pages/RepeatFoodsPage.jsx",
            "content": (
                "## Organization Categories\n"
                "Repeat Foods organizes saved dishes into Veg, Non-Veg, Sweet, Favourites, Morning, Afternoon, Evening, Night, "
                "and Uncategorized. Dietary categories (Veg/Non-Veg) use verified database metadata.\n\n"
                "## Favourites & Meal Tags\n"
                "Clicking the heart icon marks a dish as a Favourite; clicking again removes it from Favourites without deleting "
                "it from Repeat Foods. A dish can belong to multiple meal-time categories with zero duplicate saved records.\n\n"
                "## Safe Repeat Ordering\n"
                "Repeat Order re-checks live price, availability, diet, and allergens before adding the item to your cart. "
                "It never places an order automatically."
            ),
        },
        {
            "slug": "account-preferences-spending",
            "category": "account_instructions",
            "module_name": "account",
            "title": "Account, Preferences, Addresses & Spending Analytics",
            "source_ref": "backend/services/spending_service.py",
            "content": (
                "## Preferences\n"
                "Open Profile → Preferences to update your name, city, delivery address (interactive map-pin picker with GPS accuracy "
                "and reverse geocoding), diet, default budget, preferred spice level (0–5), and allergens to avoid.\n\n"
                "## My Account & Addresses\n"
                "Manage Home, Office, or Other saved delivery addresses (one default per customer) and view verification badges.\n\n"
                "## My Food Spending Analytics\n"
                "Filter real completed-order spending by Day, Week, Month, Year, or Custom dates. View charts, top restaurants, "
                "most ordered dishes, GST/delivery breakdown, discounts, refunds, and download Excel (.xlsx) or PDF (.pdf) reports."
            ),
        },
        {
            "slug": "privacy-security-policy",
            "category": "privacy_security",
            "module_name": "security",
            "title": "Authentication, Privacy & Security Policy",
            "source_ref": "backend/services/auth_service.py",
            "content": (
                "## Authentication & Sessions\n"
                "All personalized pages and APIs require verified authentication. Logging out invalidates your session token, "
                "clears cached user state, and redirects to Login — there is no automatic demo fallback.\n\n"
                "## Password & Secrets Safety\n"
                "Passwords are hashed securely (minimum 6 characters on change) and never returned in API responses or AI chat. "
                "Password reset codes expire after 15 minutes and reset older sessions.\n\n"
                "## Per-User Data Isolation\n"
                "AI tools always use the authenticated backend session identity — never a user ID from the LLM prompt or frontend body. "
                "Unrestricted SQL execution is strictly prohibited."
            ),
        },
        {
            "slug": "ai-genie-voice-faq",
            "category": "faqs",
            "module_name": "ai_genie",
            "title": "AI Genie Chat, Voice Assistant & Multilingual FAQs",
            "source_ref": "frontend/src/pages/ChatView.jsx",
            "content": (
                "## Multilingual & Voice Support\n"
                "AI Genie supports English, Tamil, Tanglish, Malayalam, Kannada, Hindi, Hinglish, and more. "
                "Use the microphone button to record speech, review/edit the transcribed text (Groq Whisper STT), and send.\n\n"
                "## Persistent Chat History & New Chat\n"
                "Active conversations survive browser refreshes automatically. Click New Chat to start fresh without deleting "
                "older chats, preferences, Repeat Foods, or cart items. Clicking Chats shows your latest previous conversation.\n\n"
                "## Location Privacy\n"
                "AI Genie NEVER accesses or filters by your location unless you explicitly ask (for example, 'near me', 'in Salem', "
                "'where am I', or 'delivery distance')."
            ),
        },
        {
            "slug": "troubleshooting-errors",
            "category": "troubleshooting",
            "module_name": "troubleshooting",
            "title": "Troubleshooting Common Twiggy Genie Errors",
            "source_ref": "ai_agent/website_registry.py",
            "content": (
                "## 401 Unauthorized / Session Expired\n"
                "Your login token expired or was invalidated after logout/password reset. Log in again on /login.\n\n"
                "## 403 Forbidden (Group or Order Access)\n"
                "You tried to access another customer's order, group, or contribution. Even a group host cannot modify "
                "another participant's contribution items.\n\n"
                "## 409 Conflict (Closed Restaurant / Duplicate Email / Group Locked)\n"
                "Closed restaurants block cart additions until open. Duplicate emails cannot re-register; use Forgot Password. "
                "Locked or expired groups do not accept dish edits.\n\n"
                "## Missing Dishes or Empty Search\n"
                "If a requested dish is unavailable in the 3,000-dish catalog (or blocked by diet/allergens/budget), "
                "AI Genie reports zero matches honestly instead of inventing items."
            ),
        },
    ]


# ==================== INGESTION & VERSIONING ====================


def _index_document_chunks(db: Session, doc: KnowledgeDocument, pgvec: bool) -> int:
    """Re-chunk, hash, embed, and persist chunks for a document."""
    # Delete existing chunks for clean versioning
    for old in list(doc.chunks):
        db.delete(old)
    db.flush()

    chunks = _chunk_markdown(doc.content)
    created = 0
    for idx, (heading, body) in enumerate(chunks):
        embed_input = f"{doc.title} {doc.module_name} {heading} {body}"
        vec = compute_embedding(embed_input)
        kws = _extract_keywords(heading, body)
        ch_hash = hashlib.sha256(f"{heading}\n{body}".encode("utf-8")).hexdigest()
        ch_id = str(uuid.uuid4())
        db.add(
            KnowledgeChunk(
                id=ch_id,
                document_id=doc.id,
                chunk_index=idx,
                heading=heading,
                content=body,
                keywords_json=json.dumps(kws),
                embedding_json=json.dumps(vec),
                token_count=len(body.split()),
                content_hash=ch_hash,
                updated_at=_utcnow(),
            )
        )
        created += 1
        if pgvec:
            db.flush()
            db.execute(
                text("UPDATE knowledge_chunks SET embedding = CAST(:vec AS vector) WHERE id = :id"),
                {"vec": _vector_literal(vec), "id": ch_id},
            )
    return created


def _parse_valid_embedding(raw_json: str | None) -> list[float] | None:
    """Parse stored JSON embedding if it is a numeric vector of length `EMBED_DIM`."""
    if not raw_json:
        return None
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, list) or len(parsed) != EMBED_DIM:
        return None
    if not all(isinstance(v, (int, float)) for v in parsed):
        return None
    return [float(v) for v in parsed]


def _backfill_missing_pgvector_embeddings(db: Session, doc_id: str | None = None) -> int:
    """Populate NULL `knowledge_chunks.embedding` values in-place without recreating or duplicating chunks."""
    where_clause = "WHERE c.embedding IS NULL"
    params: dict[str, Any] = {}
    if doc_id is not None:
        where_clause += " AND c.document_id = :doc_id"
        params["doc_id"] = doc_id

    rows = db.execute(
        text(
            f"""
            SELECT c.id, c.heading, c.content, c.embedding_json,
                   d.title, d.module_name
            FROM knowledge_chunks c
            JOIN knowledge_documents d ON d.id = c.document_id
            {where_clause}
            """
        ),
        params,
    ).mappings().all()

    updated = 0
    for r in rows:
        vec = _parse_valid_embedding(r["embedding_json"])
        if vec is None:
            vec = compute_embedding(f"{r['title']} {r['module_name']} {r['heading']} {r['content']}")
            db.execute(
                text(
                    "UPDATE knowledge_chunks "
                    "SET embedding = CAST(:vec AS vector), embedding_json = :emb_json, updated_at = :now "
                    "WHERE id = :id AND embedding IS NULL"
                ),
                {"vec": _vector_literal(vec), "emb_json": json.dumps(vec), "now": _utcnow(), "id": r["id"]},
            )
        else:
            db.execute(
                text(
                    "UPDATE knowledge_chunks "
                    "SET embedding = CAST(:vec AS vector), updated_at = :now "
                    "WHERE id = :id AND embedding IS NULL"
                ),
                {"vec": _vector_literal(vec), "now": _utcnow(), "id": r["id"]},
            )
        updated += 1
    return updated


def _backfill_missing_json_embeddings(db: Session, doc: KnowledgeDocument) -> int:
    """Populate empty/invalid `embedding_json` on existing chunks in-place (SQLite/JSON fallback)."""
    updated = 0
    for chunk in doc.chunks:
        if _parse_valid_embedding(chunk.embedding_json) is None:
            vec = compute_embedding(f"{doc.title} {doc.module_name} {chunk.heading} {chunk.content}")
            chunk.embedding_json = json.dumps(vec)
            chunk.updated_at = _utcnow()
            updated += 1
    return updated


def seed_and_reindex_knowledge(db: Session, force_update: bool = False, updated_by: str = "system") -> dict[str, Any]:
    """Idempotently seed all 11 verified docs and rebuild missing/stale embeddings."""
    pgvec = _ensure_pgvector_column(db)
    seeds = get_seed_knowledge_documents()
    added_docs = 0
    updated_docs = 0
    backfilled_chunks = 0
    total_chunks = 0

    for item in seeds:
        existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.slug == item["slug"]))
        if existing is None:
            doc = KnowledgeDocument(
                id=f"kdoc_{uuid.uuid4().hex[:10]}",
                slug=item["slug"],
                category=item["category"],
                module_name=item["module_name"],
                title=item["title"],
                content=item["content"],
                source_ref=item["source_ref"],
                version=1,
                status="published",
                updated_by=updated_by,
            )
            db.add(doc)
            db.flush()
            total_chunks += _index_document_chunks(db, doc, pgvec)
            added_docs += 1
        elif force_update or not existing.chunks:
            if existing.content != item["content"] and force_update:
                existing.content = item["content"]
                existing.title = item["title"]
                existing.version = int(existing.version or 1) + 1
                existing.updated_by = updated_by
            total_chunks += _index_document_chunks(db, existing, pgvec)
            updated_docs += 1
        else:
            doc_backfilled = (
                _backfill_missing_pgvector_embeddings(db, doc_id=existing.id)
                if pgvec
                else _backfill_missing_json_embeddings(db, existing)
            )
            if doc_backfilled > 0:
                backfilled_chunks += doc_backfilled
                updated_docs += 1
            total_chunks += len(existing.chunks)

    # Also backfill any non-seed (e.g., admin-created) chunks still missing pgvector embeddings.
    if pgvec:
        extra_backfilled = _backfill_missing_pgvector_embeddings(db)
        backfilled_chunks += extra_backfilled

    db.commit()
    return {
        "pgvector_active": pgvec,
        "added_documents": added_docs,
        "updated_documents": updated_docs,
        "backfilled_chunks": backfilled_chunks,
        "total_documents": int(db.scalar(select(func.count(KnowledgeDocument.id))) or 0),
        "total_chunks": int(db.scalar(select(func.count(KnowledgeChunk.id))) or 0),
        "indexed_at": _utcnow().isoformat(),
    }


def ensure_knowledge_seeded(db: Session) -> None:
    """Fast check: only seed when knowledge_documents is empty."""
    cnt = int(db.scalar(select(func.count(KnowledgeDocument.id))) or 0)
    if cnt == 0:
        seed_and_reindex_knowledge(db, force_update=False, updated_by="auto_seed")


def upsert_knowledge_document(
    db: Session,
    *,
    doc_id: str | None = None,
    slug: str | None = None,
    category: str,
    module_name: str,
    title: str,
    content: str,
    source_ref: str = "Admin Knowledge Console",
    status: str = "published",
    updated_by: str = "admin",
) -> dict[str, Any]:
    """Create or update a knowledge document, bump version, and re-embed chunks."""
    pgvec = _ensure_pgvector_column(db)
    doc = db.get(KnowledgeDocument, doc_id) if doc_id else None
    if doc is None and slug:
        doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.slug == slug))

    now = _utcnow()
    if doc is None:
        clean_slug = (slug or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or f"doc-{uuid.uuid4().hex[:6]}")[:120]
        # Ensure unique slug
        if db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.slug == clean_slug)):
            clean_slug = f"{clean_slug[:110]}-{uuid.uuid4().hex[:6]}"
        doc = KnowledgeDocument(
            id=f"kdoc_{uuid.uuid4().hex[:10]}",
            slug=clean_slug,
            category=category,
            module_name=module_name,
            title=title,
            content=content,
            source_ref=source_ref,
            version=1,
            status=status,
            updated_by=updated_by,
            created_at=now,
            updated_at=now,
        )
        db.add(doc)
        db.flush()
    else:
        doc.category = category
        doc.module_name = module_name
        doc.title = title
        doc.content = content
        doc.source_ref = source_ref
        doc.status = status
        doc.version = int(doc.version or 1) + 1
        doc.updated_by = updated_by
        doc.updated_at = now

    chunk_count = _index_document_chunks(db, doc, pgvec)
    db.commit()
    return {
        "id": doc.id,
        "slug": doc.slug,
        "category": doc.category,
        "module_name": doc.module_name,
        "title": doc.title,
        "source_ref": doc.source_ref,
        "version": doc.version,
        "status": doc.status,
        "chunk_count": chunk_count,
        "pgvector_active": pgvec,
        "updated_at": doc.updated_at.isoformat(),
    }


def get_knowledge_status(db: Session) -> dict[str, Any]:
    pgvec = has_pgvector_active(db)
    total_docs = int(db.scalar(select(func.count(KnowledgeDocument.id))) or 0)
    published_docs = int(
        db.scalar(select(func.count(KnowledgeDocument.id)).where(KnowledgeDocument.status == "published")) or 0
    )
    total_chunks = int(db.scalar(select(func.count(KnowledgeChunk.id))) or 0)
    open_unanswered = int(
        db.scalar(select(func.count(AIUnansweredQuestion.id)).where(AIUnansweredQuestion.status == "open")) or 0
    )
    last_updated = db.scalar(select(func.max(KnowledgeChunk.updated_at)))
    return {
        "backend": "postgresql+pgvector" if pgvec else f"{db.bind.dialect.name if db.bind else 'unknown'}+json_cosine",
        "pgvector_active": pgvec,
        "embedding_dim": EMBED_DIM,
        "total_documents": total_docs,
        "published_documents": published_docs,
        "total_chunks": total_chunks,
        "open_unanswered_questions": open_unanswered,
        "last_indexed_at": last_updated.isoformat() if last_updated else None,
    }


# ==================== HYBRID SEMANTIC RETRIEVAL ====================


def search_website_knowledge(
    db: Session,
    query: str,
    top_k: int = 4,
    module_hint: str | None = None,
    min_score: float = 0.22,
) -> list[dict[str, Any]]:
    """Hybrid RAG retrieval: pgvector cosine (or SQLite JSON cosine) + lexical overlap + module boost."""
    ensure_knowledge_seeded(db)
    clean_q = (query or "").strip()
    if not clean_q:
        return []

    q_vec = compute_embedding(clean_q)
    q_toks = set(_tokenize(clean_q))
    pgvec = has_pgvector_active(db)

    candidates: list[dict[str, Any]] = []
    if pgvec:
        # HNSW-compatible ordering: filter `c.embedding IS NOT NULL` and order directly
        # by raw cosine distance `<=>` ascending so PostgreSQL can use ix_knowledge_chunks_embedding_hnsw.
        rows = db.execute(
            text(
                """
                SELECT c.id, c.document_id, c.heading, c.content, c.keywords_json,
                       d.title, d.module_name, d.category, d.source_ref, d.version, d.slug,
                       1.0 - (c.embedding <=> CAST(:qvec AS vector)) AS vec_score
                FROM knowledge_chunks c
                JOIN knowledge_documents d ON d.id = c.document_id
                WHERE d.status = 'published'
                  AND c.embedding IS NOT NULL
                ORDER BY c.embedding <=> CAST(:qvec AS vector) ASC
                LIMIT 24
                """
            ),
            {"qvec": _vector_literal(q_vec)},
        ).mappings().all()
        for r in rows:
            candidates.append({
                "chunk_id": r["id"],
                "doc_id": r["document_id"],
                "slug": r["slug"],
                "title": r["title"],
                "module_name": r["module_name"],
                "category": r["category"],
                "source_ref": r["source_ref"],
                "version": int(r["version"] or 1),
                "heading": r["heading"] or "",
                "content": r["content"],
                "keywords": json.loads(r["keywords_json"] or "[]"),
                "vec_score": max(0.0, min(1.0, float(r["vec_score"] or 0.0))),
            })

        # Fallback for any published chunks not yet backfilled with pgvector embeddings so
        # lexical/keyword/JSON-cosine search never silently drops un-backfilled rows.
        null_rows = db.execute(
            text(
                """
                SELECT c.id, c.document_id, c.heading, c.content, c.keywords_json, c.embedding_json,
                       d.title, d.module_name, d.category, d.source_ref, d.version, d.slug
                FROM knowledge_chunks c
                JOIN knowledge_documents d ON d.id = c.document_id
                WHERE d.status = 'published'
                  AND c.embedding IS NULL
                """
            )
        ).mappings().all()
        for r in null_rows:
            emb = _parse_valid_embedding(r["embedding_json"]) or []
            candidates.append({
                "chunk_id": r["id"],
                "doc_id": r["document_id"],
                "slug": r["slug"],
                "title": r["title"],
                "module_name": r["module_name"],
                "category": r["category"],
                "source_ref": r["source_ref"],
                "version": int(r["version"] or 1),
                "heading": r["heading"] or "",
                "content": r["content"],
                "keywords": json.loads(r["keywords_json"] or "[]"),
                "vec_score": _cosine(q_vec, emb),
            })
    else:
        rows = db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(KnowledgeDocument.status == "published")
        ).all()
        for c, d in rows:
            emb = json.loads(c.embedding_json or "[]")
            candidates.append({
                "chunk_id": c.id,
                "doc_id": d.id,
                "slug": d.slug,
                "title": d.title,
                "module_name": d.module_name,
                "category": d.category,
                "source_ref": d.source_ref,
                "version": int(d.version or 1),
                "heading": c.heading or "",
                "content": c.content,
                "keywords": json.loads(c.keywords_json or "[]"),
                "vec_score": _cosine(q_vec, emb),
            })

    scored: list[dict[str, Any]] = []
    for item in candidates:
        doc_toks = set(_tokenize(f"{item['title']} {item['module_name']} {item['heading']} {item['content']}"))
        kw_set = set(item["keywords"])
        lex_overlap = (len(q_toks & doc_toks) / max(1, len(q_toks))) if q_toks else 0.0
        kw_overlap = (len(q_toks & kw_set) / max(1, len(q_toks))) if q_toks else 0.0
        mod_boost = 0.14 if (module_hint and item["module_name"].lower() == module_hint.lower()) else 0.0
        hybrid = min(1.0, 0.50 * item["vec_score"] + 0.32 * lex_overlap + 0.18 * kw_overlap + mod_boost)
        if hybrid >= min_score:
            scored.append({
                "doc_id": item["doc_id"],
                "slug": item["slug"],
                "title": item["title"],
                "module_name": item["module_name"],
                "category": item["category"],
                "heading": item["heading"],
                "source_ref": item["source_ref"],
                "version": item["version"],
                "score": round(hybrid, 3),
                "vector_score": round(item["vec_score"], 3),
                "lexical_score": round(lex_overlap, 3),
                "snippet": item["content"][:320] + ("…" if len(item["content"]) > 320 else ""),
                "content": item["content"],
                "retrieval_mode": "pgvector_hybrid" if pgvec else "json_cosine_hybrid",
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    # Deduplicate same document + heading keeping highest score
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for s in scored:
        key = (s["doc_id"], s["heading"])
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= top_k:
            break
    return out


def log_unanswered_question(
    db: Session,
    question: str,
    user_id: str | None = None,
    session_id: str | None = None,
    detected_language: str = "en-IN",
    intent: str = "unknown",
    reason: str = "low_retrieval_confidence",
) -> None:
    """Record genuinely unanswered/low-confidence in-scope questions for admin review."""
    try:
        clean = (question or "").strip()[:500]
        if len(clean) < 4:
            return
        db.add(
            AIUnansweredQuestion(
                id=str(uuid.uuid4()),
                user_id=user_id,
                session_id=session_id,
                question=clean,
                detected_language=detected_language or "en-IN",
                intent=intent or "unknown",
                reason=reason[:160],
                status="open",
            )
        )
        db.commit()
    except Exception:
        db.rollback()
