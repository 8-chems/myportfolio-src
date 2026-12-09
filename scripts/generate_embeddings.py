#!/usr/bin/env python3
"""Generate static embeddings for the portfolio chatbot knowledge base.

Reads every ai/knowledge/*.json (a list of documents, or {"documents": [...]}),
each with: id, category, title, text, keywords, url.
Writes ai/embeddings/vectors.json.

Incremental: documents whose content did not change keep their stored vector, so
re-running (e.g. from a weekly CI job) embeds only new/edited documents and leaves
the file byte-identical when nothing changed (=> no commit).

Backends
--------
local    sentence-transformers. The SAME model runs in the browser through
         Transformers.js, so visitors need no API key.  (default, used in CI)
gateway  OpenAI-compatible /embeddings endpoint configured in .env
         (CUSTOM_LLM_BASE_URL / CUSTOM_LLM_API_KEY / CUSTOM_EMBED_MODEL).
         The browser cannot query these vectors without exposing the key.

    python scripts/generate_embeddings.py                      # local, default model
    python scripts/generate_embeddings.py --model intfloat/multilingual-e5-small
    EMBED_MODEL=BAAI/bge-small-en-v1.5 python scripts/generate_embeddings.py
"""
import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT / "ai" / "knowledge"
OUT_DIR = ROOT / "ai" / "embeddings"
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# sentence-transformers model -> Transformers.js (browser) model id
BROWSER_MODEL = {
    "sentence-transformers/all-MiniLM-L6-v2": "Xenova/all-MiniLM-L6-v2",
    "BAAI/bge-small-en-v1.5": "Xenova/bge-small-en-v1.5",
    "intfloat/multilingual-e5-small": "Xenova/multilingual-e5-small",
}


def load_documents():
    docs = []
    for path in sorted(KNOWLEDGE_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data["documents"] if isinstance(data, dict) else data
        for d in items:
            d.setdefault("category", path.stem)
            d.setdefault("keywords", [])
            d.setdefault("url", "")
            for k in ("id", "title", "text"):
                if not d.get(k):
                    sys.exit(f"{path.name}: document missing '{k}': {d}")
            docs.append(d)
    ids = [d["id"] for d in docs]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        sys.exit(f"Duplicate document ids: {sorted(dupes)}")
    if not docs:
        sys.exit(f"No documents found in {KNOWLEDGE_DIR}")
    return docs


def doc_text(d):
    """Text that gets embedded: title + keywords + body."""
    return f'{d["title"]}\n{", ".join(d["keywords"])}\n{d["text"]}'.strip()


def doc_hash(d):
    return hashlib.sha256(json.dumps(
        [d["category"], d["title"], d["text"], d["keywords"], d["url"]],
        ensure_ascii=False).encode()).hexdigest()[:16]


def normalize(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 5) for x in v]


def embed_local(texts, model_name):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        sys.exit("pip install sentence-transformers")
    if "e5" in model_name:  # e5 models require a prefix on documents
        texts = [f"passage: {t}" for t in texts]
    model = SentenceTransformer(model_name)
    vecs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [[round(float(x), 5) for x in v] for v in vecs]


def embed_gateway(texts):
    import requests
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    base = (os.getenv("CUSTOM_LLM_BASE_URL") or "").rstrip("/")
    key = os.getenv("CUSTOM_LLM_API_KEY")
    model = os.getenv("CUSTOM_EMBED_MODEL")
    if not base or not key or not model:
        sys.exit("Set CUSTOM_LLM_BASE_URL, CUSTOM_LLM_API_KEY and CUSTOM_EMBED_MODEL in .env.")
    out = []
    for i in range(0, len(texts), 16):
        r = requests.post(f"{base}/embeddings", headers={"Authorization": f"Bearer {key}"},
                          json={"model": model, "input": texts[i:i + 16]}, timeout=120)
        r.raise_for_status()
        data = sorted(r.json()["data"], key=lambda x: x["index"])
        out += [normalize(x["embedding"]) for x in data]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["local", "gateway"], default="local")
    ap.add_argument("--model", default=os.getenv("EMBED_MODEL") or DEFAULT_MODEL)
    args = ap.parse_args()

    docs = load_documents()
    for d in docs:
        d["hash"] = doc_hash(d)
    print(f"{len(docs)} documents from {KNOWLEDGE_DIR}")

    out = OUT_DIR / "vectors.json"
    old_text, old_items = None, {}
    if out.exists():
        old_text = out.read_text(encoding="utf-8")
        try:
            old = json.loads(old_text)
            if old.get("model") == args.model and old.get("backend") == args.backend:
                old_items = {i["id"]: i for i in old.get("items", [])}
        except json.JSONDecodeError:
            pass

    todo = [d for d in docs if old_items.get(d["id"], {}).get("hash") != d["hash"]]
    print(f"{len(todo)} new/changed document(s) to embed, {len(docs) - len(todo)} reused")
    texts = [doc_text(d) for d in todo]
    if not todo:
        new_vecs = {}
    else:
        vecs = embed_local(texts, args.model) if args.backend == "local" else embed_gateway(texts)
        new_vecs = dict(zip((d["id"] for d in todo), vecs))

    items = []
    for d in docs:
        vec = new_vecs[d["id"]] if d["id"] in new_vecs else old_items[d["id"]]["vector"]
        items.append({"id": d["id"], "category": d["category"], "title": d["title"], "text": d["text"],
                      "keywords": d["keywords"], "url": d["url"], "hash": d["hash"], "vector": vec})

    local = args.backend == "local"
    payload = {
        "backend": args.backend,
        "model": args.model,
        "browser_model": BROWSER_MODEL.get(args.model) if local else None,
        "query_prefix": "query: " if local and "e5" in args.model else "",
        "dim": len(items[0]["vector"]),
        "normalized": True,
        "items": items,
    }
    if local and not payload["browser_model"]:
        print(f"warning: no known Transformers.js build for {args.model}; "
              "browser query embedding needs a compatible ONNX export.")
    new_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if new_text == old_text:
        print("vectors.json unchanged.")
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(new_text, encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB, dim={payload['dim']})")


if __name__ == "__main__":
    main()
