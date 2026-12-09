# MyPortfolio Data & Assets (`myportfolio-src`)

Centralized data source, academic materials, CV assets, and automated project-sync pipeline powering Chemseddine Berbague's personal portfolio.

## Repository Structure

```text
myportfolio-src/
├── .github/
│   └── workflows/
│       ├── ci.yml                          # Runs unit tests & validates all JSON files on push/PR
│       ├── update-projects.yml             # Weekly & manual sync of GitHub + Kaggle projects
│       └── update-chatbot-knowledge.yml    # Weekly & manual Blogger indexing + incremental embeddings
├── ai/
│   ├── config.json                         # Chatbot configuration, prompts, and knowledge file list
│   ├── knowledge/                          # Generated chatbot documents (portfolio data + Blogger posts)
│   └── embeddings/
│       └── vectors.json                    # Incremental static embeddings for browser vector search
├── courses/                                # Course materials (FDS lectures, directed/practical works, metadata)
├── cv/                                     # Resume / CV PDFs
├── data/                                   # Structured JSON data consumed by the portfolio frontend
│   ├── biography.json
│   ├── experiencedata.json
│   ├── hardskills.json
│   ├── info.json
│   ├── news.json
│   ├── projects.json                       # Auto-synced public GitHub & Kaggle projects
│   ├── research.json
│   └── research_interests.json
├── scripts/
│   ├── gather_projects.py                  # Fetches repositories & notebooks via GitHub and Kaggle APIs
│   ├── build_knowledge.py                  # Converts data/*.json into ai/knowledge/*.json
│   ├── gather_blogger.py                   # Fetches public Blogger articles via Google Blogger API v3
│   └── generate_embeddings.py              # Incrementally embeds ai/knowledge/*.json into vectors.json
├── tests/
│   ├── test_gather_projects.py             # Project gatherer tests & schema validation
│   └── test_chatbot_pipeline.py            # Blogger, knowledge builder & incremental embedding tests
├── requirements.txt
└── requirements-ai.txt                     # Embedding dependencies (sentence-transformers)
```

---

## Automated Project Gathering (`scripts/gather_projects.py`)

`scripts/gather_projects.py` queries the **GitHub REST API** and the **Kaggle API** to collect your public repositories and public notebooks and rebuilds [`data/projects.json`](data/projects.json) from scratch.

### How Syncing Works

On every run, the script **overwrites** `data/projects.json` with the freshly fetched public projects:
- **Public only:** Private GitHub repositories (`private: true` or `visibility != "public"`) and private Kaggle notebooks (`isPrivate: true`) are filtered out. If a previously public project becomes private or is deleted, it is automatically removed on the next sync.
- **Deduplicates entries** by normalized `link` URL.
- **Empty-fetch safety guard:** If 0 public projects are returned (e.g., due to a transient API issue), the script exits with an error and refuses to overwrite `data/projects.json` with an empty list.

### Project Entry Schema

Each entry in `data/projects.json` follows this schema:

| Field | Description |
| --- | --- |
| `title` | Human-readable project or notebook title |
| `institute` | `"GitHub"`, `"Kaggle"`, or institution name for manual entries |
| `year` | 4-digit creation/run year or `"N/A"` |
| `date` | `YYYY-MM-DD` creation/run date or `"N/A"` |
| `lastUpdated` | `YYYY-MM-DD` last push/run date or `"N/A"` |
| `description` | Short summary shown on project cards |
| `detailedDescription` | Markdown details block (overview, metrics, technologies) |
| `category` | `"GitHub"` or `"Kaggle"` |
| `type` | `"Development"` or `"Data Science"` |
| `status` | `"Done"` (or custom status for manual entries) |
| `tags` | List of topic/technology tags |
| `link` | Canonical URL to the repository or Kaggle notebook |

---

## Google Blogger & Chatbot Knowledge Pipeline

To power the portfolio's AI chatbot, this repository indexes both your structured portfolio data (`data/*.json`) and your public **Google Blogger** articles into `ai/knowledge/*.json`, then computes static vector embeddings in `ai/embeddings/vectors.json`.

### How the Google Blogger Connection Works (`scripts/gather_blogger.py`)

