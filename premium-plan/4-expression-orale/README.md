# Expression orale PDFs (local only)

`section-a.pdf` (~153 MB) and `section-b.pdf` (~115 MB) exceed GitHub’s **100 MB** file limit, so they are **not** in the git repo.

They stay on disk under this folder (see root `.gitignore`). Regenerate with:

```bash
./venv/bin/python scraper_premium_pdf.py --lessons-only --lessons eo-a eo-b
```
