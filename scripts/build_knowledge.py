#!/usr/bin/env python3
"""Convert portfolio data/*.json files into ai/knowledge/*.json documents."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT / "data"
DEFAULT_KNOWLEDGE_DIR = ROOT / "ai" / "knowledge"


def strip_html(raw: str) -> str:
    """Strip basic HTML tags from portfolio snippets and unescape entities."""
    if not raw:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"</p\s*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def slugify(text: str) -> str:
    """Create a lowercase ASCII slug for document IDs."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def make_unique_id(prefix: str, key_source: str, seen: set[str]) -> str:
    """Generate a deterministic, unique document ID across a category."""
    base = f"{prefix}-{slugify(key_source)[:60]}"
    candidate = base
    if candidate in seen:
        digest = hashlib.sha1(key_source.encode("utf-8")).hexdigest()[:6]
        candidate = f"{base}-{digest}"
    counter = 2
    while candidate in seen:
        candidate = f"{base}-{counter}"
        counter += 1
    seen.add(candidate)
    return candidate


def load_json(path: Path) -> Any:
    """Read a JSON file if it exists, otherwise return None."""
    if not path.is_file():
        return None
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_profile_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build profile documents from biography.json and info.json."""
    info = load_json(data_dir / "info.json") or {}
    bio = load_json(data_dir / "biography.json") or {}

    name = str(info.get("name") or "Chemseddine Berbague").strip()
    city = str(info.get("city") or "").strip()
    institution = str(info.get("institution") or "").strip()
    lab_name = str(info.get("labName") or "").strip()
    email = str(info.get("email") or "").strip()
    lab_url = str(info.get("labUrl") or "").strip()

    details: list[str] = [f"Name: {name}."]
    if lab_name or institution:
        affil = ", ".join(part for part in (lab_name, institution) if part and part != lab_name or part == lab_name and part)
        # Avoid repeating identical labName and institution
        affil_parts = list(dict.fromkeys(p for p in (lab_name, institution) if p))
        details.append(f"Affiliation: {', '.join(affil_parts)}.")
    if city:
        details.append(f"Location: {city}.")
    if email:
        details.append(f"Contact email: {email}.")

    bio_text = strip_html(str(bio.get("bioHtml") or ""))
    docs: list[dict[str, Any]] = [
        {
            "id": "profile-overview",
            "category": "profile",
            "title": f"{name} — Profile & Overview",
            "text": " ".join(details),
            "keywords": ["profile", "contact", name, lab_name, institution, city],
            "url": lab_url,
        }
    ]
    if bio_text:
        docs.append(
            {
                "id": "profile-biography",
                "category": "profile",
                "title": f"{name} — Biography",
                "text": bio_text,
                "keywords": ["biography", "PhD", "recommender systems", "developer", "data scientist"],
                "url": "",
            }
        )
    for doc in docs:
        doc["keywords"] = [k for k in dict.fromkeys(doc["keywords"]) if k]
    return docs


def build_experience_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build experience documents from experiencedata.json."""
    exp = load_json(data_dir / "experiencedata.json") or {}
    docs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for kind in ("academic", "professional"):
        kind_label = "Academic experience" if kind == "academic" else "Professional experience"
        for item in exp.get(kind, []):
            title = str(item.get("title") or "Experience").strip()
            year = str(item.get("year") or "").strip()
            content = strip_html(str(item.get("content") or ""))
            raw_html = str(item.get("content") or "")
            url_match = re.search(r"href=['\"]([^'\"]+)['\"]", raw_html)
            url = url_match.group(1) if url_match else ""

            raw_id = str(item.get("id") or title)
            doc_id = make_unique_id(f"exp-{kind}", raw_id, seen)
            text = f"{kind_label} ({year}): {title}. {content}".strip()
            docs.append(
                {
                    "id": doc_id,
                    "category": "experience",
                    "title": f"{title} ({year})" if year else title,
                    "text": text,
                    "keywords": [kind, title, year] if year else [kind, title],
                    "url": url,
                }
            )
    return docs


