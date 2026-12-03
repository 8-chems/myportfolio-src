#!/usr/bin/env python3
"""Gather public GitHub repositories and public Kaggle notebooks into data/projects.json.

The output file is fully rebuilt on every run: all previous entries are removed
and replaced by the freshly fetched public projects.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

GITHUB_API_BASE = "https://api.github.com"
DEFAULT_GITHUB_USER = "8-chems"
DEFAULT_KAGGLE_USER = "bchems"
DEFAULT_OUTPUT_PATH = Path("data/projects.json")
REQUEST_TIMEOUT_SECONDS = 30


def format_title(raw_name: str) -> str:
    """Convert a slug or repository name into a readable title."""
    cleaned = re.sub(r"[-_]+", " ", raw_name).strip()
    if not cleaned:
        return raw_name
    if any(ch.isupper() for ch in cleaned) and " " in cleaned:
        return cleaned
    return " ".join(word.capitalize() for word in cleaned.split())


def parse_iso_date(value: Any) -> str:
    """Extract a YYYY-MM-DD date string from an ISO timestamp or datetime, else 'N/A'."""
    if not value:
        return "N/A"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text or text.upper() == "N/A":
        return "N/A"
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if match:
        return match.group(1)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return "N/A"


def extract_year(date_str: str) -> str:
    """Return the 4-digit year from a YYYY-MM-DD string, else 'N/A'."""
    if date_str and len(date_str) >= 4 and date_str[:4].isdigit():
        return date_str[:4]
    return "N/A"


def normalize_link(url: str) -> str:
    """Normalize a project URL for deduplication."""
    return url.strip().rstrip("/").lower()


def build_github_headers(token: str | None) -> dict[str, str]:
    """Build HTTP headers for GitHub REST API requests."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "myportfolio-src-project-gatherer",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def is_public_github_repo(repo: dict[str, Any]) -> bool:
    """Return True only for repositories that are explicitly public."""
    if repo.get("private"):
        return False
    return repo.get("visibility", "public") == "public"


def fetch_github_repos(
    username: str,
    token: str | None = None,
    exclude_forks: bool = False,
) -> list[dict[str, Any]]:
    """Fetch all public repositories for a GitHub user via the REST API."""
    repos: list[dict[str, Any]] = []
    headers = build_github_headers(token)
    page = 1

    while True:
        query = urlencode(
            {
                "type": "owner",
                "sort": "updated",
                "per_page": 100,
                "page": page,
            }
        )
        request = Request(
            f"{GITHUB_API_BASE}/users/{username}/repos?{query}",
            headers=headers,
        )
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                batch = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"GitHub API request failed ({exc.code} {exc.reason}): {body}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(f"GitHub API connection failed: {exc.reason}") from exc

        if not batch:
            break

        for repo in batch:
            if not is_public_github_repo(repo):
                continue
            if exclude_forks and repo.get("fork"):
                continue
            repos.append(repo)

        if len(batch) < 100:
            break
        page += 1

    return repos


def normalize_github_repo(repo: dict[str, Any]) -> dict[str, Any]:
    """Convert a GitHub API repository payload into the portfolio project schema."""
    name = repo.get("name") or "Untitled"
    language = repo.get("language")
    raw_description = (repo.get("description") or "").strip()
    created_date = parse_iso_date(repo.get("created_at"))
    updated_date = parse_iso_date(repo.get("pushed_at") or repo.get("updated_at"))
    stars = repo.get("stargazers_count", 0)
    forks = repo.get("forks_count", 0)
    topics = [format_title(topic) for topic in (repo.get("topics") or []) if topic]

    overview = raw_description or "No description provided"
    summary = (
        raw_description
        if raw_description
        else f"A {language or 'software'} project hosted on GitHub."
    )

    technologies = language if language else "Multiple languages"
    detailed_description = (
        f"# {name}\n"
        f"## Overview\n{overview}\n\n"
        f"## Repository Details\n"
        f"- Language: {language or 'Not specified'}\n"
        f"- Stars: {stars}\n"
        f"- Forks: {forks}\n"
        f"- Created: {created_date}\n"
        f"- Last Updated: {updated_date}\n\n"
        f"## Technologies Used\n{technologies}"
    )

    tags: list[str] = []
    if language:
        tags.append(language)
    for topic in topics:
        if topic not in tags:
            tags.append(topic)
    if not tags:
        tags = ["GitHub", "Software Development"]

    return {
        "title": format_title(name),
        "institute": "GitHub",
        "year": extract_year(created_date),
        "date": created_date,
        "lastUpdated": updated_date,
        "description": summary,
        "detailedDescription": detailed_description,
        "category": "GitHub",
        "type": "Development",
        "status": "Done",
        "tags": tags,
        "link": repo.get("html_url", ""),
    }


