"""Hybrid RAG search service using Docling Serve HybridChunker + LiteLLM (ollama/bge-m3).

Follows the project AI stack:
  - Document parsing/chunking: Docling Serve `/v1/chunk/hybrid/file` (`convert_do_ocr=false`)
  - Embeddings: LiteLLM (`litellm.aembedding`) targeting local Ollama `ollama/bge-m3` (1024-dim)
  - Observability: optional Langfuse callbacks & `@observe` when keys are configured
  - Retrieval: Reciprocal Rank Fusion (RRF, k=60) combining lexical and cosine vector ranks
  - Offline fallback: pypdf / markdown heading splitter + lexical ranking when services are offline
"""

from __future__ import annotations

import json
import math
import mimetypes
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import httpx
import numpy as np
from pypdf import PdfReader

from karkas_ai.config import Settings
from karkas_ai.models import DatasheetSearchResponse, DatasheetSearchResult

F = TypeVar("F", bound=Callable[..., Any])

_CACHE_FILENAME = ".datasheet_rag_cache.json"
_DOCLING_EXTS = {".pdf", ".docx", ".pptx", ".html", ".htm"}
_TEXT_EXTS = {".md", ".txt", ".json", ".csv"}
_RRF_K = 60


def _safe_observe(name: str) -> Callable[[F], F]:
    """Attach Langfuse @observe only when credentials are configured."""

    def decorator(func: F) -> F:
        if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
            return func
        try:
            from langfuse import observe  # type: ignore[attr-defined]

            return observe(name=name)(func)  # type: ignore[return-value]
        except Exception:
            try:
                from langfuse.decorators import observe  # type: ignore[no-redef]

                return observe(name=name)(func)  # type: ignore[return-value]
            except Exception:
                return func

    return decorator


def _cache_path(cfg: Settings) -> Path:
    return cfg.wip_dir / _CACHE_FILENAME


def _load_cache(cfg: Settings) -> dict[str, Any]:
    path = _cache_path(cfg)
    if not path.is_file():
        return {"entries": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (
            data
            if isinstance(data, dict) and isinstance(data.get("entries"), dict)
            else {"entries": {}}
        )
    except (OSError, ValueError):
        return {"entries": {}}


def _save_cache(cfg: Settings, cache: dict[str, Any]) -> None:
    path = _cache_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def invalidate_datasheet_cache(cfg: Settings) -> None:
    """Drop cached chunks/embeddings after new datasheet upload."""
    path = _cache_path(cfg)
    if path.is_file():
        path.unlink(missing_ok=True)


def _split_markdown_chunks(text: str, filename: str, max_chars: int = 700) -> list[dict[str, Any]]:
    sections = re.split(r"(?=\n#{1,3}\s+)", text)
    chunks: list[dict[str, Any]] = []
    for sec in sections:
        clean = sec.strip()
        if not clean:
            continue
        heading_match = re.match(r"^#{1,3}\s+(.+)", clean)
        heading = heading_match.group(1).strip() if heading_match else filename
        for start in range(0, len(clean), max_chars):
            piece = clean[start : start + max_chars].strip()
            if piece:
                chunks.append({"text": piece, "headings": heading, "pages": []})
    return chunks[:40]


def _extract_pdf_fallback(path: Path) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    try:
        reader = PdfReader(str(path))
        for page_idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if not text:
                continue
            for start in range(0, len(text), 750):
                piece = text[start : start + 750].strip()
                if piece:
                    chunks.append(
                        {"text": piece, "headings": f"стр. {page_idx}", "pages": [page_idx]}
                    )
    except Exception:
        return []
    return chunks[:40]


async def _parse_with_docling_serve(cfg: Settings, path: Path) -> list[dict[str, Any]] | None:
    if not cfg.docling_serve_url or path.suffix.lower() not in _DOCLING_EXTS:
        return None
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    url = f"{cfg.docling_serve_url.rstrip('/')}/v1/chunk/hybrid/file"
    headers = {"X-Api-Key": cfg.docling_api_key} if cfg.docling_api_key else {}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                url,
                files={"files": (path.name, path.read_bytes(), mime)},
                data={"convert_do_ocr": "false"},
                headers=headers,
            )
            resp.raise_for_status()
            payload = resp.json()
    except Exception:
        return None

    raw_chunks = payload.get("chunks")
    if not isinstance(raw_chunks, list) or not raw_chunks:
        return None

    parsed: list[dict[str, Any]] = []
    for item in raw_chunks:
        if not isinstance(item, dict):
            continue
        txt = str(item.get("text") or item.get("raw_text") or "").strip()
        if not txt:
            continue
        headings = item.get("headings") or []
        heading_str = (
            " > ".join(str(h) for h in headings if h)
            if isinstance(headings, list)
            else str(headings)
        )
        pages = item.get("page_numbers") or []
        parsed.append({"text": txt, "headings": heading_str or path.name, "pages": pages})
    return parsed or None