def build_skills_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build skill documents from hardskills.json."""
    skills_data = load_json(data_dir / "hardskills.json") or []
    docs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for cat in skills_data:
        cat_name = str(cat.get("category") or "Technical Skills").strip()
        groups = cat.get("groups") or []
        parts: list[str] = []
        keywords: list[str] = [cat_name]
        short_label = str(cat.get("shortLabel") or "").strip()
        if short_label:
            keywords.append(short_label)

        for grp in groups:
            grp_name = str(grp.get("name") or "").strip()
            grp_skills = [str(s).strip() for s in (grp.get("skills") or []) if str(s).strip()]
            if grp_name and grp_skills:
                parts.append(f"{grp_name}: {', '.join(grp_skills)}.")
            elif grp_skills:
                parts.append(f"{', '.join(grp_skills)}.")
            keywords.extend(grp_skills[:8])

        doc_id = make_unique_id("skill", str(cat.get("id") or cat_name), seen)
        docs.append(
            {
                "id": doc_id,
                "category": "skills",
                "title": f"Technical Skills — {cat_name}",
                "text": " ".join(parts) if parts else cat_name,
                "keywords": list(dict.fromkeys(keywords)),
                "url": "",
            }
        )
    return docs


def build_research_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build research documents from research.json and research_interests.json."""
    publications = load_json(data_dir / "research.json") or []
    interests = load_json(data_dir / "research_interests.json") or []
    docs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for pub in publications:
        title = str(pub.get("title") or "Publication").strip()
        authors = str(pub.get("authors") or "").strip()
        year = str(pub.get("year") or "").strip()
        journal = str(pub.get("journal") or "").strip()
        links = pub.get("links") or []
        url = ""
        for link in links:
            candidate = str(link.get("url") or "").strip()
            if candidate:
                url = candidate
                if "scholar.google" not in candidate:
                    break

        text = (
            f"Published research paper ({year}) in {journal}. "
            f"Title: {title}. Authors: {authors}"
        ).strip()
        doc_id = make_unique_id("pub", title, seen)
        docs.append(
            {
                "id": doc_id,
                "category": "research",
                "title": title,
                "text": text,
                "keywords": [k for k in ("publication", "research", journal, year) if k],
                "url": url,
            }
        )

    for area in interests:
        title = str(area.get("title") or "Research Area").strip()
        badge = str(area.get("badge") or "").strip()
        summary = str(area.get("summary") or "").strip()
        topics = [str(t).strip() for t in (area.get("topics") or []) if str(t).strip()]
        apps = [str(a).strip() for a in (area.get("applications") or []) if str(a).strip()]
        methods = [str(m).strip() for m in (area.get("methods") or []) if str(m).strip()]

        pieces = [p for p in (f"Research area ({badge}): {summary}" if badge else summary, *topics) if p]
        if apps:
            pieces.append(f"Applications: {', '.join(apps)}.")
        if methods:
            pieces.append(f"Methods: {', '.join(methods)}.")

        doc_id = make_unique_id("interest", str(area.get("id") or title), seen)
        docs.append(
            {
                "id": doc_id,
                "category": "research",
                "title": title,
                "text": " ".join(pieces),
                "keywords": list(dict.fromkeys([title, *methods, *apps])),
                "url": "",
            }
        )

    return docs


def _is_boilerplate_project(category: str, description: str) -> bool:
    """Return True for auto-generated placeholder project descriptions."""
    desc = description.strip()
    if not desc:
        return True
    if category.lower() == "kaggle" and desc.endswith("exploring machine learning and data analysis workflows."):
        return True
    if category.lower() == "github" and re.fullmatch(r"A .+ project hosted on GitHub\.", desc):
        return True
    return False


