# TEF Canada 2026 — PDF exports

Two separate courses, exported into **two different folders**. PDF files only (no HTML/JSON/assets).

| Course | Source | Folder |
|--------|--------|--------|
| **Listening (CO 2026)** | [tef-listening-questions-canada-2026](https://tefcanada.info/courses/tef-listening-questions-canada-2026/) | [`1-listening-co-2026/`](1-listening-co-2026/) |
| **Reading (CE 2026)** | [tef-canada-reading-questions-2026](https://tefcanada.info/courses/tef-canada-reading-questions-2026/) | [`2-reading-ce-2026/`](2-reading-ce-2026/) |

Login used for this export: `Pavittarbir2299@gmail.com`

---

## Folder 1 — Listening (`1-listening-co-2026/`)

**12 PDFs** — questions, correct answers, transcriptions, audio as links (not downloaded).

| File | Quiz |
|------|------|
| `01-tef-2026-personalized-listening-quiz.pdf` | TEF Listening Questions – 2026 |
| `02-co-2026-part-2.pdf` … `12-co-2026-part-12.pdf` | CO 2026 – Parts 2–12 |

## Folder 2 — Reading (`2-reading-ce-2026/`)

**4 PDFs** — passages, options, correct answers, explanations; images embedded when present.

| File | Quiz | Questions |
|------|------|-----------|
| `01-tef-reading-practice-2026.pdf` | TEF Reading Practice – 2026 | 100 |
| `02-ce-2026-part-2.pdf` | CE 2026 – Part 2 | 100 |
| `03-ce-2026-part-3.pdf` | CE 2026 – Part 3 | 100 |
| `04-ce-2026-part-4.pdf` | CE 2026 – Part 4 | 51 |

---

## Re-run scrape

From the repo root (`website-scrape/`):

```bash
# Both courses → both folders
./venv/bin/python scraper_2026_pdf.py

# Listening only → 1-listening-co-2026/
./venv/bin/python scraper_2026_pdf.py --listening-only

# Reading only → 2-reading-ce-2026/
./venv/bin/python scraper_2026_pdf.py --reading-only

# Skip PDFs that already exist
./venv/bin/python scraper_2026_pdf.py --skip-existing
```

Script: [`../scraper_2026_pdf.py`](../scraper_2026_pdf.py)

Uses real Chrome (persistent profile) to pass Cloudflare. Temp work files are deleted after each PDF.

---

## Not this export

Premium Plan PDFs live separately under [`../premium-plan/`](../premium-plan/) (different course / account).
