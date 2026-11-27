"""
TEF Canada Lesson Content Downloader
Downloads protected lesson pages after authenticated login.
"""

import asyncio
import re
import sys
from pathlib import Path

from markdownify import markdownify as md
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout

LOGIN_URL = "https://tefcanada.ca/login/"
USERNAME = "amritpal.anand@gmail.com"
PASSWORD = "Amrit6104$$"

LESSONS = [
    {
        "url": "https://tefcanada.ca/courses/tef-canada-preparation-premium-plan/lessons/sujets-pour-expression-ecrite-section-a/",
        "filename": "expression-ecrite-section-a.md",
        "title": "Sujets pour l'Expression écrite : Section A",
    },
    {
        "url": "https://tefcanada.ca/courses/tef-canada-preparation-premium-plan/lessons/sujets-pour-expression-ecrite-section-b/",
        "filename": "expression-ecrite-section-b.md",
        "title": "Sujets pour l'Expression écrite : Section B",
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


def clean_markdown(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = text.strip()
    return text


async def goto_reliable(page, url: str):
    """Navigate with fallback: try 'load', then 'domcontentloaded'."""
    try:
        await page.goto(url, wait_until="load", timeout=45000)
    except PlaywrightTimeout:
        print(f"  'load' timed out, retrying with 'domcontentloaded'...")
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


async def extract_lesson_content(page, lesson: dict) -> str:
    url = lesson["url"]
    print(f"\nNavigating to: {url}")
    await goto_reliable(page, url)
    await page.wait_for_timeout(2000)

    for selector in CONTENT_SELECTORS:
        try:
            element = await page.query_selector(selector)
            if element:
                html = await element.inner_html()
                if len(html.strip()) > 200:
                    print(f"  Content found with selector: {selector} ({len(html)} chars)")
                    return html
        except Exception:
            continue

    print("  Falling back to full page body extraction...")
    html = await page.inner_html("body")
    return html


async def save_lesson(lesson: dict, html: str):
    markdown = md(html, heading_style="ATX", bullets="-")
    markdown = clean_markdown(markdown)

    header = f"# {lesson['title']}\n\nSource: {lesson['url']}\n\n---\n\n"
    full_content = header + markdown

    output_path = OUTPUT_DIR / lesson["filename"]
    output_path.write_text(full_content, encoding="utf-8")
    print(f"  Saved: {output_path} ({len(full_content)} chars)")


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
            html = await extract_lesson_content(page, lesson)
            await save_lesson(lesson, html)

        await browser.close()
        print("\nDone! Files saved to:", OUTPUT_DIR)


if __name__ == "__main__":
    asyncio.run(main())
