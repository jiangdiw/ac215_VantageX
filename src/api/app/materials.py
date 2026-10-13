"""Personal index: the user's own material (PDFs, notes) -> text -> chunks -> vectors, with provenance.

Each chunk keeps where it came from (material id, title, page) and a permission flag:
  publishable    may be stated in drafts
  internal       informs analysis only; never sent to the drafting model
"""
from __future__ import annotations

import io
import re
import uuid
from typing import Any, Literal

from .embedder import collection_name
from .schemas import MaterialChunk

Permission = Literal["publishable", "internal"]

CHUNK_CHARS = 600
OVERLAP_CHARS = 100


def pdf_pages(data: bytes) -> list[str]:
    """Text per page (pypdf; scanned PDFs without a text layer yield empty pages)."""
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]


def _windows(text: str, size: int, overlap: int) -> list[str]:
    """Fixed-size windows on word boundaries; consecutive windows share about `overlap` characters."""
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            end = cut if cut != -1 else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        nxt = max(end - overlap, start + 1)
        space = text.find(" ", nxt, end)
        start = space + 1 if space != -1 else nxt
    return out


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Pack whole paragraphs into chunks of at most `size` characters; split longer paragraphs into
    overlapping windows. Whitespace is normalised."""
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > size:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_windows(para, size, overlap))
        elif current and len(current) + 1 + len(para) > size:
            chunks.append(current)
            current = para
        else:
            current = f"{current} {para}".strip()
    if current:
        chunks.append(current)
    return chunks


class PersonalIndex:
    def __init__(self, client: Any, embedder: Any, model_name: str):
        self.embedder = embedder
        self.collection = client.get_or_create_collection(
            collection_name(model_name, base="personal"), metadata={"hnsw:space": "cosine"}
        )

    def add(self, user_id: str, title: str, pages: list[str], permission: Permission, source: str) -> tuple[str, int]:
        """Chunk and index one material; returns (material_id, number of chunks)."""
        material_id = uuid.uuid4().hex[:12]
        ids, docs, metas = [], [], []
        for page_no, page in enumerate(pages, start=1):
            for i, chunk in enumerate(chunk_text(page)):
                ids.append(f"{material_id}:{page_no}:{i}")
                docs.append(chunk)
                metas.append({"user_id": user_id, "material_id": material_id, "title": title, "source": source,
                              "page": page_no, "chunk_index": i, "permission": permission})
        if ids:
            self.collection.upsert(ids=ids, documents=docs, metadatas=metas, embeddings=self.embedder.embed_documents(docs))
        return material_id, len(ids)

    def list(self, user_id: str) -> list[dict]:
        got = self.collection.get(where={"user_id": user_id}, include=["metadatas"])
        seen: dict[str, dict] = {}
        for m in got["metadatas"]:
            entry = seen.setdefault(m["material_id"], {"material_id": m["material_id"], "title": m["title"],
                                                       "permission": m["permission"], "source": m["source"], "chunks": 0})
            entry["chunks"] += 1
        return list(seen.values())

    def search(self, user_id: str, query: str, k: int, material_ids: list[str] | None = None,
               publishable_only: bool = True) -> list[MaterialChunk]:
        if k <= 0:
            return []
        conds: list[dict] = [{"user_id": user_id}]
        if publishable_only:
            conds.append({"permission": "publishable"})
        if material_ids:
            conds.append({"material_id": {"$in": material_ids}})
        where = conds[0] if len(conds) == 1 else {"$and": conds}
        if not self.collection.get(where=where, limit=1)["ids"]:
            return []
        vec = self.embedder.embed_queries([query])[0]
        res = self.collection.query(query_embeddings=[vec], n_results=k, where=where,
                                    include=["documents", "metadatas", "distances"])
        return [
            MaterialChunk(chunk_id=cid, material_id=m["material_id"], title=m["title"], page=m["page"],
                          text=doc, similarity=round(1.0 - dist, 4), permission=m["permission"])
            for cid, doc, m, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]
