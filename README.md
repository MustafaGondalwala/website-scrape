# website-scrape — installation

Python scrapers for TEF Canada courses on [tefcanada.info](https://tefcanada.info). PDFs are written under course-specific folders (e.g. `2026-exports/`, `premium-plan/`).

## Requirements

- **macOS** (scripts use Google Chrome)
- **Python 3.10+** (3.14 works)
- **Google Chrome** installed at `/Applications/Google Chrome.app`
- A valid **tefcanada.info** login enrolled in the course you scrape

Headless Chromium is often blocked by Cloudflare. These scrapers launch **real Chrome** with a persistent profile.

## Setup

```bash
cd /path/to/website-scrape

python3 -m venv venv
source venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

`requirements.txt` includes:

- `playwright` — browser automation + PDF print
- `beautifulsoup4` — HTML helpers (older scrapers)
- `pypdf` — optional; used for PDF spot-checks

Chrome itself must already be installed via the normal Chrome app (not only Playwright’s Chromium).

## Credentials

Set the account in the scraper you run (near the top of the file):

| Script | Default account purpose |
|--------|-------------------------|
| `scraper_2026_pdf.py` | Listening + Reading 2026 |
| `scraper_premium_pdf.py` | Premium Plan |

Update `USERNAME` / `PASSWORD` before running if you switch accounts.

## Run — 2026 Listening + Reading (two folders)

```bash
source venv/bin/activate

# Both courses → 2026-exports/1-listening-co-2026/ and 2-reading-ce-2026/
python scraper_2026_pdf.py

# One course only
python scraper_2026_pdf.py --listening-only
python scraper_2026_pdf.py --reading-only

# Skip PDFs that already exist
python scraper_2026_pdf.py --skip-existing
```

Output layout and file list: [`2026-exports/README.md`](2026-exports/README.md)

## Run — Premium Plan

```bash
source venv/bin/activate
python scraper_premium_pdf.py
# or pilots / filters — see script --help
python scraper_premium_pdf.py --pilot
python scraper_premium_pdf.py --quizzes-only --skip-existing
python scraper_premium_pdf.py --lessons-only
```

Output: `premium-plan/` (four section folders, PDFs only).

**Note:** `premium-plan/4-expression-orale/section-a.pdf` and `section-b.pdf` are larger than GitHub’s 100 MB limit. They are gitignored and kept only on your machine (see that folder’s README).

## First-run notes

1. A Chrome window opens; Cloudflare may take a few seconds.
2. Profiles are stored locally (e.g. `.chrome-2026-profile/`, `.chrome-tef-profile/`) so later runs stay logged in more often.
3. Temp HTML/images under `_work` are deleted after each PDF.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Could not find username field` / “Just a moment…” | Cloudflare blocked automation — use the Chrome-channel scrapers above (not headless-only). Wait or retry. |
| `content is protected` | Wrong account, or not enrolled in that course. |
| `channel "chrome" not found` | Install Google Chrome for Mac. |
| `ModuleNotFoundError: playwright` | Activate `venv` and `pip install -r requirements.txt`. |
| Empty / 0 questions | Quiz has no **Review** yet — complete it on the site, or the scraper may Start with blank answers. |

## Project layout (exports)

```
website-scrape/
  venv/
  requirements.txt
  scraper_2026_pdf.py
  scraper_premium_pdf.py
  2026-exports/
    README.md
    1-listening-co-2026/     # 12 PDFs
    2-reading-ce-2026/       # 4 PDFs
  premium-plan/
    1-comprehension-orale/
    2-comprehension-ecrite/
    3-expression-ecrite/
    4-expression-orale/
```