[`scripts/gather_blogger.py`](scripts/gather_blogger.py) connects to the **Google Blogger API v3** (`https://www.googleapis.com/blogger/v3`) using a Google Cloud API key (`BLOGGER_API_KEY`)—no OAuth user flow is required because only **live, public** blog posts are indexed:

1. **Resolve the blog:**
   - If `BLOGGER_BLOG_ID` is provided, it queries that blog directly.
   - If only `BLOGGER_BLOG_URL` is provided, it resolves the numeric blog ID via `GET /blogs/byurl?url=...&key=...`.
2. **Fetch all live posts:**
   - Paginates through `GET /blogs/{blogId}/posts?status=live&maxResults=50&fetchBodies=true` using `nextPageToken`.
3. **Clean & chunk articles:**
   - Strips HTML (`<script>`, `<style>`, tags, entities) into clean paragraphs.
   - Splits long articles at paragraph boundaries (`--max-chunk-chars 1200`) into self-contained passages (`blogger-<postId>` or `blogger-<postId>-part-<n>`) so each chunk fits the embedding model's context window.
   - Attaches each post's `published` / `updated` date, Blogger `labels` as `keywords`, and canonical `url` to [`ai/knowledge/blogger.json`](ai/knowledge/blogger.json).
4. **Combine & embed incrementally:**
   - [`scripts/build_knowledge.py`](scripts/build_knowledge.py) converts `data/*.json` into `profile.json`, `experience.json`, `skills.json`, `research.json`, `projects.json`, and `news.json`.
   - [`scripts/generate_embeddings.py`](scripts/generate_embeddings.py) embeds all `ai/knowledge/*.json` files using `sentence-transformers/all-MiniLM-L6-v2` (compatible with `Xenova/all-MiniLM-L6-v2` in the browser). Unchanged documents keep their stored vector, leaving `ai/embeddings/vectors.json` byte-identical when nothing changed.

### Linking with Separate `portfolio-chatbot` and `8-chems.github.io` Repos

When `portfolio-chatbot` (widget + ONNX model + Cloudflare Worker) and `8-chems.github.io` (portfolio frontend) live in separate repositories, connect them using **GitHub Repository Variables** (*Settings → Secrets and variables → Actions → Variables*):

| Repository | Role | Variable / URL |
| --- | --- | --- |
| `myportfolio-src` (this repo) | Data, Blogger index & `vectors.json` | Public raw base: `https://raw.githubusercontent.com/8-chems/myportfolio-src/main/ai/` |
| `portfolio-chatbot` | Chatbot JS/CSS widget, ONNX model & Worker | Set `AI_BASE_URL` = `https://raw.githubusercontent.com/8-chems/myportfolio-src/main/ai/` |
| `8-chems.github.io` | Portfolio frontend | Set `CHATBOT_SCRIPT_URL` = `https://8-chems.github.io/portfolio-chatbot/assets/chatbot/chatbot.js` |

---

## Running Locally

### 1. Install Dependencies

Requires Python 3.10+.

```bash
pip install -r requirements.txt
```

### 2. Set Environment Variables

**Linux / macOS:**
```bash
export GITHUB_TOKEN="your_github_pat"       # Optional for public repos (avoids 60 req/hr limit)
export KAGGLE_USERNAME="bchems"
export KAGGLE_KEY="your_kaggle_api_key"
```

**Windows (PowerShell):**
```powershell
$env:GITHUB_TOKEN = "your_github_pat"       # Optional
$env:KAGGLE_USERNAME = "bchems"
$env:KAGGLE_KEY = "your_kaggle_api_key"
```

> **Note:** Newer Kaggle accounts may provide a single `KAGGLE_API_TOKEN` instead of `KAGGLE_KEY`. The script supports both `KAGGLE_USERNAME` + `KAGGLE_KEY` and `KAGGLE_API_TOKEN` (as well as `~/.kaggle/kaggle.json`).

### 3. Run the Script

```bash
# Preview changes without modifying data/projects.json
python scripts/gather_projects.py --dry-run

# Update data/projects.json from both GitHub and Kaggle
python scripts/gather_projects.py

# Useful flags
python scripts/gather_projects.py --github-only
python scripts/gather_projects.py --kaggle-only
python scripts/gather_projects.py --exclude-forks
python scripts/gather_projects.py --github-user 8-chems --kaggle-user bchems
```

