#!/usr/bin/env python3
"""Fetch public Blogger posts via Google Blogger API v3 into ai/knowledge/blogger.json."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BLOGGER_API_BASE = "https://www.googleapis.com/blogger/v3"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_PATH = ROOT / "ai" / "knowledge" / "blogger.json"
REQUEST_TIMEOUT_SECONDS = 30
MAX_CHUNK_CHARS = 1200


class _HTMLTextExtractor(HTMLParser):
    """Convert Blogger post HTML into readable plain text with paragraph breaks."""

    _BLOCK_TAGS = {
        "p", "div", "br", "li", "ul", "ol", "blockquote", "pre",
        "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article",
    }
    _SKIP_TAGS = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if lower == "li":
            self._parts.append("\n- ")
        elif lower in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if not self._skip_depth and lower in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if not self._skip_depth:
            self._parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        if not self._skip_depth:
            self._parts.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        collapsed = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", collapsed).strip()


def html_to_text(raw_html: str) -> str:
    """Strip HTML tags and normalize whitespace from a Blogger post body."""
    if not raw_html:
        return ""
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def chunk_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split long article text into paragraph-aligned chunks for embedding."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append("\n\n".join(current))
                current = []
                current_len = 0
            words = para.split()
            buf: list[str] = []
            buf_len = 0
            for word in words:
                added = len(word) + (1 if buf else 0)
                if buf and buf_len + added > max_chars:
                    chunks.append(" ".join(buf))
                    buf = [word]
                    buf_len = len(word)
                else:
                    buf.append(word)
                    buf_len += added
            if buf:
                chunks.append(" ".join(buf))
            continue

        added = len(para) + (2 if current else 0)
        if current and current_len + added > max_chars:
            chunks.append("\n\n".join(current))
            current = [para]
            current_len = len(para)
        else:
            current.append(para)
            current_len += added

    if current:
        chunks.append("\n\n".join(current))
    return chunks


def _api_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    """Perform a GET request against the Google Blogger API v3."""
    query = urlencode({k: v for k, v in params.items() if v is not None and v != ""})
    url = f"{BLOGGER_API_BASE}{path}?{query}"
    request = Request(url, headers={"User-Agent": "myportfolio-src-blogger-indexer"})
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Blogger API request failed ({exc.code} {exc.reason}): {body}"
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"Blogger API connection failed: {exc.reason}") from exc


def resolve_blog_id(api_key: str, blog_id: str | None, blog_url: str | None) -> str:
    """Return a Blogger blog ID directly or resolve it from a blog URL."""
    if blog_id and blog_id.strip():
        return blog_id.strip()
    if blog_url and blog_url.strip():
        data = _api_get("/blogs/byurl", {"url": blog_url.strip(), "key": api_key})
        resolved = str(data.get("id") or "").strip()
        if not resolved:
            raise RuntimeError(f"Could not resolve Blogger blog ID for URL: {blog_url}")
        return resolved
    raise ValueError("Either BLOGGER_BLOG_ID or BLOGGER_BLOG_URL must be provided.")


def fetch_blogger_posts(api_key: str, blog_id: str) -> list[dict[str, Any]]:
    """Fetch all live public posts from a Blogger blog using pagination."""
    posts: list[dict[str, Any]] = []
    page_token: str | None = None

    while True:
        params: dict[str, Any] = {
            "key": api_key,
            "status": "live",
            "maxResults": 50,
            "fetchBodies": "true",
            "fetchImages": "false",
        }
        if page_token:
            params["pageToken"] = page_token

        data = _api_get(f"/blogs/{blog_id}/posts", params)
        batch = data.get("items") or []
        posts.extend(batch)
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return posts


def normalize_blogger_posts(
    posts: list[dict[str, Any]],
    max_chunk_chars: int = MAX_CHUNK_CHARS,
) -> list[dict[str, Any]]:
    """Convert raw Blogger posts into chunked chatbot knowledge documents."""
    docs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for post in posts:
        post_id = str(post.get("id") or "").strip()
        title = (post.get("title") or "Untitled Article").strip()
        url = (post.get("url") or "").strip()
        published = str(post.get("published") or "")[:10]
        updated = str(post.get("updated") or "")[:10]
        labels = [str(lbl).strip() for lbl in (post.get("labels") or []) if str(lbl).strip()]

        body_text = html_to_text(post.get("content") or "")
        if not body_text:
            body_text = title

        chunks = chunk_text(body_text, max_chars=max_chunk_chars)
        total = len(chunks)

        meta_parts = ["Blog article"]
        if published:
            meta_parts.append(f"Published: {published}")
        if updated and updated != published:
            meta_parts.append(f"Updated: {updated}")
        meta_line = " | ".join(meta_parts)

        keywords = ["blog", "article", *labels]
        dedup_keywords = list(dict.fromkeys(keywords))

        base_id = f"blogger-{post_id}" if post_id else f"blogger-{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')}"

        for idx, chunk in enumerate(chunks, start=1):
            doc_id = base_id if total == 1 else f"{base_id}-part-{idx}"
            if doc_id in seen_ids:
                suffix = len(seen_ids) + 1
                doc_id = f"{doc_id}-{suffix}"
            seen_ids.add(doc_id)

            doc_title = title if total == 1 else f"{title} (Part {idx}/{total})"
            docs.append(
                {
                    "id": doc_id,
                    "category": "blogger",
                    "title": doc_title,
                    "text": f"{meta_line}\n{chunk}",
                    "keywords": dedup_keywords,
                    "url": url,
                }
            )

    return docs


def load_dotenv_if_present(env_path: Path) -> None:
    """Populate os.environ from a .env file without overriding existing env vars."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def save_documents(path: Path, docs: list[dict[str, Any]]) -> bool:
    """Write knowledge documents deterministically; return True if file content changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new_content = json.dumps(docs, indent=2, ensure_ascii=False) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == new_content:
        return False
    path.write_text(new_content, encoding="utf-8")
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Index public Google Blogger articles into ai/knowledge/blogger.json."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Output JSON path (default: ai/knowledge/blogger.json).",
    )
    parser.add_argument(
        "--blog-id",
        default=os.getenv("BLOGGER_BLOG_ID"),
        help="Blogger blog ID (default: env BLOGGER_BLOG_ID).",
    )
    parser.add_argument(
        "--blog-url",
        default=os.getenv("BLOGGER_BLOG_URL"),
        help="Blogger blog URL used to resolve blog ID if --blog-id is unset.",
    )
    parser.add_argument(
        "--max-chunk-chars",
        type=int,
        default=MAX_CHUNK_CHARS,
        help=f"Maximum characters per article chunk (default: {MAX_CHUNK_CHARS}).",
    )
    parser.add_argument(
        "--allow-missing-auth",
        action="store_true",
        help="Warn and keep/create empty blogger.json if Blogger API config is missing.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and normalize posts without writing the output file.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the Blogger article indexing pipeline."""
    load_dotenv_if_present(ROOT / ".env")
    args = parse_args(argv)
    api_key = (os.getenv("BLOGGER_API_KEY") or "").strip()
    blog_id_arg = (args.blog_id or "").strip()
    blog_url_arg = (args.blog_url or "").strip()

    if not api_key or (not blog_id_arg and not blog_url_arg):
        message = (
            "Blogger API configuration missing. Set BLOGGER_API_KEY and either "
            "BLOGGER_BLOG_ID or BLOGGER_BLOG_URL in environment variables / GitHub Secrets."
        )
        if args.allow_missing_auth:
            print(f"::warning::{message} Skipping Blogger fetch.", file=sys.stderr)
            if not args.dry_run and not args.output.exists():
                save_documents(args.output, [])
            return 0
        print(f"Error: {message}", file=sys.stderr)
        return 1

    blog_id = resolve_blog_id(api_key, blog_id_arg, blog_url_arg)
    print(f"Fetching public Blogger posts for blog ID '{blog_id}'...")
    posts = fetch_blogger_posts(api_key, blog_id)
    docs = normalize_blogger_posts(posts, max_chunk_chars=args.max_chunk_chars)
    print(f"Fetched {len(posts)} Blogger post(s) -> {len(docs)} knowledge chunk(s).")

    if args.dry_run:
        print("Dry run enabled; no files were modified.")
        return 0

    changed = save_documents(args.output, docs)
    state = "Updated" if changed else "Unchanged"
    print(f"{state} {args.output} ({len(docs)} documents).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
