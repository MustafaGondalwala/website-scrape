"""
TEF Canada Lesson HTML Downloader
Downloads protected lesson pages as standalone HTML with local images.
"""

import asyncio
import re
import sys
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

BASE_URL = "https://tefcanada.info"
LOGIN_URL = f"{BASE_URL}/login/"
USERNAME = "amritpal.anand@gmail.com"
PASSWORD = "Tef6104$$"

LESSONS = [
    {
        "url": (
            f"{BASE_URL}/courses/tef-canada-preparation-premium-plan/"
            "lessons/sujets-pour-expression-orale-section-a/"
        ),
        "slug": "expression-orale-section-a",
        "title": "Sujets pour l'Expression orale : Section A",
        "filename": "expression-orale-section-a.html",
    },
    {
        "url": (
            f"{BASE_URL}/courses/tef-canada-preparation-premium-plan/"
            "lessons/sujets-pour-expression-orale-section-b/"
        ),
        "slug": "expression-orale-section-b",
        "title": "Sujets pour l'Expression orale : Section B",
        "filename": "expression-orale-section-b.html",
    },
]

CONTENT_SELECTORS = [
    ".learn-press-content",
    ".learnpress-content",
    ".lp-content",
    "#learn-press-content",
    ".course-content-lesson",
    ".learn-press-lesson-content",
    "#learn-press-lesson-content",
    ".lp-lesson-content",
    ".lp-single-item",
    ".entry-content",
    "#content",
    "article .content",
    "article",
    ".lesson-content",
    ".lp-content-area",
    "main .content",
    "main",
]

OUTPUT_DIR = Path(__file__).parent
IMG_ATTR_PATTERN = re.compile(
    r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'][^>]*>)',
    re.IGNORECASE | re.DOTALL,
)
LAZY_SRC_PATTERN = re.compile(
    r'\b(?:data-src|data-lazy-src|data-original)=["\']([^"\']+)["\']',
    re.IGNORECASE,
)

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{
      font-family: Georgia, "Times New Roman", serif;
      line-height: 1.6;
      color: #222;
      background: #fafafa;
      margin: 0;
      padding: 2rem 1rem;
    }}
    .page {{
      max-width: 900px;
      margin: 0 auto;
      background: #fff;
      padding: 2rem;
      box-shadow: 0 1px 4px rgba(0,0,0,0.08);
    }}
    header {{
      border-bottom: 1px solid #ddd;
      margin-bottom: 2rem;
      padding-bottom: 1rem;
    }}
    header h1 {{
      margin: 0 0 0.5rem;
      font-size: 1.75rem;
    }}
    header p {{
      margin: 0;
      color: #666;
      font-size: 0.9rem;
    }}
    main img {{
      max-width: 100%;
      height: auto;
      display: block;
      margin: 1rem auto;
    }}
    main figure {{
      margin: 1.5rem 0;
      text-align: center;
    }}
  </style>
</head>
<body>
  <div class="page">
    <header>
      <h1>{title}</h1>
      <p>Source: <a href="{url}">{url}</a></p>
    </header>
    <main>
{content}
    </main>
  </div>