def build_project_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build high-signal project documents and a domain overview from data/projects.json."""
    projects = load_json(data_dir / "projects.json") or []
    docs: list[dict[str, Any]] = []
    seen: set[str] = set()

    total_gh = sum(1 for p in projects if str(p.get("category") or "").lower() == "github")
    total_kg = sum(1 for p in projects if str(p.get("category") or "").lower() == "kaggle")
    tag_counts: dict[str, int] = {}
    highlights: list[str] = []

    for proj in projects:
        title = str(proj.get("title") or "Project").strip()
        category = str(proj.get("category") or "Project").strip()
        proj_type = str(proj.get("type") or "").strip()
        year = str(proj.get("year") or "").strip()
        last_updated = str(proj.get("lastUpdated") or "").strip()
        description = str(proj.get("description") or "").strip()
        tags = [str(t).strip() for t in (proj.get("tags") or []) if str(t).strip()]
        url = str(proj.get("link") or "").strip()

        if _is_boilerplate_project(category, description):
            continue

        for t in tags:
            tag_counts[t] = tag_counts.get(t, 0) + 1
        if len(highlights) < 15:
            highlights.append(f"{title} ({description[:120].rstrip('.')})" if description else title)

        meta = [f"Platform: {category}"]
        if proj_type:
            meta.append(f"Type: {proj_type}")
        if year and year != "N/A":
            meta.append(f"Year: {year}")
        if last_updated and last_updated != "N/A":
            meta.append(f"Last updated: {last_updated}")

        text_parts = [f"{' | '.join(meta)}."]
        if description:
            text_parts.append(description)
        if tags:
            text_parts.append(f"Technologies & topics: {', '.join(tags)}.")

        key_source = url or f"{category}-{title}"
        doc_id = make_unique_id(f"proj-{slugify(category)}", key_source, seen)
        docs.append(
            {
                "id": doc_id,
                "category": "projects",
                "title": title,
                "text": " ".join(text_parts),
                "keywords": list(dict.fromkeys([category, *tags])),
                "url": url,
            }
        )

    top_tags = [t for t, _ in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]]
    overview_parts = [
        f"Portfolio projects summary: {total_gh} GitHub repositories ({len(docs)} with detailed documentation) and {total_kg} Kaggle notebooks.",
    ]
    if top_tags:
        overview_parts.append(f"Main technologies and domains: {', '.join(top_tags)}.")
    if highlights:
        overview_parts.append("Notable documented projects: " + "; ".join(highlights) + ".")

    docs.insert(
        0,
        {
            "id": "projects-overview",
            "category": "projects",
            "title": "Data Science, AI & Software Projects Overview",
            "text": " ".join(overview_parts),
            "keywords": list(dict.fromkeys([
                "projects", "data science", "machine learning", "AI", "GitHub", "Kaggle", "overview", *top_tags
            ])),
            "url": "https://github.com/8-chems",
        },
    )
    return docs


def build_news_docs(data_dir: Path) -> list[dict[str, Any]]:
    """Build news documents from data/news.json."""
    news_items = load_json(data_dir / "news.json") or []
    docs: list[dict[str, Any]] = []
    seen: set[str] = set()

    for item in news_items:
        title = str(item.get("title") or "News").strip()
        date = str(item.get("date") or "").strip()
        category = str(item.get("category") or "").strip()
        tags = [str(t).strip() for t in (item.get("tags") or []) if str(t).strip()]
        description = str(item.get("description") or "").strip()
        markdown = str(item.get("markdown") or "").strip()

        body = markdown if markdown else description
        header = f"News ({date}, {category}):" if date or category else "News:"
        doc_id = make_unique_id("news", f"{date}-{title}", seen)
        docs.append(
            {
                "id": doc_id,
                "category": "news",
                "title": title,
                "text": f"{header} {body}".strip(),
                "keywords": list(dict.fromkeys([k for k in (category, *tags) if k])),
                "url": "",
            }
        )
    return docs


def save_if_changed(path: Path, docs: list[dict[str, Any]]) -> bool:
    """Write documents JSON deterministically; return True if content changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new_text = json.dumps(docs, indent=2, ensure_ascii=False) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == new_text:
        return False
    path.write_text(new_text, encoding="utf-8")
    return True


def build_all(data_dir: Path, knowledge_dir: Path, dry_run: bool = False) -> dict[str, int]:
    """Build all portfolio knowledge files and return document counts per file."""
    builders = {
        "profile.json": build_profile_docs,
        "experience.json": build_experience_docs,
        "skills.json": build_skills_docs,
        "research.json": build_research_docs,
        "projects.json": build_project_docs,
        "news.json": build_news_docs,
    }
    counts: dict[str, int] = {}
    for filename, builder in builders.items():
        docs = builder(data_dir)
        counts[filename] = len(docs)
        if not dry_run:
            changed = save_if_changed(knowledge_dir / filename, docs)
            status = "updated" if changed else "unchanged"
            print(f"{filename}: {len(docs)} documents ({status})")
        else:
            print(f"{filename}: {len(docs)} documents (dry-run)")
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Generate ai/knowledge/*.json files from portfolio data/*.json."
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--knowledge-dir", type=Path, default=DEFAULT_KNOWLEDGE_DIR)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Entry point for portfolio knowledge generation."""
    args = parse_args(argv)
    if not args.data_dir.is_dir():
        print(f"Error: data directory not found: {args.data_dir}", file=sys.stderr)
        return 1
    counts = build_all(args.data_dir, args.knowledge_dir, dry_run=args.dry_run)
    total = sum(counts.values())
    print(f"Total portfolio knowledge documents: {total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
