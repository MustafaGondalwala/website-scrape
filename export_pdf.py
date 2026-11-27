"""Export local HTML lesson pages to PDF via Playwright."""

from pathlib import Path

from playwright.sync_api import sync_playwright

OUTPUT_DIR = Path(__file__).parent

PAGES = [
    "expression-orale-section-a.html",
    "expression-orale-section-b.html",
]


def html_to_pdf(html_name: str, page) -> Path:
    html_path = OUTPUT_DIR / html_name
    pdf_path = OUTPUT_DIR / html_name.replace(".html", ".pdf")

    page.goto(html_path.as_uri(), wait_until="load", timeout=60000)
    page.emulate_media(media="print")
    page.pdf(
        path=str(pdf_path),
        format="A4",
        print_background=True,
        margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
    )
    return pdf_path


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900})

        for html_name in PAGES:
            print(f"Exporting {html_name} ...")
            pdf_path = html_to_pdf(html_name, page)
            size_kb = pdf_path.stat().st_size // 1024
            print(f"  Saved: {pdf_path} ({size_kb} KB)")

        browser.close()
    print("\nDone!")


if __name__ == "__main__":
    main()