</body>
</html>
"""


async def goto_reliable(page, url: str):
    try:
        await page.goto(url, wait_until="load", timeout=45000)
    except PlaywrightTimeout:
        print("  'load' timed out, retrying with 'domcontentloaded'...")
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)


async def fill_field(page, selectors: list, value: str) -> bool:
    for sel in selectors:
        try:
            el = await page.query_selector(sel)
            if el:
                await el.fill(value)
                return True
        except Exception:
            continue
    return False


async def click_element(page, selectors: list) -> bool:
    for sel in selectors:
        try:
            el = await page.query_selector(sel)
            if el:
                await el.click()
                return True
        except Exception:
            continue
    return False


async def login(page) -> bool:
    print(f"Navigating to login page: {LOGIN_URL}")
    await goto_reliable(page, LOGIN_URL)
    await page.wait_for_timeout(1500)

    username_selectors = [
        'input[name="username"]',
        'input[name="log"]',
        'input[id="user_login"]',
        'input[type="email"]',
        'input[id="username"]',
    ]
    password_selectors = [
        'input[name="password"]',
        'input[name="pwd"]',
        'input[id="user_pass"]',
        'input[type="password"]',
        'input[id="password"]',
    ]
    submit_selectors = [
        'button[name="login"]',
        'button[type="submit"]',
        'input[name="wp-submit"]',
        'input[type="submit"]',
        '.woocommerce-Button',
        'button.login',
        'button:has-text("Login")',
        'button:has-text("Log in")',
        'button:has-text("Se connecter")',
    ]

    if not await fill_field(page, username_selectors, USERNAME):
        print("Could not find username field.")
        return False
    if not await fill_field(page, password_selectors, PASSWORD):
        print("Could not find password field.")
        return False

    print("Filled in credentials, submitting...")

    if not await click_element(page, submit_selectors):
        print("Could not find submit button — trying Enter key.")
        await page.keyboard.press("Enter")

    try:
        await page.wait_for_load_state("load", timeout=20000)
    except PlaywrightTimeout:
        pass
    await page.wait_for_timeout(2000)

    current_url = page.url
    print(f"After login, current URL: {current_url}")

    if "login" in current_url.lower():
        error_text = await page.inner_text("body")
        if "incorrect" in error_text.lower() or "error" in error_text.lower():
            print("Login failed — check credentials or site may have changed.")
            return False

    print("Login appears successful.")
    return True


async def scroll_page(page):
    print("  Scrolling to load lazy content...")
    prev_height = 0
    for _ in range(50):
        await page.evaluate("window.scrollBy(0, 500)")
        await page.wait_for_timeout(300)
        height = await page.evaluate("document.body.scrollHeight")
        scroll_bottom = await page.evaluate("window.scrollY + window.innerHeight")
        if scroll_bottom >= height - 5:
            break
        if height == prev_height:
            break
        prev_height = height
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(500)


async def extract_lesson_html(page, lesson: dict) -> str:
    url = lesson["url"]
    print(f"\nNavigating to: {url}")
    await goto_reliable(page, url)
    await page.wait_for_timeout(2000)
    await scroll_page(page)

    best_html = ""
    best_selector = ""
    for selector in CONTENT_SELECTORS:
        try:
            element = await page.query_selector(selector)
            if element:
                html = await element.inner_html()
                if len(html.strip()) > 200 and (
                    not best_html or len(html) < len(best_html)
                ):
                    best_html = html
                    best_selector = selector
        except Exception:
            continue

    if best_html:
        print(f"  Content found with selector: {best_selector} ({len(best_html)} chars)")
        return best_html

    print("  Falling back to full page body extraction...")
    return await page.inner_html("body")


def resolve_image_url(base_url: str, src: str) -> str | None:
    src = src.strip()
    if not src or src.startswith("data:"):
        return None
    return urljoin(base_url, src)


def guess_extension(url: str) -> str:
    path = urlparse(url).path
    ext = Path(path).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}:
        return ext
    return ".jpg"


def strip_lazy_attrs(html: str) -> str:
    html = re.sub(r'\s(?:data-src|data-lazy-src|data-original|loading|decoding)=["\'][^"\']*["\']', "", html, flags=re.IGNORECASE)
    html = re.sub(r'\ssrcset=["\'][^"\']*["\']', "", html, flags=re.IGNORECASE)
    return html


async def download_images(context, html: str, page_url: str, assets_dir: Path) -> str:
    assets_dir.mkdir(parents=True, exist_ok=True)
    url_to_local: dict[str, str] = {}
    counter = 0

    async def local_path_for(url: str) -> str | None:
        nonlocal counter
        if url in url_to_local:
            return url_to_local[url]

        counter += 1
        ext = guess_extension(url)
        filename = f"img-{counter:03d}{ext}"
        dest = assets_dir / filename
        rel_path = str((assets_dir / filename).relative_to(OUTPUT_DIR)).replace("\\", "/")

        try:
            response = await context.request.get(url)
            if not response.ok:
                print(f"  Failed to download ({response.status}): {url}")
                return None
            dest.write_bytes(await response.body())
            url_to_local[url] = rel_path
            print(f"  Downloaded: {rel_path}")
            return rel_path
        except Exception as exc:
            print(f"  Error downloading {url}: {exc}")
            return None

    def replace_src(match: re.Match) -> str:
        prefix, src, suffix = match.groups()
        absolute = resolve_image_url(page_url, src)
        if not absolute:
            return match.group(0)
        local = url_to_local.get(absolute)
        if local is None:
            return match.group(0)
        return f'{prefix}{local}{suffix}'

    img_urls: list[str] = []
    for match in IMG_ATTR_PATTERN.finditer(html):
        absolute = resolve_image_url(page_url, match.group(2))
        if absolute:
            img_urls.append(absolute)
    for match in LAZY_SRC_PATTERN.finditer(html):
        absolute = resolve_image_url(page_url, match.group(1))
        if absolute:
            img_urls.append(absolute)

    unique_urls = []
    seen = set()
    for url in img_urls:
        if url not in seen:
            seen.add(url)
            unique_urls.append(url)

    print(f"  Found {len(unique_urls)} unique image URL(s)")
    for url in unique_urls:
        await local_path_for(url)

    updated = IMG_ATTR_PATTERN.sub(replace_src, html)

    def replace_lazy(match: re.Match) -> str:
        absolute = resolve_image_url(page_url, match.group(1))
        if not absolute or absolute not in url_to_local:
            return match.group(0)
        return f'src="{url_to_local[absolute]}"'

    updated = LAZY_SRC_PATTERN.sub(replace_lazy, updated)
    return strip_lazy_attrs(updated)


def build_html_document(lesson: dict, content_html: str) -> str:
    return HTML_TEMPLATE.format(
        title=escape(lesson["title"]),
        url=escape(lesson["url"]),
        content=content_html,
    )


async def save_lesson_html(context, lesson: dict, content_html: str):
    assets_dir = OUTPUT_DIR / "assets" / lesson["slug"]
    processed_html = await download_images(
        context, content_html, lesson["url"], assets_dir
    )

    if "content is protected" in processed_html.lower():
        print("  Warning: protected-content message found in extracted HTML.")

    document = build_html_document(lesson, processed_html)
    output_path = OUTPUT_DIR / lesson["filename"]
    output_path.write_text(document, encoding="utf-8")
    print(f"  Saved: {output_path} ({len(document)} chars)")


async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )
        page = await context.new_page()

        logged_in = await login(page)
        if not logged_in:
            print("Aborting — login failed.")
            await browser.close()
            sys.exit(1)

        for lesson in LESSONS:
            content_html = await extract_lesson_html(page, lesson)
            await save_lesson_html(context, lesson, content_html)

        await browser.close()
        print("\nDone! Files saved to:", OUTPUT_DIR)


if __name__ == "__main__":
    asyncio.run(main())