async def parse_file_chunks(cfg: Settings, path: Path) -> tuple[list[dict[str, Any]], str]:
    """Parse a datasheet or fact file into layout-aware chunks with chunker provenance."""
    ext = path.suffix.lower()
    if ext in _DOCLING_EXTS:
        docling_chunks = await _parse_with_docling_serve(cfg, path)
        if docling_chunks:
            return docling_chunks, "docling_hybrid"
        if ext == ".pdf":
            pdf_chunks = _extract_pdf_fallback(path)
            if pdf_chunks:
                return pdf_chunks, "markdown_fallback"
        return [{"text": path.name, "headings": path.name, "pages": []}], "markdown_fallback"

    if ext in _TEXT_EXTS:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return _split_markdown_chunks(text, path.name), "markdown_fallback"

    return [{"text": path.name, "headings": path.name, "pages": []}], "markdown_fallback"


async def _embed_texts(cfg: Settings, texts: list[str]) -> list[list[float]] | None:
    if not texts or not cfg.ollama_base_url:
        return None
    try:
        import litellm

        litellm.drop_params = True
        if cfg.langfuse_public_key and cfg.langfuse_secret_key:
            litellm.success_callback = ["langfuse"]
            litellm.failure_callback = ["langfuse"]

        kwargs: dict[str, Any] = {
            "model": cfg.embedding_model,
            "input": texts,
            "timeout": 25,
        }
        if cfg.embedding_model.startswith("ollama"):
            kwargs["api_base"] = cfg.ollama_base_url

        resp = await litellm.aembedding(**kwargs)
        vectors = [
            [round(float(v), 5) for v in item["embedding"]]
            for item in resp.data
            if item.get("embedding")
        ]
        return vectors if len(vectors) == len(texts) else None
    except Exception:
        return None


