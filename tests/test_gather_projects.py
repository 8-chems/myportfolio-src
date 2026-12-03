"""Unit tests and schema validation for scripts/gather_projects.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import gather_projects as gp  # noqa: E402

REQUIRED_FIELDS = {
    "title",
    "institute",
    "year",
    "date",
    "lastUpdated",
    "description",
    "detailedDescription",
    "category",
    "type",
    "status",
    "tags",
    "link",
}


class GatherProjectsTests(unittest.TestCase):
    """Tests for normalization, pagination, merging, and schema integrity."""

    def test_normalize_github_repo(self) -> None:
        repo = {
            "name": "kafka_rating_streaming",
            "html_url": "https://github.com/8-chems/kafka_rating_streaming",
            "description": "Real-time rating streaming pipeline",
            "language": "Python",
            "topics": ["kafka", "data-streaming"],
            "stargazers_count": 3,
            "forks_count": 1,
            "created_at": "2025-12-22T10:15:00Z",
            "pushed_at": "2026-01-05T08:00:00Z",
        }
        item = gp.normalize_github_repo(repo)
        self.assertEqual(REQUIRED_FIELDS, set(item.keys()))
        self.assertEqual(item["title"], "Kafka Rating Streaming")
        self.assertEqual(item["institute"], "GitHub")
        self.assertEqual(item["category"], "GitHub")
        self.assertEqual(item["type"], "Development")
        self.assertEqual(item["year"], "2025")
        self.assertEqual(item["date"], "2025-12-22")
        self.assertEqual(item["lastUpdated"], "2026-01-05")
        self.assertIn("Python", item["tags"])
        self.assertIn("Kafka", item["tags"])
        self.assertIn("- Stars: 3", item["detailedDescription"])

    def test_normalize_kaggle_kernel_missing_date(self) -> None:
        kernel = SimpleNamespace(
            ref="bchems/codetest",
            title="CodeTest",
            language="Python",
            kernelType="Notebook",
            totalViews=42,
            totalVotes=5,
            lastRunTime=None,
        )
        item = gp.normalize_kaggle_kernel(kernel, fallback_user="bchems")
        self.assertEqual(REQUIRED_FIELDS, set(item.keys()))
        self.assertEqual(item["institute"], "Kaggle")
        self.assertEqual(item["category"], "Kaggle")
        self.assertEqual(item["type"], "Data Science")
        self.assertEqual(item["year"], "N/A")
        self.assertEqual(item["date"], "N/A")
        self.assertEqual(item["lastUpdated"], "N/A")
        self.assertEqual(item["link"], "https://www.kaggle.com/code/bchems/codetest")
        self.assertIn("- Total Views: 42", item["detailedDescription"])

    def test_normalize_kaggle_kernel_with_date(self) -> None:
        kernel = SimpleNamespace(
            ref="bchems/recsys-demo",
            title="RecSys Demo",
            language="Python",
            kernelType="Notebook",
            totalViews=10,
            totalVotes=2,
            lastRunTime="2026-02-14T12:30:00Z",
        )
        item = gp.normalize_kaggle_kernel(kernel, fallback_user="bchems")
        self.assertEqual(item["year"], "2026")
        self.assertEqual(item["date"], "2026-02-14")
        self.assertEqual(item["lastUpdated"], "2026-02-14")

    @patch("gather_projects.urlopen")
    def test_fetch_github_repos_pagination_and_forks(self, mock_urlopen: MagicMock) -> None:
        page1_data = [
            {"name": f"repo-{i}", "private": False, "fork": i % 2 == 0}
            for i in range(100)
        ]
        page2_data = [
            {"name": "repo-last", "private": False, "fork": False},
            {"name": "repo-secret", "private": True, "fork": False},
        ]

        resp1 = MagicMock()
        resp1.__enter__.return_value = resp1
        resp1.read.return_value = json.dumps(page1_data).encode("utf-8")

        resp2 = MagicMock()
        resp2.__enter__.return_value = resp2
        resp2.read.return_value = json.dumps(page2_data).encode("utf-8")

        mock_urlopen.side_effect = [resp1, resp2]

        repos = gp.fetch_github_repos("8-chems", token="tok", exclude_forks=True)
        self.assertEqual(len(repos), 51)
        self.assertTrue(all(not r["fork"] and not r["private"] for r in repos))

    def test_merge_projects_preserves_curated_and_manual_entries(self) -> None:
        existing = [
            {
                "title": "Supervised Thesis",
                "institute": "ESTIN",
                "year": "2024-2025",
                "date": "2024-09-01",
                "lastUpdated": "2025-01-01",
                "description": "Manual entry",
                "detailedDescription": "# Thesis",
                "category": "Supervision",
                "type": "Research Collaboration",
                "status": "Done",
                "tags": ["LLMs"],
                "link": "",
            },
            {
                "title": "Image Analyzer",
                "institute": "GitHub",
                "year": "2025",
                "date": "2025-06-02",
                "lastUpdated": "2025-06-27",
                "description": "Curated summary",
                "detailedDescription": "Old stats",
                "category": "GitHub",
                "type": "Development",
                "status": "Done",
                "tags": ["Vue", "Machine Learning"],
                "link": "https://github.com/8-chems/ImageAnalyzer",
            },
        ]
        fetched = [
            {
                "title": "Image Analyzer",
                "institute": "GitHub",
                "year": "2025",
                "date": "2025-06-02",
                "lastUpdated": "2026-03-01",
                "description": "Generic description",
                "detailedDescription": "New stats",
                "category": "GitHub",
                "type": "Development",
                "status": "Done",
                "tags": ["Vue"],
                "link": "https://github.com/8-chems/ImageAnalyzer/",
            },
            {
                "title": "New Repo",
                "institute": "GitHub",
                "year": "2026",
                "date": "2026-03-10",
                "lastUpdated": "2026-03-10",
                "description": "Brand new",
                "detailedDescription": "Brand new stats",
                "category": "GitHub",
                "type": "Development",
                "status": "Done",
                "tags": ["Python"],
                "link": "https://github.com/8-chems/new-repo",
            },
        ]

        merged = gp.merge_projects(existing, fetched, {"GitHub"}, overwrite=False)
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[0]["category"], "Supervision")
        self.assertEqual(merged[1]["description"], "Curated summary")
        self.assertEqual(merged[1]["tags"], ["Vue", "Machine Learning"])
        self.assertEqual(merged[1]["lastUpdated"], "2026-03-01")
        self.assertEqual(merged[1]["detailedDescription"], "New stats")
        self.assertEqual(merged[2]["title"], "New Repo")

    def test_existing_projects_json_schema(self) -> None:
        projects_path = Path(__file__).resolve().parent.parent / "data" / "projects.json"
        if not projects_path.is_file():
            self.skipTest("data/projects.json not present")
        with projects_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)
        for index, entry in enumerate(data):
            missing = REQUIRED_FIELDS - set(entry.keys())
            self.assertEqual(missing, set(), f"Entry {index} missing keys: {missing}")
            self.assertIsInstance(entry["tags"], list)

    def test_cli_dry_run_skips_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "projects.json"
            with patch("gather_projects.fetch_github_repos", return_value=[]):
                exit_code = gp.main(
                    [
                        "--github-only",
                        "--output",
                        str(out_path),
                        "--dry-run",
                    ]
                )
            self.assertEqual(exit_code, 0)
            self.assertFalse(out_path.exists())

    def test_missing_kaggle_credentials_behavior(self) -> None:
        with patch.dict("os.environ", {"KAGGLE_USERNAME": "", "KAGGLE_KEY": "", "KAGGLE_API_TOKEN": ""}, clear=False):
            with patch("gather_projects.Path.is_file", return_value=False):
                self.assertFalse(gp.has_kaggle_credentials())
                self.assertEqual(gp.main(["--kaggle-only"]), 1)
                with tempfile.TemporaryDirectory() as tmpdir:
                    out_path = Path(tmpdir) / "projects.json"
                    self.assertEqual(
                        gp.main(
                            [
                                "--kaggle-only",
                                "--allow-missing-kaggle-auth",
                                "--output",
                                str(out_path),
                                "--dry-run",
                            ]
                        ),
                        0,
                    )

    def test_prepare_kaggle_env_normalizes_empty_and_kgat_in_key(self) -> None:
        import os

        with patch.dict(
            "os.environ",
            {
                "KAGGLE_USERNAME": " bchems ",
                "KAGGLE_KEY": "KGAT_example_token_123",
                "KAGGLE_API_TOKEN": "",
            },
            clear=False,
        ):
            mode = gp.prepare_kaggle_env()
            self.assertEqual(mode, "KAGGLE_API_TOKEN")
            self.assertEqual(os.environ.get("KAGGLE_API_TOKEN"), "KGAT_example_token_123")
            self.assertNotIn("KAGGLE_KEY", os.environ)

        with patch.dict(
            "os.environ",
            {
                "KAGGLE_USERNAME": "bchems",
                "KAGGLE_KEY": '{"username":"bchems","key":"abc123"}',
                "KAGGLE_API_TOKEN": "",
            },
            clear=False,
        ):
            mode = gp.prepare_kaggle_env()
            self.assertEqual(mode, "KAGGLE_USERNAME+KAGGLE_KEY")
            self.assertEqual(os.environ.get("KAGGLE_KEY"), "abc123")
            self.assertNotIn("KAGGLE_API_TOKEN", os.environ)

    def test_overwrite_replaces_only_fetched_categories(self) -> None:
        existing = [
            {"title": "Manual", "category": "Supervision", "link": ""},
            {"title": "Old GH", "category": "GitHub", "link": "https://github.com/8-chems/old"},
            {"title": "Old KG", "category": "Kaggle", "link": "https://www.kaggle.com/code/bchems/old"},
        ]
        fetched = [
            {"title": "New GH", "category": "GitHub", "link": "https://github.com/8-chems/new"},
        ]
        merged = gp.merge_projects(existing, fetched, {"GitHub"}, overwrite=True)
        self.assertEqual(len(merged), 3)
        categories_titles = [(p["category"], p["title"]) for p in merged]
        self.assertIn(("Supervision", "Manual"), categories_titles)
        self.assertIn(("Kaggle", "Old KG"), categories_titles)
        self.assertIn(("GitHub", "New GH"), categories_titles)
        self.assertNotIn(("GitHub", "Old GH"), categories_titles)


if __name__ == "__main__":
    unittest.main()
