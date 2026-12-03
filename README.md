# MyPortfolio Data & Assets (`myportfolio-src`)

Centralized data source, academic materials, CV assets, and automated project-sync pipeline powering Chemseddine Berbague's personal portfolio.

## Repository Structure

```text
myportfolio-src/
├── .github/
│   └── workflows/
│       ├── ci.yml                  # Runs unit tests & validates all JSON files on push/PR
│       └── update-projects.yml     # Weekly & manual sync of GitHub + Kaggle projects
├── courses/                        # Course materials (FDS lectures, directed/practical works, metadata)
├── cv/                             # Resume / CV PDFs
├── data/                           # Structured JSON data consumed by the portfolio frontend
│   ├── biography.json
│   ├── experiencedata.json
│   ├── hardskills.json
│   ├── info.json
│   ├── news.json
│   ├── projects.json               # Auto-synced public GitHub & Kaggle projects
│   ├── research.json
│   └── research_interests.json
├── scripts/
│   └── gather_projects.py          # Fetches repositories & notebooks via GitHub and Kaggle APIs
├── tests/
│   └── test_gather_projects.py     # Unit tests and JSON schema validation
└── requirements.txt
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

Two workflows are configured under [`.github/workflows/`](.github/workflows):

1. **CI ([`ci.yml`](.github/workflows/ci.yml))**
   - Triggers on every `push` to `main` and every `pull_request` targeting `main`.
   - Runs the unit test suite (`tests/test_gather_projects.py`), verifies the `data/projects.json` schema, and validates all `.json` files in the repository.

2. **Update Projects ([`update-projects.yml`](.github/workflows/update-projects.yml))**
   - Runs automatically every **Monday at 06:00 UTC** (`schedule`) and can be triggered manually anytime via **Actions → Update Projects from GitHub and Kaggle → Run workflow** (`workflow_dispatch`).
   - Fetches repositories from GitHub and notebooks from Kaggle, validates `data/projects.json`, and commits + pushes changes back to `main` only when `data/projects.json` actually changed.

---

## Setting Up Secrets in GitHub Secrets

To let GitHub Actions authenticate with the Kaggle and GitHub APIs securely without hardcoding credentials in the repository, store your API credentials in **GitHub Repository Secrets**.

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

### Step 2: GitHub API Token (`GITHUB_TOKEN` vs `GH_TOKEN`)

- **Automatic (`GITHUB_TOKEN`):** GitHub Actions automatically injects `${{ secrets.GITHUB_TOKEN }}` into every workflow run. For fetching your public repositories, you do **not** need to create a separate GitHub secret.
- **Optional Personal Access Token (`GH_TOKEN`):** If you ever want higher rate limits across user endpoints or custom PAT scopes, generate a fine-grained or classic PAT at **GitHub → Settings → Developer settings → Personal access tokens** and save it as a repository secret named `GH_TOKEN`. The workflow uses `GH_TOKEN` if present and automatically falls back to `GITHUB_TOKEN`.

### Step 3: Add the Secrets to This Repository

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
| `GH_TOKEN` | Personal Access Token for GitHub API | Optional (falls back to built-in `GITHUB_TOKEN`) |

> **Tip:** Secrets are encrypted by GitHub, masked in workflow logs (`***`), and cannot be viewed again after saving (only updated or deleted).

### Step 4: Verify Workflow Write Permissions

The `update-projects.yml` workflow commits updates back to `main` using `permissions: contents: write`. Ensure your repository allows Actions to push:
1. Go to **Settings → Actions → General**.
2. Under **Workflow permissions**, select **Read and write permissions** (or verify repository rulesets don't block `github-actions[bot]`) and click **Save**.

### Step 5: Test the Pipeline

1. Go to the **Actions** tab in your repository.
2. Select **Update Projects from GitHub and Kaggle** from the left sidebar.
3. Click **Run workflow** → **Run workflow**.
4. Open the workflow run to inspect the logs and verify that both GitHub repositories and Kaggle notebooks are fetched cleanly.
