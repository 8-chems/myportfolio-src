"""Unit tests for Blogger indexing, portfolio knowledge building, and incremental embeddings."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_knowledge as bk  # noqa: E402
import gather_blogger as gb  # noqa: E402
import generate_embeddings as ge  # noqa: E402


class ChatbotPipelineTests(unittest.TestCase):
    """Tests for scripts/gather_blogger.py, build_knowledge.py, and generate_embeddings.py."""

    def test_html_to_text_strips_tags_and_scripts(self) -> None:
        raw = (
            "<style>.x{color:red}</style>"
            "<h2>Intro</h2><p>Hello &amp; welcome to <b>AI</b>.</p>"
            "<ul><li>Item one</li><li>Item two</li></ul>"
            "<script>alert(1)</script>"
        )
        cleaned = gb.html_to_text(raw)
        self.assertNotIn("alert", cleaned)
        self.assertNotIn("color:red", cleaned)
        self.assertIn("Hello & welcome to AI.", cleaned)
        self.assertIn("- Item one", cleaned)
        self.assertIn("- Item two", cleaned)

    def test_normalize_blogger_posts_chunks_long_articles(self) -> None:
        long_body = "<p>" + ("Paragraph one about recommender systems. " * 20) + "</p>"
        long_body += "<p>" + ("Paragraph two about knowledge graphs. " * 20) + "</p>"
        posts = [
            {
                "id": "12345",
                "title": "Deep Dive into RecSys",
                "url": "https://example.blogspot.com/2026/01/recsys.html",
                "published": "2026-01-15T10:00:00Z",
                "updated": "2026-01-20T12:00:00Z",
                "labels": ["RecSys", "AI"],
                "content": long_body,
            }
        ]
        docs = gb.normalize_blogger_posts(posts, max_chunk_chars=500)
        self.assertGreater(len(docs), 1)
        self.assertTrue(all(d["category"] == "blogger" for d in docs))
        self.assertEqual(docs[0]["id"], "blogger-12345-part-1")
        self.assertIn("(Part 1/", docs[0]["title"])
        self.assertIn("RecSys", docs[0]["keywords"])
        self.assertEqual(docs[0]["url"], "https://example.blogspot.com/2026/01/recsys.html")

    @patch("gather_blogger.urlopen")
    def test_fetch_blogger_posts_and_resolve_url(self, mock_urlopen: MagicMock) -> None:
        byurl_resp = MagicMock()
        byurl_resp.__enter__.return_value = byurl_resp
        byurl_resp.read.return_value = json.dumps({"id": "999"}).encode("utf-8")

        page1_resp = MagicMock()
        page1_resp.__enter__.return_value = page1_resp
        page1_resp.read.return_value = json.dumps(
            {"items": [{"id": "1", "title": "Post 1"}], "nextPageToken": "tok2"}
        ).encode("utf-8")

        page2_resp = MagicMock()
        page2_resp.__enter__.return_value = page2_resp
        page2_resp.read.return_value = json.dumps(
            {"items": [{"id": "2", "title": "Post 2"}]}
        ).encode("utf-8")

        mock_urlopen.side_effect = [byurl_resp, page1_resp, page2_resp]

        blog_id = gb.resolve_blog_id("api-key", None, "https://example.blogspot.com")
        self.assertEqual(blog_id, "999")
        posts = gb.fetch_blogger_posts("api-key", blog_id)
        self.assertEqual([p["id"] for p in posts], ["1", "2"])

    def test_blogger_missing_auth_behavior(self) -> None:
        with patch("gather_blogger.load_dotenv_if_present"), patch.dict(
            "os.environ", {"BLOGGER_API_KEY": "", "BLOGGER_BLOG_ID": "", "BLOGGER_BLOG_URL": ""}, clear=False
        ):
            self.assertEqual(gb.main([]), 1)
            with tempfile.TemporaryDirectory() as tmpdir:
                out = Path(tmpdir) / "blogger.json"
                self.assertEqual(
                    gb.main(["--allow-missing-auth", "--output", str(out)]),
                    0,
                )
                self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [])

    def test_build_knowledge_from_real_data_has_valid_unique_docs(self) -> None:
        data_dir = Path(__file__).resolve().parent.parent / "data"
        with tempfile.TemporaryDirectory() as tmpdir:
            kb_dir = Path(tmpdir)
            counts = bk.build_all(data_dir, kb_dir)
            self.assertGreater(sum(counts.values()), 0)

            seen_ids: set[str] = set()
            for path in kb_dir.glob("*.json"):
                docs = json.loads(path.read_text(encoding="utf-8"))
                for doc in docs:
                    for key in ("id", "category", "title", "text", "keywords", "url"):
                        self.assertIn(key, doc)
                    self.assertTrue(doc["id"] and doc["title"] and doc["text"])
                    self.assertNotIn(doc["id"], seen_ids)
                    seen_ids.add(doc["id"])

    def test_generate_embeddings_incremental_and_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            kb_dir = tmp / "ai" / "knowledge"
            out_dir = tmp / "ai" / "embeddings"
            kb_dir.mkdir(parents=True)

            docs = [
                {
                    "id": "doc-1",
                    "category": "blogger",
                    "title": "First Article",
                    "text": "Content one",
                    "keywords": ["ai"],
                    "url": "https://example.com/1",
                },
                {
                    "id": "doc-2",
                    "category": "blogger",
                    "title": "Second Article",
                    "text": "Content two",
                    "keywords": ["ml"],
                    "url": "https://example.com/2",
                },
            ]
            (kb_dir / "blogger.json").write_text(json.dumps(docs), encoding="utf-8")

            calls: list[int] = []

            def fake_embed_local(texts: list[str], model_name: str) -> list[list[float]]:
                calls.append(len(texts))
                return [[0.5, 0.5] for _ in texts]

            with patch.object(ge, "KNOWLEDGE_DIR", kb_dir), patch.object(ge, "OUT_DIR", out_dir), patch.object(
                ge, "embed_local", side_effect=fake_embed_local
            ), patch.object(sys, "argv", ["generate_embeddings.py"]):
                # Run 1: embeds all 2 documents
                ge.main()
                self.assertEqual(calls, [2])
                vec_file = out_dir / "vectors.json"
                first_bytes = vec_file.read_bytes()

                # Run 2: nothing changed -> 0 embeddings computed, byte-identical
                ge.main()
                self.assertEqual(calls, [2])
                self.assertEqual(vec_file.read_bytes(), first_bytes)

                # Run 3: edit only doc-2 -> embeds only 1 document
                docs[1]["text"] = "Updated content two"
                (kb_dir / "blogger.json").write_text(json.dumps(docs), encoding="utf-8")
                ge.main()
                self.assertEqual(calls, [2, 1])


if __name__ == "__main__":
    unittest.main()