### 4. Run Tests

```bash
python -m unittest discover -s tests -v
```

---

## CI/CD Workflows (GitHub Actions)

Three workflows are configured under [`.github/workflows/`](.github/workflows):

1. **CI ([`ci.yml`](.github/workflows/ci.yml))**
   - Triggers on every `push` to `main` and every `pull_request` targeting `main`.
   - Runs the unit test suite (`tests/`), verifies the `data/projects.json` schema, and validates all `.json` files in the repository.

2. **Update Projects ([`update-projects.yml`](.github/workflows/update-projects.yml))**
   - Runs automatically every **Monday at 06:00 UTC** (`schedule`) and can be triggered manually anytime via **Actions → Update Projects from GitHub and Kaggle → Run workflow** (`workflow_dispatch`).
   - Fetches repositories from GitHub and notebooks from Kaggle, validates `data/projects.json`, and commits + pushes changes back to `main` only when `data/projects.json` actually changed.

3. **Update Chatbot Knowledge and Embeddings ([`update-chatbot-knowledge.yml`](.github/workflows/update-chatbot-knowledge.yml))**
   - Runs automatically every **Monday at 07:00 UTC** (`schedule`), on `push` to `data/*.json`, and manually via **Actions → Update Chatbot Knowledge and Embeddings → Run workflow**.
   - Runs [`build_knowledge.py`](scripts/build_knowledge.py) to convert `data/*.json` into `ai/knowledge/*.json`.
   - Runs [`gather_blogger.py`](scripts/gather_blogger.py) to fetch your live public Blogger articles via the Google Blogger API v3 and chunk them into `ai/knowledge/blogger.json`.
   - Runs [`generate_embeddings.py`](scripts/generate_embeddings.py) (`--backend local`, default `sentence-transformers/all-MiniLM-L6-v2`) incrementally so only new or edited documents are re-embedded.
   - Commits and pushes `ai/knowledge/` and `ai/embeddings/vectors.json` only when changes are detected.

---

## Chatbot Knowledge & Blogger Indexing Locally

```bash
# 1. Convert data/*.json into ai/knowledge/*.json
python scripts/build_knowledge.py

# 2. Set Google Blogger credentials and fetch live articles
export BLOGGER_API_KEY="your_google_blogger_api_key"
export BLOGGER_BLOG_ID="your_numeric_blog_id"       # or BLOGGER_BLOG_URL="https://yourblog.blogspot.com"
python scripts/gather_blogger.py --dry-run          # preview without writing
python scripts/gather_blogger.py                    # writes ai/knowledge/blogger.json

# 3. Generate incremental static embeddings into ai/embeddings/vectors.json
pip install -r requirements-ai.txt
python scripts/generate_embeddings.py --backend local
```

On Windows PowerShell:

```powershell
$env:BLOGGER_API_KEY = "your_google_blogger_api_key"
$env:BLOGGER_BLOG_ID = "your_numeric_blog_id"       # or $env:BLOGGER_BLOG_URL
python scripts/gather_blogger.py
```

> **Note:** On the first run before `vectors.json` exists, `generate_embeddings.py` embeds every document. On subsequent runs, documents whose content hash did not change reuse their existing vector, keeping `vectors.json` byte-identical when nothing changed.

---

## Setting Up Secrets in GitHub Secrets

To let GitHub Actions authenticate with the Kaggle, Google Blogger, and GitHub APIs securely without hardcoding credentials in the repository, store your API credentials in **GitHub Repository Secrets**.

### Step 1: Get Your Kaggle API Credentials