def prepare_kaggle_env() -> str:
    """Normalize Kaggle credential env vars and return the detected auth mode."""
    for var in ("KAGGLE_USERNAME", "KAGGLE_KEY", "KAGGLE_API_TOKEN"):
        raw = os.environ.get(var)
        if raw is None:
            continue
        cleaned = raw.strip().strip('"').strip("'")
        if cleaned:
            os.environ[var] = cleaned
        else:
            os.environ.pop(var, None)

    raw_key = os.environ.get("KAGGLE_KEY", "")
    if raw_key.startswith("{"):
        try:
            payload = json.loads(raw_key)
        except json.JSONDecodeError:
            payload = {}
        if isinstance(payload, dict):
            if payload.get("username") and not os.environ.get("KAGGLE_USERNAME"):
                os.environ["KAGGLE_USERNAME"] = str(payload["username"]).strip()
            if payload.get("key"):
                os.environ["KAGGLE_KEY"] = str(payload["key"]).strip()
                raw_key = os.environ["KAGGLE_KEY"]

    if raw_key.startswith("KGAT_") and not os.environ.get("KAGGLE_API_TOKEN"):
        os.environ["KAGGLE_API_TOKEN"] = raw_key
        os.environ.pop("KAGGLE_KEY", None)

    if os.environ.get("KAGGLE_API_TOKEN"):
        return "KAGGLE_API_TOKEN"
    if os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"):
        return "KAGGLE_USERNAME+KAGGLE_KEY"
    kaggle_json = Path.home() / ".kaggle" / "kaggle.json"
    if kaggle_json.is_file():
        return "kaggle.json"
    return "none"


def has_kaggle_credentials() -> bool:
    """Return True if Kaggle API credentials are available via env vars or kaggle.json."""
    return prepare_kaggle_env() != "none"


def _get_attr(obj: Any, name: str, default: Any = None) -> Any:
    """Safely read an attribute or dict key from a Kaggle SDK object or dict."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def is_public_kaggle_kernel(kernel: Any, username: str) -> bool:
    """Return True only for public notebooks owned by the given Kaggle user."""
    for attr in ("isPrivate", "is_private"):
        value = _get_attr(kernel, attr, None)
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip().lower() == "true"
        if value:
            return False

    ref = str(_get_attr(kernel, "ref", "") or "").strip().lower()
    if ref and not ref.startswith(f"{username.lower()}/"):
        return False
    return True


def fetch_kaggle_kernels(username: str) -> list[Any]:
    """Fetch all public Kaggle notebooks/kernels for a user via the Kaggle API."""
    from kaggle.api.kaggle_api_extended import KaggleApi

    auth_mode = prepare_kaggle_env()
    print(f"Authenticating with Kaggle API using {auth_mode}...")
    api = KaggleApi()
    api.authenticate()

    kernels: list[Any] = []
    page = 1
    page_size = 100

    try:
        while True:
            batch = api.kernels_list(
                user=username,
                page=page,
                page_size=page_size,
                sort_by="dateRun",
            )
            if not batch:
                break
            kernels.extend(k for k in batch if is_public_kaggle_kernel(k, username))
            if len(batch) < page_size:
                break
            page += 1
    except Exception as exc:
        if "401" in str(exc):
            raise RuntimeError(
                f"Kaggle API returned 401 Unauthorized (auth mode: {auth_mode}). "
                "Verify that your Kaggle token/key in GitHub Secrets is active (not expired or revoked): "
                "use KAGGLE_API_TOKEN for 'KGAT_...' tokens, or KAGGLE_USERNAME + KAGGLE_KEY for legacy kaggle.json keys."
            ) from exc
        raise

    return kernels


def normalize_kaggle_kernel(kernel: Any, fallback_user: str) -> dict[str, Any]:
    """Convert a Kaggle kernel object into the portfolio project schema."""
    ref = str(_get_attr(kernel, "ref", "") or "").strip()
    raw_title = str(_get_attr(kernel, "title", "") or "").strip()
    slug = ref.split("/")[-1] if ref else raw_title
    title = raw_title if raw_title else format_title(slug)

    language = str(_get_attr(kernel, "language", "") or "").strip()
    kernel_type = str(_get_attr(kernel, "kernelType", "") or "").strip()
    total_views = _get_attr(kernel, "totalViews", 0) or 0
    total_votes = _get_attr(kernel, "totalVotes", 0) or 0
    last_run_raw = _get_attr(kernel, "lastRunTime", None)
    last_run_date = parse_iso_date(last_run_raw)

    tech_parts = [part for part in (language, kernel_type or "Jupyter Notebook") if part]
    technologies = ", ".join(tech_parts)

    detailed_description = (
        f"# {raw_title or slug}\n"
        f"## Overview\nA Kaggle notebook exploring data science and machine learning techniques.\n\n"
        f"## Details\n"
        f"- Language: {language}\n"
        f"- Total Views: {total_views}\n"
        f"- Total Votes: {total_votes}\n"
        f"- Last Run: {last_run_date}\n\n"
        f"## Technologies Used\n{technologies}"
    )

    tags: list[str] = ["Kaggle", "Data Science"]
    if language and language not in tags:
        tags.append(language)

    notebook_ref = ref if ref else f"{fallback_user}/{slug}"
    return {
        "title": title,
        "institute": "Kaggle",
        "year": extract_year(last_run_date),
        "date": last_run_date,
        "lastUpdated": last_run_date,
        "description": (
            f"A Kaggle data science notebook ({title}) exploring machine learning "
            f"and data analysis workflows."
        ),
        "detailedDescription": detailed_description,
        "category": "Kaggle",
        "type": "Data Science",
        "status": "Done",
        "tags": tags,
        "link": f"https://www.kaggle.com/code/{notebook_ref}",
    }


def deduplicate_projects(projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove duplicate projects (same normalized link), keeping the first occurrence."""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for project in projects:
        key = normalize_link(project.get("link", ""))
        if key:
            if key in seen:
                continue
            seen.add(key)
        result.append(project)
    return result


