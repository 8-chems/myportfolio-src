#!/usr/bin/env python3
"""Extract CV PDF(s) from local `kg sources/` into `ai/knowledge/cv.json`.

`kg sources/` is gitignored so the raw CV PDF is never pushed; only the
extracted knowledge JSON and its embeddings in `vectors.json` are committed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
KG_SOURCES_DIR = ROOT / "kg sources"
OUTPUT_PATH = ROOT / "ai" / "knowledge" / "cv.json"

ICON_RE = re.compile(r"/(?:angle-double-right|angle-right|phone|map-marker|linkedin|github|kaggle|blogger)\s*")


def _clean_text(raw: str) -> str:
    text = raw.replace("📅", " ")
    text = ICON_RE.sub(" ", text)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Drop lines that are only punctuation dots/commas from PDF tag badges
    lines = [ln for ln in lines if not re.fullmatch(r"[·,.\s-]+", ln)]
    return "\n".join(lines)


def _split_columns(layout_text: str, split_col: int = 72) -> tuple[str, str]:
    left_lines: list[str] = []
    right_lines: list[str] = []
    for line in layout_text.splitlines():
        if len(line) <= split_col:
            left_lines.append(line)
        else:
            left_lines.append(line[:split_col])
            right_lines.append(line[split_col:])
    return _clean_text("\n".join(left_lines)), _clean_text("\n".join(right_lines))


def extract_cv_docs(pdf_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(str(pdf_path))
    p1_raw = reader.pages[0].extract_text(extraction_mode="layout") or ""
    p2_raw = reader.pages[1].extract_text(extraction_mode="layout") or ""

    # Page 1 top 4 lines are the full-width header
    p1_lines = p1_raw.splitlines()
    header_raw = "\n".join(p1_lines[:4])
    # Redact phone number before storing in public knowledge base
    header_clean = re.sub(r"\+\d[\d\s-]+", "", _clean_text(header_raw))

    p1_left, p1_right = _split_columns("\n".join(p1_lines[4:]))
    p2_left, p2_right = _split_columns(p2_raw)

    left_all = f"{p1_left}\n{p2_left}"
    right_all = f"{p1_right}\n{p2_right}"

    def slice_section(text: str, start: str, end: str | None) -> str:
        s_idx = text.find(start)
        if s_idx == -1:
            return ""
        sub = text[s_idx + len(start):]
        if end:
            e_idx = sub.find(end)
            if e_idx != -1:
                sub = sub[:e_idx]
        return sub.strip()

    summary = slice_section(right_all, "PROFESSIONAL SUMMARY", "PROFESSIONAL EXPERIENCE")
    experience = slice_section(right_all, "PROFESSIONAL EXPERIENCE", "KEY RETAIL PROJECTS")
    key_projects = slice_section(right_all, "KEY RETAIL PROJECTS & PORTFOLIO", None)
    competencies = slice_section(left_all, "COMPETENCIES", "EDUCATION")
    education = slice_section(left_all, "EDUCATION", "ADDITIONAL IN-FORMATION")
    additional = slice_section(left_all, "ADDITIONAL IN-FORMATION", None)

    docs = [
        {
            "id": "cv-summary",
            "category": "cv",
            "title": "CV — Professional Summary",
            "text": f"{header_clean}\n\n{summary}".strip(),
            "keywords": ["CV", "resume", "summary", "Paris", "France", "data scientist", "ML engineer", "recommendation systems"],
            "url": "https://github.com/8-chems",
        },
        {
            "id": "cv-competencies",
            "category": "cv",
            "title": "CV — Core Competencies & Technical Stack",
            "text": competencies,
            "keywords": ["CV", "competencies", "skills", "Retail Analytics", "BI", "Recommendation Systems", "Customer Intelligence", "Forecasting", "ML", "Cloud", "GCP", "Docker", "Kubernetes", "Terraform"],
            "url": "",
        },
        {
            "id": "cv-experience",
            "category": "cv",
            "title": "CV — Professional & Research Experience (LIPADE, LITAN, Nechma, UX Lab, LABGED)",
            "text": experience,
            "keywords": ["CV", "experience", "LIPADE", "LITAN", "Nechma Technology", "UX Lab", "LABGED", "Paris", "Bejaia", "Bolzano", "Annaba"],
            "url": "",
        },
        {
            "id": "cv-education",
            "category": "cv",
            "title": "CV — Education (Ph.D. in Computer Science, Badji Mokhtar University)",
            "text": education,
            "keywords": ["CV", "education", "PhD", "Ph.D.", "Badji Mokhtar University", "Annaba", "dissertation", "collaborative filtering", "2016", "2021"],
            "url": "",
        },
        {
            "id": "cv-projects-and-additional",
            "category": "cv",
            "title": "CV — Key Retail Projects, Peer Reviewing & Additional Information",
            "text": f"{key_projects}\n\n{additional}".strip(),
            "keywords": ["CV", "projects", "Kaggle", "RecSys", "ECAI", "TheWebConf", "ACM UMAP", "peer reviewer", "GRU4Rec", "SASRec", "BERT4Rec", "XGBoost", "SHAP", "Prophet"],
            "url": "https://www.kaggle.com/bchems",
        },
    ]
    return [d for d in docs if d["text"]]


def main() -> int:
    pdfs = sorted(KG_SOURCES_DIR.glob("*.pdf"))
    if not pdfs:
        print(f"No PDF found in {KG_SOURCES_DIR}")
        return 1
    docs = extract_cv_docs(pdfs[0])
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(docs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(docs)} CV documents to {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