1. Sign in to [Kaggle](https://www.kaggle.com/) and go to **Settings** (`https://www.kaggle.com/settings`).
2. Scroll down to the **API** section.
3. Click **Create New Token** (or **Expire Token** then **Create New Token** if an old one exists).
   - If Kaggle downloads a `kaggle.json` file, open it with a text editor. It looks like:
     ```json
     {"username": "bchems", "key": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}
     ```
     - Your `KAGGLE_USERNAME` is the `"username"` value (`bchems`).
     - Your `KAGGLE_KEY` is the `"key"` value.
   - If Kaggle displays a single token (`KGAT_...`), copy it to use as `KAGGLE_API_TOKEN` (and keep `KAGGLE_USERNAME` as your Kaggle username).

### Step 2: Get Your Google Blogger API Key & Blog ID

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and select or create a project.
2. Go to **APIs & Services → Library**, search for **Blogger API v3**, and click **Enable**.
3. Go to **APIs & Services → Credentials → Create credentials → API key** (recommended: restrict the key to **Blogger API v3**).
4. Find your blog identifier on [Blogger](https://www.blogger.com/):
   - **Blog ID:** Open your blog dashboard; the numeric ID appears in the URL (`https://www.blogger.com/blog/posts/<BLOG_ID>`), **or**
   - **Blog URL:** Use your public blog URL (e.g., `https://yourblog.blogspot.com`).
5. Store `BLOGGER_API_KEY` in **Secrets**, and store `BLOGGER_BLOG_ID` (or `BLOGGER_BLOG_URL`) in either **Secrets** or **Variables** (the workflow reads `${{ secrets.BLOGGER_BLOG_ID || vars.BLOGGER_BLOG_ID }}`).

### Step 3: GitHub API Token (`GITHUB_TOKEN` vs `GH_TOKEN`)

- **Automatic (`GITHUB_TOKEN`):** GitHub Actions automatically injects `${{ secrets.GITHUB_TOKEN }}` into every workflow run. For fetching your public repositories, you do **not** need to create a separate GitHub secret.
- **Optional Personal Access Token (`GH_TOKEN`):** If you ever want higher rate limits across user endpoints or custom PAT scopes, generate a fine-grained or classic PAT at **GitHub → Settings → Developer settings → Personal access tokens** and save it as a repository secret named `GH_TOKEN`. The workflow uses `GH_TOKEN` if present and automatically falls back to `GITHUB_TOKEN`.

### Step 4: Add the Secrets to This Repository

1. Open your repository on GitHub (`8-chems/myportfolio-src`).
2. Click **Settings** in the top navigation bar.
3. In the left sidebar, expand **Secrets and variables** and click **Actions**.
4. Make sure the **Secrets** tab is selected, then click **New repository secret**.
5. Add the following secrets one by one:

| Secret Name | Value | Required? |
| --- | --- | --- |
| `KAGGLE_USERNAME` | Your Kaggle username (e.g. `bchems`) | Yes (for Kaggle sync) |
| `KAGGLE_KEY` | The `"key"` field from `kaggle.json` | Yes (if using `kaggle.json` key) |
| `KAGGLE_API_TOKEN` | Your `KGAT_...` token (if using token-only auth instead of `KAGGLE_KEY`) | Only if not using `KAGGLE_KEY` |
| `BLOGGER_API_KEY` | Google Cloud API key with Blogger API v3 enabled | Yes (for Blogger indexing) |
| `BLOGGER_BLOG_ID` | Numeric Blogger blog ID | Yes (or set `BLOGGER_BLOG_URL`) |
| `BLOGGER_BLOG_URL` | Public blog URL (e.g. `https://yourblog.blogspot.com`) | Only if `BLOGGER_BLOG_ID` is not set |
| `GH_TOKEN` | Personal Access Token for GitHub API | Optional (falls back to built-in `GITHUB_TOKEN`) |

> **Tip:** Secrets are encrypted by GitHub, masked in workflow logs (`***`), and cannot be viewed again after saving (only updated or deleted).

### Step 5: Verify Workflow Write Permissions

The workflows commit updates back to `main` using `permissions: contents: write`. Ensure your repository allows Actions to push:
1. Go to **Settings → Actions → General**.
2. Under **Workflow permissions**, select **Read and write permissions** (or verify repository rulesets don't block `github-actions[bot]`) and click **Save**.

### Step 6: Test the Pipelines

1. Go to the **Actions** tab in your repository.
2. Select **Update Projects from GitHub and Kaggle** or **Update Chatbot Knowledge and Embeddings** from the left sidebar.
3. Click **Run workflow** → **Run workflow**.
4. Open the workflow run to inspect the logs and verify that projects, Blogger articles, and `ai/embeddings/vectors.json` are generated cleanly.