def count_existing_projects(path: Path) -> int:
    """Return the number of entries currently in the output file (0 if missing/invalid)."""
    if not path.is_file():
        return 0
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return 0
    return len(data) if isinstance(data, list) else 0


def save_projects(path: Path, projects: list[dict[str, Any]]) -> None:
    """Write projects list to disk, replacing any previous content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(projects, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Rebuild data/projects.json from scratch using only public projects "
            "from the GitHub and Kaggle APIs."
        )
    )
    parser.add_argument(
        "--github-user",
        default=os.getenv("GITHUB_USERNAME") or DEFAULT_GITHUB_USER,
        help=f"GitHub username to fetch repositories from (default: {DEFAULT_GITHUB_USER}).",
    )
    parser.add_argument(
        "--kaggle-user",
        default=os.getenv("KAGGLE_USERNAME") or DEFAULT_KAGGLE_USER,
        help=f"Kaggle username to fetch notebooks from (default: {DEFAULT_KAGGLE_USER}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Path to the output projects JSON file (default: data/projects.json).",
    )
    parser.add_argument(
        "--github-only",
        action="store_true",
        help="Only fetch projects from GitHub (the output will contain only GitHub projects).",
    )
    parser.add_argument(
        "--kaggle-only",
        action="store_true",
        help="Only fetch projects from Kaggle (the output will contain only Kaggle projects).",
    )
    parser.add_argument(
        "--exclude-forks",
        action="store_true",
        help="Exclude forked repositories from GitHub results.",
    )
    parser.add_argument(
        "--allow-missing-kaggle-auth",
        action="store_true",
        help="Skip Kaggle fetching with a warning if Kaggle API credentials are missing.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch projects without writing the output file.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the project gathering pipeline."""
    args = parse_args(argv)
    if args.github_only and args.kaggle_only:
        print("Error: --github-only and --kaggle-only cannot be used together.", file=sys.stderr)
        return 2

    fetch_github = not args.kaggle_only
    fetch_kaggle = not args.github_only

    fetched_projects: list[dict[str, Any]] = []

    if fetch_github:
        github_token = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
        print(f"Fetching public GitHub repositories for '{args.github_user}'...")
        repos = fetch_github_repos(
            username=args.github_user,
            token=github_token,
            exclude_forks=args.exclude_forks,
        )
        github_projects = [normalize_github_repo(repo) for repo in repos]
        fetched_projects.extend(github_projects)
        print(f"Fetched {len(github_projects)} public GitHub repositories.")

    if fetch_kaggle:
        if not has_kaggle_credentials():
            message = (
                "Kaggle API credentials not found. Set KAGGLE_USERNAME and KAGGLE_KEY "
                "(or KAGGLE_API_TOKEN) in environment variables / GitHub Secrets."
            )
            if args.allow_missing_kaggle_auth:
                print(
                    f"::warning::{message} Skipping Kaggle fetch; "
                    "previous Kaggle entries will NOT be kept.",
                    file=sys.stderr,
                )
            else:
                print(f"Error: {message}", file=sys.stderr)
                return 1
        else:
            print(f"Fetching public Kaggle notebooks for '{args.kaggle_user}'...")
            kernels = fetch_kaggle_kernels(args.kaggle_user)
            kaggle_projects = [
                normalize_kaggle_kernel(kernel, args.kaggle_user) for kernel in kernels
            ]
            fetched_projects.extend(kaggle_projects)
            print(f"Fetched {len(kaggle_projects)} public Kaggle notebooks.")

    projects = deduplicate_projects(fetched_projects)

    if not projects:
        print(
            "Error: no public projects were fetched; refusing to overwrite "
            f"{args.output} with an empty list.",
            file=sys.stderr,
        )
        return 1

    previous_count = count_existing_projects(args.output)
    print(
        f"Replacing {previous_count} previous entries with {len(projects)} public projects."
    )

    if args.dry_run:
        print("Dry run enabled; no files were modified.")
        return 0

    save_projects(args.output, projects)
    print(f"Saved projects to {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())