def _cosine_normalize(vec: list[float]) -> np.ndarray | None:
    arr = np.asarray(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if not math.isfinite(norm) or norm < 1e-8:
        return None
    return arr / norm


def _lexical_score(query_terms: list[str], title: str, heading: str, text: str) -> float:
    if not query_terms:
        return 0.5
    t_low = title.lower()
    h_low = heading.lower()
    x_low = text.lower()
    score = 0.0
    for term in query_terms:
        if term in t_low:
            score += 3.0
        if term in h_low:
            score += 2.0
        score += float(x_low.count(term))
    return score


def _collect_source_files(cfg: Settings) -> list[Path]:
    roots = [
        cfg.master_context_dir / "equipment_datasheets",
        cfg.master_context_dir / "inputs_measurements" / "facts",
    ]
    files: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for item in sorted(root.iterdir()):
            if item.is_file() and item.name != ".gitkeep":
                files.append(item)
    return files


@_safe_observe(name="datasheet-hybrid-search")
async def search_datasheets_hybrid(
    cfg: Settings,
    query: str,
    limit: int = 12,
) -> DatasheetSearchResponse:
    """Search equipment datasheets & facts via Paperless -> Docling+bge-m3 RRF -> local lexical."""
    clean_q = query.strip()

    # 1. Optional external Paperless-ngx archive takes highest priority when configured
    if cfg.paperless_url and cfg.paperless_token and clean_q:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    f"{cfg.paperless_url.rstrip('/')}/api/documents/",
                    params={"query": clean_q},
                    headers={"Authorization": f"Token {cfg.paperless_token}"},
                )
                resp.raise_for_status()
                data = resp.json()
                results = [
                    DatasheetSearchResult(
                        source="paperless",
                        title=str(doc.get("title") or doc.get("original_file_name") or "PDF"),
                        path_or_url=(
                            f"{cfg.paperless_url.rstrip('/')}/documents/{doc['id']}/details"
                        ),
                        snippet=str(doc.get("content") or "")[:240],
                        score=1.0,
                    )
                    for doc in data.get("results", [])[:limit]
                ]
                return DatasheetSearchResponse(query=clean_q, backend="paperless", results=results)
        except Exception:
            pass

    # 2. Local index with Docling HybridChunker + Ollama bge-m3 embeddings
    files = _collect_source_files(cfg)
    cache = _load_cache(cfg)
    entries: dict[str, Any] = cache["entries"]
    cache_dirty = False
    used_docling = False
    used_vectors = False

    all_records: list[dict[str, Any]] = []
    for fpath in files:
        st = fpath.stat()
        rel = str(fpath.relative_to(cfg.repo_root))
        cache_key = f"{rel}:{st.st_size}:{st.st_mtime_ns}"
        entry = entries.get(cache_key)
        if entry is None:
            chunks, chunker = await parse_file_chunks(cfg, fpath)
            # Only embed when query is non-empty or when caching real Docling PDF chunks
            vectors: list[list[float]] | None = None
            if chunker == "docling_hybrid" or clean_q:
                chunk_inputs = [
                    f"{fpath.name} | {c['headings']}\n{c['text'][:1200]}" for c in chunks
                ]
                # Batch requests to avoid overwhelming CPU Ollama
                collected: list[list[float]] = []
                for i in range(0, len(chunk_inputs), 8):
                    batch_vecs = await _embed_texts(cfg, chunk_inputs[i : i + 8])
                    if batch_vecs is None:
                        collected = []
                        break
                    collected.extend(batch_vecs)
                if len(collected) == len(chunks):
                    vectors = collected
            entry = {
                "title": fpath.name,
                "rel": rel,
                "chunker": chunker,
                "chunks": chunks,
                "vectors": vectors,
            }
            # Purge stale versions of the same file path before saving
            stale_keys = [k for k in entries if k.startswith(f"{rel}:") and k != cache_key]
            for sk in stale_keys:
                del entries[sk]
            entries[cache_key] = entry
            cache_dirty = True

        if entry.get("chunker") == "docling_hybrid":
            used_docling = True
        vecs = entry.get("vectors")
        if vecs:
            used_vectors = True
        for idx, ch in enumerate(entry.get("chunks", [])):
            all_records.append(
                {
                    "title": entry["title"],
                    "rel": entry["rel"],
                    "chunker": entry.get("chunker", "markdown_fallback"),
                    "heading": ch.get("headings", ""),
                    "text": ch.get("text", ""),
                    "pages": ch.get("pages", []),
                    "vec": vecs[idx] if isinstance(vecs, list) and idx < len(vecs) else None,
                }
            )

    if cache_dirty:
        _save_cache(cfg, cache)

    if not clean_q:
        # Empty query: return one representative snippet per document (datasheets first)
        seen: set[str] = set()
        results: list[DatasheetSearchResult] = []
        for rec in sorted(
            all_records,
            key=lambda r: (0 if "equipment_datasheets" in r["rel"] else 1, r["rel"]),
        ):
            if rec["rel"] in seen:
                continue
            seen.add(rec["rel"])
            snippet = rec["text"].replace("\n", " ").strip()[:200]
            results.append(
                DatasheetSearchResult(
                    source="docling_bge_m3" if used_docling or used_vectors else "local",
                    title=rec["title"],
                    path_or_url=rec["rel"],
                    snippet=snippet or rec["title"],
                    score=1.0 if rec["chunker"] == "docling_hybrid" else 0.5,
                )
            )
        backend = "docling_bge_m3" if used_docling or used_vectors else "local"
        return DatasheetSearchResponse(query=clean_q, backend=backend, results=results[:limit])

    # 3. Hybrid Reciprocal Rank Fusion (Lexical + bge-m3 Cosine)
    terms = [t for t in re.split(r"[\s,;:/()]+", clean_q.lower()) if len(t) >= 2]
    lex_scores = [_lexical_score(terms, r["title"], r["heading"], r["text"]) for r in all_records]

    q_vec_norm: np.ndarray | None = None
    if used_vectors:
        q_vecs = await _embed_texts(cfg, [clean_q])
        if q_vecs:
            q_vec_norm = _cosine_normalize(q_vecs[0])

    vec_scores: list[float | None] = []
    for r in all_records:
        if q_vec_norm is not None and r["vec"] is not None:
            r_norm = _cosine_normalize(r["vec"])
            vec_scores.append(float(np.dot(q_vec_norm, r_norm)) if r_norm is not None else None)
        else:
            vec_scores.append(None)

    lex_ranked = sorted(
        (i for i, s in enumerate(lex_scores) if s > 0),
        key=lambda i: lex_scores[i],
        reverse=True,
    )
    lex_rank_map = {idx: rank + 1 for rank, idx in enumerate(lex_ranked)}

    vec_ranked = sorted(
        (i for i, s in enumerate(vec_scores) if s is not None),
        key=lambda i: vec_scores[i] or -1.0,
        reverse=True,
    )
    vec_rank_map = {idx: rank + 1 for rank, idx in enumerate(vec_ranked)}

    rrf_scores: dict[int, float] = {}
    candidate_indices = set(lex_rank_map.keys()) | set(vec_rank_map.keys())
    for i in candidate_indices:
        score = 0.0
        if i in lex_rank_map:
            score += 1.0 / (_RRF_K + lex_rank_map[i])
        if i in vec_rank_map:
            score += 1.0 / (_RRF_K + vec_rank_map[i])
        rrf_scores[i] = score

    # Keep highest-scoring chunk per file first, then extra relevant chunks
    ordered = sorted(rrf_scores.keys(), key=lambda i: rrf_scores[i], reverse=True)
    backend_val = "docling_bge_m3" if (used_docling or q_vec_norm is not None) else "local"
    results = []
    seen_files: set[str] = set()
    for i in ordered:
        rec = all_records[i]
        if rec["rel"] in seen_files and len(results) >= 6:
            continue
        seen_files.add(rec["rel"])
        raw_snippet = rec["text"].replace("\n", " ").strip()
        prefix = f"[{rec['heading']}] " if rec["heading"] and rec["heading"] != rec["title"] else ""
        results.append(
            DatasheetSearchResult(
                source=backend_val,
                title=rec["title"],
                path_or_url=rec["rel"],
                snippet=(prefix + raw_snippet)[:240],
                score=round(rrf_scores[i], 5),
            )
        )
        if len(results) >= limit:
            break

    return DatasheetSearchResponse(query=clean_q, backend=backend_val, results=results)
