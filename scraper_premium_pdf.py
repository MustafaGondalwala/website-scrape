"""
Premium Plan — PDF-only scrape
CO 1–20, CE 1–21, Expression écrite A/B, Expression orale A/B.
Images embedded in PDF; audio/video as links only. Temp HTML/JSON/assets deleted.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

BASE_URL = "https://tefcanada.info"
COURSE_URL = f"{BASE_URL}/courses/tef-canada-preparation-premium-plan/"
LOGIN_URL = f"{BASE_URL}/login/"
USERNAME = "sharma.vaibhav0433@gmail.com"
PASSWORD = "Rayat@2506"
TOTAL_QUESTIONS = 40
CO_EXAM_COUNT = 20
CE_EXAM_COUNT = 21

ROOT = Path(__file__).parent
PREMIUM = ROOT / "premium-plan"
CO_DIR = PREMIUM / "1-comprehension-orale"
CE_DIR = PREMIUM / "2-comprehension-ecrite"
EE_DIR = PREMIUM / "3-expression-ecrite"
EO_DIR = PREMIUM / "4-expression-orale"
WORK = PREMIUM / "_work"

LESSONS = [
    {
        "key": "ee-a",
        "url": f"{COURSE_URL}lessons/sujets-pour-expression-ecrite-section-a/",
        "title": "Sujets pour l'Expression écrite : Section A",
        "out_dir": EE_DIR,
        "pdf_name": "section-a.pdf",
    },
    {
        "key": "ee-b",
        "url": f"{COURSE_URL}lessons/sujets-pour-expression-ecrite-section-b/",
        "title": "Sujets pour l'Expression écrite : Section B",
        "out_dir": EE_DIR,
        "pdf_name": "section-b.pdf",
    },
    {
        "key": "eo-a",
        "url": f"{COURSE_URL}lessons/sujets-pour-expression-orale-section-a/",
        "title": "Sujets pour l'Expression orale : Section A",
        "out_dir": EO_DIR,
        "pdf_name": "section-a.pdf",
    },
    {
        "key": "eo-b",
        "url": f"{COURSE_URL}lessons/sujets-pour-expression-orale-section-b/",
        "title": "Sujets pour l'Expression orale : Section B",
        "out_dir": EO_DIR,
        "pdf_name": "section-b.pdf",
    },
]

CONTENT_SELECTORS = [
    # Prefer the lesson body (exclude course curriculum sidebar)
    ".content-item-summary",
    ".content-item-scrollable .content-item-summary",
    ".learn-press-content-item-summary",
    "#learn-press-lesson-content",
    ".lp-lesson-content",
    ".course-item-content .content-item-summary",
    ".learn-press-lesson-content",
    ".learn-press-content",
    ".lp-content",
    ".entry-content",
    "article",
]

EXTRACT_ALL_QUESTIONS_JS = """
() => {
  const getText = (el) => (el ? el.innerText.replace(/\\s+/g, ' ').trim() : '');
  const questions = [...document.querySelectorAll('.question')];

  return questions.map((block, idx) => {
    const titleEl = block.querySelector('.question-title, .quiz-question-title, h3, h4');
    let prompt = '';
    if (titleEl) {
      const clone = titleEl.cloneNode(true);
      clone.querySelectorAll('iframe, img, audio, video, source').forEach((el) => el.remove());
      prompt = getText(clone);
    }
    if (!prompt) {
      const firstLine = block.innerText.split('\\n').map(s => s.trim()).find(s => /^\\d+\\./.test(s));
      prompt = firstLine || '';
    }

    const imageUrls = [...block.querySelectorAll('img')]
      .map((img) => img.currentSrc || img.src)
      .filter((src) => src && !src.startsWith('data:'));

    const mediaHtml = imageUrls.length
      ? imageUrls.map((src) => `<img src="${src}" alt="">`).join('\\n')
      : '';

    let passage = '';
    for (const sel of ['.question-content', '.question-desc', '.quiz-question-content']) {
      const el = block.querySelector(sel);
      if (el) {
        passage = getText(el);
        if (passage.length > 10) break;
      }
    }

    const passageHtml = (() => {
      for (const sel of ['.question-content', '.question-desc', '.quiz-question-content']) {
        const el = block.querySelector(sel);
        if (el && el.innerHTML.trim().length > 20) return el.innerHTML;
      }
      return mediaHtml;
    })();

    const audioEl = block.querySelector('audio');
    const audioSrc =
      audioEl?.querySelector('source')?.src ||
      audioEl?.src ||
      block.querySelector('[data-audio] source, .lp-audio source')?.src ||
      '';

    const videoEl = block.querySelector('video');
    const videoSrc =
      videoEl?.querySelector('source')?.src ||
      videoEl?.src ||
      '';

    const iframeEl = block.querySelector(
      'iframe[src*="drive.google.com"], iframe[src*=".mp3"], iframe[src*="youtube"], iframe[src*="vimeo"]'
    );
    const iframeSrc = iframeEl?.src || '';

    const optionEls = [
      ...block.querySelectorAll(
        '.answer-options li, .question-options li, label.answer-option, .answer-option'
      ),
    ];
    const options = [];
    let correctIndex = -1;
    optionEls.forEach((el) => {
      const text = getText(el)
        .replace(/^\\s*[A-D][\\.\\)]\\s*/i, '')
        .replace(/^\\s*\\d+[\\.\\)]\\s*/, '')
        .trim();
      if (!text || options.includes(text)) return;
      const i = options.length;
      options.push(text);
      const cls = (el.className || '') + ' ' + (el.parentElement?.className || '');
      const style = window.getComputedStyle(el);
      const colors = style.borderColor + style.outlineColor + style.backgroundColor;
      if (/correct|right|true|answered/i.test(cls) ||
          /rgb\\(\\s*0,\\s*128|rgb\\(\\s*34,\\s*139|#008000|#22c55e|green/i.test(colors)) {
        correctIndex = i;
      }
    });

    let explanation = '';
    for (const sel of [
      '.question-explanation', '.answer-explanation', '.lp-answer-explanation',
      '.quiz-question-explanation', '.question-result',
    ]) {
      const el = block.querySelector(sel);
      if (el) {
        explanation = getText(el)
          .replace(/^Explanation:\\s*/i, '')
          .replace(/^Explication\\s*:\\s*/i, '')
          .trim();
        if (explanation.length > 10) break;
      }
    }
    if (!explanation) {
      const m = block.innerText.match(
        /Explanation:\\s*([\\s\\S]*?)(?=\\n\\d+\\/\\d+ point|\\nPoints|\\nScore|$)/i
      );
      if (m) explanation = m[1].trim();
    }

    return {
      number: idx + 1,
      prompt,
      passage,
      passageHtml,
      mediaHtml,
      imageUrls,
      audioSrc,
      videoSrc,
      iframeSrc,
      options,
      correctIndex,
      explanation,
    };
  });
}
"""

DISCOVER_QUIZZES_JS = """
(kind) => {
  const re = kind === 'CO'
    ? /CO\\s*[–-]\\s*Mock Exam/i
    : /CE\\s*[–-]\\s*Mock Exam/i;
  const links = [...document.querySelectorAll('li[data-item-type="lp_quiz"] a.course-item__link')];
  return links
    .map((a) => ({
      url: a.href,
      title: a.querySelector('.course-item-title')?.innerText.trim() || a.innerText.trim() || '',
    }))
    .filter((q) => re.test(q.title))
    .sort((a, b) => {
      const na = parseInt(a.title.match(/Mock Exam\\s+(\\d+)/i)?.[1] || '0', 10);
      const nb = parseInt(b.title.match(/Mock Exam\\s+(\\d+)/i)?.[1] || '0', 10);
      return na - nb;
    });
}
"""

QUIZ_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{
      font-family: Georgia, "Times New Roman", serif;
      line-height: 1.55;
      color: #222;
      margin: 0;
      padding: 1.5rem;
    }}
    .page {{ max-width: 820px; margin: 0 auto; }}
    header {{
      border-bottom: 2px solid #333;
      margin-bottom: 2rem;
      padding-bottom: 1rem;
    }}
    header h1 {{ margin: 0 0 0.4rem; font-size: 1.6rem; }}
    header p {{ margin: 0; color: #555; font-size: 0.9rem; }}
    .question {{
      page-break-inside: avoid;
      margin-bottom: 2rem;
      padding-bottom: 1.5rem;
      border-bottom: 1px solid #ddd;
    }}
    .question h2 {{ font-size: 1.15rem; margin: 0 0 0.75rem; color: #111; }}
    .prompt {{ font-weight: 600; margin: 0 0 0.75rem; }}
    .media-link {{
      color: #444;
      font-size: 0.95rem;
      margin: 0 0 0.75rem;
    }}
    .media-link a {{ color: #1a5fb4; word-break: break-all; }}
    .passage-html {{ margin: 0 0 1rem; }}
    .passage-html img {{ max-width: 100%; height: auto; }}
    .options {{ margin: 0 0 1rem; padding-left: 1.25rem; }}
    .options li {{ margin-bottom: 0.35rem; }}
    .options li.correct {{
      font-weight: bold;
      color: #0a6b0a;
      list-style-type: "✓ ";
    }}
    .transcription {{
      background: #eef6ff;
      border: 1px solid #b8d4f0;
      padding: 0.75rem 1rem;
      margin: 0 0 0.75rem;
      font-size: 0.95rem;
    }}
    .transcription strong {{ display: block; margin-bottom: 0.25rem; }}
    .explanation {{
      background: #fff8e6;
      border: 1px solid #e6d9a8;
      padding: 0.75rem 1rem;
      font-size: 0.95rem;
    }}
    .explanation strong {{ display: block; margin-bottom: 0.25rem; }}
  </style>
</head>
<body>
  <div class="page">
    <header>
      <h1>{title}</h1>
      <p>Source: {url}</p>
      <p>{question_count} questions</p>
    </header>
    <main>
{content}
    </main>
  </div>
</body>
</html>
"""

LESSON_HTML_TEMPLATE = """<!DOCTYPE html>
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
      margin: 0;
      padding: 1.5rem;
    }}
    .page {{ max-width: 900px; margin: 0 auto; }}
    header {{
      border-bottom: 2px solid #333;
      margin-bottom: 2rem;
      padding-bottom: 1rem;
    }}
    header h1 {{ margin: 0 0 0.4rem; font-size: 1.6rem; }}
    header p {{ margin: 0; color: #555; font-size: 0.9rem; }}
    main img {{
      max-width: 100%;
      height: auto;
      display: block;
      margin: 1rem auto;
    }}
    main figure {{ margin: 1.5rem 0; text-align: center; }}
  </style>
</head>
<body>
  <div class="page">
    <header>
      <h1>{title}</h1>
      <p>Source: {url}</p>
    </header>
    <main>
{content}
    </main>
  </div>
</body>
</html>
"""

IMG_ATTR_PATTERN = re.compile(
    r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'][^>]*>)',
    re.IGNORECASE | re.DOTALL,
)
LAZY_SRC_PATTERN = re.compile(
    r'\b(?:data-src|data-lazy-src|data-original)=["\']([^"\']+)["\']',
    re.IGNORECASE,
)


def ensure_dirs():
    for d in (CO_DIR, CE_DIR, EE_DIR, EO_DIR, WORK):
        d.mkdir(parents=True, exist_ok=True)


def static_co_quizzes() -> list[dict]:
    out = []
    for n in range(1, CO_EXAM_COUNT + 1):
        out.append(
            {
                "kind": "CO",
                "exam_num": n,
                "url": f"{COURSE_URL}quizzes/co-mock-exam-{n}/",
                "title": f"CO – Mock Exam {n}",
                "slug": f"co-mock-exam-{n}",
                "pdf_name": f"{n:02d}-co-mock-exam-{n}.pdf",
                "out_dir": CO_DIR,
            }
        )
    return out


def static_ce_quizzes() -> list[dict]:
    out = []
    for n in range(1, CE_EXAM_COUNT + 1):
        path = "ce-mock-exam-1-3/" if n == 1 else f"ce-mock-exam-{n}/"
        out.append(
            {
                "kind": "CE",
                "exam_num": n,
                "url": f"{COURSE_URL}quizzes/{path}",
                "title": f"CE – Mock Exam {n}",
                "slug": f"ce-mock-exam-{n}",
                "pdf_name": f"{n:02d}-ce-mock-exam-{n}.pdf",
                "out_dir": CE_DIR,
            }
        )
    return out


def quiz_from_discovery(kind: str, item: dict) -> dict | None:
    match = re.search(r"Mock Exam\s+(\d+)", item.get("title", ""), re.I)
    if not match:
        return None
    n = int(match.group(1))
    if kind == "CO":
        return {
            "kind": "CO",
            "exam_num": n,
            "url": item["url"],
            "title": item.get("title") or f"CO – Mock Exam {n}",
            "slug": f"co-mock-exam-{n}",
            "pdf_name": f"{n:02d}-co-mock-exam-{n}.pdf",
            "out_dir": CO_DIR,
        }
    return {
        "kind": "CE",
        "exam_num": n,
        "url": item["url"],
        "title": item.get("title") or f"CE – Mock Exam {n}",
        "slug": f"ce-mock-exam-{n}",
        "pdf_name": f"{n:02d}-ce-mock-exam-{n}.pdf",
        "out_dir": CE_DIR,
    }


async def goto_reliable(page, url: str):
    try:
        await page.goto(url, wait_until="load", timeout=45000)
    except PlaywrightTimeout:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)


async def fill_field(page, selectors: list, value: str) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            await el.fill("")
            await el.type(value, delay=20)
            return True
    return False


async def click_element(page, selectors: list) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            return True
    return False


async def wait_out_cloudflare(page, timeout_s: int = 60) -> bool:
    """Wait until Cloudflare interstitial goes away (real Chrome usually clears it)."""
    deadline = timeout_s
    elapsed = 0
    while elapsed < deadline:
        title = (await page.title()).lower()
        body = (await page.inner_text("body")).lower()[:400]
        if "just a moment" not in title and "performing security verification" not in body:
            return True
        await page.wait_for_timeout(2000)
        elapsed += 2
        print(f"  Waiting for Cloudflare... {elapsed}s")
    return False


async def login(page) -> bool:
    print(f"Navigating to login: {LOGIN_URL}")
    await goto_reliable(page, LOGIN_URL)
    if not await wait_out_cloudflare(page):
        print("Cloudflare challenge did not clear.")
        return False
    await page.wait_for_timeout(1000)

    # Already logged in?
    body = (await page.inner_text("body")).lower()
    if "log out" in body or "logout" in body or "my account" in body:
        if "username or email" not in body:
            print("Already logged in.")
            return True

    if not await fill_field(
        page,
        ['input[name="username"]', 'input[name="log"]', 'input[type="email"]', '#username', '#user_login'],
        USERNAME,
    ):
        print("Could not find username field.")
        return False
    if not await fill_field(
        page,
        ['input[name="password"]', 'input[name="pwd"]', 'input[type="password"]', '#password', '#user_pass'],
        PASSWORD,
    ):
        print("Could not find password field.")
        return False

    print("Submitting login...")
    if not await click_element(
        page,
        [
            'button[name="login"]',
            'button[type="submit"]',
            'input[type="submit"]',
            '.woocommerce-Button',
            'button:has-text("Log in")',
            'button:has-text("Login")',
        ],
    ):
        await page.keyboard.press("Enter")

    try:
        await page.wait_for_load_state("load", timeout=20000)
    except PlaywrightTimeout:
        pass
    await page.wait_for_timeout(2500)
    await wait_out_cloudflare(page, timeout_s=30)
    print(f"After login: {page.url}")
    if "login" in page.url.lower():
        user_field = await page.query_selector('input[name="username"], #username')
        if user_field and await user_field.is_visible():
            print("Still on login page — login may have failed.")
            return False
    # Confirm session on course page
    await goto_reliable(page, COURSE_URL)
    await wait_out_cloudflare(page, timeout_s=30)
    body = (await page.inner_text("body")).lower()
    if "content is protected" in body and "mock exam" not in body:
        print("Login did not unlock course content.")
        return False
    print(f"Course page OK: {page.url}")
    return True


async def dismiss_overlays(page):
    await page.evaluate(
        """() => {
          document.querySelectorAll(
            '.gtranslate_wrapper, #gt_float_wrapper, #gt-wrapper-82035950, .gt_float_switcher'
          ).forEach(el => el.remove());
        }"""
    )


async def discover_quizzes(page, kind: str, expected: int, fallback) -> list[dict]:
    print(f"\nDiscovering {kind} quizzes from course page...")
    await goto_reliable(page, COURSE_URL)
    await page.wait_for_timeout(2000)
    await dismiss_overlays(page)
    items = await page.evaluate(DISCOVER_QUIZZES_JS, kind)
    quizzes = []
    for item in items:
        cfg = quiz_from_discovery(kind, item)
        if cfg:
            quizzes.append(cfg)
    if len(quizzes) >= expected:
        print(f"  Found {len(quizzes)} {kind} quizzes.")
        return quizzes[:expected]
    print(f"  Discovery found {len(quizzes)}; using static fallback.")
    return fallback()


def split_transcription(explanation: str) -> tuple[str, str]:
    if not explanation:
        return "", ""
    match = re.search(
        r"Transcription\s*:\s*(.+?)(?:\s*(?:Explanation|Explication)\s*:|$)",
        explanation,
        re.I | re.S,
    )
    if match:
        transcription = match.group(1).strip()
        remaining = re.sub(
            r"Transcription\s*:\s*.+",
            "",
            explanation,
            flags=re.I | re.S,
        ).strip()
        remaining = re.sub(
            r"^(Explanation|Explication)\s*:\s*", "", remaining, flags=re.I
        ).strip()
        return transcription, remaining
    return "", explanation


def guess_extension(url: str) -> str:
    ext = Path(urlparse(url).path).suffix.lower()
    return ext if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"} else ".jpg"


async def download_images_in_html(
    context, html: str, page_url: str, assets_dir: Path, prefix: str = "img"
) -> str:
    if not html:
        return html
    assets_dir.mkdir(parents=True, exist_ok=True)
    counter = 0
    result = html
    for match in list(IMG_ATTR_PATTERN.finditer(html)):
        src = match.group(2)
        if src.startswith("data:") or src.startswith("file:"):
            continue
        absolute = urljoin(page_url, src)
        counter += 1
        ext = guess_extension(absolute)
        filename = f"{prefix}-{counter:03d}{ext}"
        dest = assets_dir / filename
        try:
            resp = await context.request.get(absolute)
            if resp.ok:
                dest.write_bytes(await resp.body())
                rel = f"assets/{filename}"
                result = result.replace(
                    match.group(0), match.group(1) + rel + match.group(3), 1
                )
        except Exception:
            pass
    return result


async def ensure_logged_in(page) -> bool:
    """Re-login if session dropped (Login CTA / protected content)."""
    body = (await page.inner_text("body")).lower()
    needs = (
        "content is protected" in body
        or ("login ➔" in body and "log out" not in body and "logout" not in body)
        or ("username or email" in body and "password" in body and page.url.rstrip("/").endswith("login"))
    )
    if not needs:
        # Also detect header Login when not on quiz content
        login_link = await page.query_selector('a:has-text("Login")')
        review = await page.query_selector('button:has-text("Review"), a:has-text("Review")')
        start = await page.query_selector('button:has-text("Start"), a:has-text("Start")')
        if login_link and await login_link.is_visible() and not review and not start:
            # Could still be logged-out course overview
            if "this content is protected" in body or "this content" in body[:2000]:
                needs = True
    if not needs:
        return True
    print("  Session missing — re-logging in...")
    return await login(page)


async def goto_quiz(page, url: str):
    last_err = None
    for attempt in range(3):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await wait_out_cloudflare(page, timeout_s=45)
            return
        except Exception as exc:
            last_err = exc
            print(f"  Navigation retry {attempt + 1}/3: {exc}")
            await page.wait_for_timeout(2000)
    raise RuntimeError(f"Navigation failed: {last_err}")


async def open_quiz(page, quiz: dict):
    print(f"\nOpening {quiz['title']}")
    print(f"  URL: {quiz['url']}")
    await goto_quiz(page, quiz["url"])
    await page.wait_for_timeout(1500)
    await dismiss_overlays(page)

    if not await ensure_logged_in(page):
        raise RuntimeError(f"{quiz['title']}: re-login failed")
    # Re-open after re-login
    if "login" in page.url.lower() or "content is protected" in (await page.inner_text("body")).lower():
        await goto_quiz(page, quiz["url"])
        await page.wait_for_timeout(1500)
        await dismiss_overlays(page)

    body = (await page.inner_text("body")).lower()
    if "content is protected" in body:
        raise RuntimeError(f"{quiz['title']}: content is protected")

    # Prefer Review only. Continue is OK for in-progress. Avoid Start/Retake
    # unless there is no Review (never completed) — then Start once to extract Qs.
    clicked = False
    for sel in [
        'button:has-text("Review")',
        'a:has-text("Review")',
        'button:has-text("Continue")',
        'a:has-text("Continue")',
    ]:
        el = await page.query_selector(sel)
        if el and await el.is_visible():
            print(f"  Clicking: {sel}")
            await page.evaluate("(el) => el.click()", el)
            await page.wait_for_timeout(3000)
            await dismiss_overlays(page)
            clicked = True
            break

    if not clicked:
        for sel in [
            'button:has-text("Start")',
            'a:has-text("Start")',
            '.start-quiz',
            '.lp-button-start',
        ]:
            el = await page.query_selector(sel)
            if el and await el.is_visible():
                print(f"  No Review — clicking Start to extract questions (answers blank)")
                try:
                    async with page.expect_navigation(timeout=15000, wait_until="domcontentloaded"):
                        await el.click()
                except Exception:
                    try:
                        await el.click()
                    except Exception:
                        await page.evaluate("(el) => el.click()", el)
                try:
                    await page.wait_for_load_state("domcontentloaded", timeout=15000)
                except PlaywrightTimeout:
                    pass
                await page.wait_for_timeout(2500)
                await dismiss_overlays(page)
                await expand_all_quiz_questions(page)
                break


async def expand_all_quiz_questions(page):
    """If quiz shows one question at a time, click Next until all are in DOM or we loop."""
    for _ in range(45):
        try:
            count = await page.evaluate("() => document.querySelectorAll('.question').length")
        except Exception:
            await page.wait_for_timeout(1000)
            continue
        if count >= TOTAL_QUESTIONS:
            break
        # Some LearnPress UIs load all questions in review/result; in take mode try Next
        nxt = await page.query_selector(
            'button:has-text("Next"), a:has-text("Next"), .lp-button-next, button.button-next-question'
        )
        if not nxt or not await nxt.is_visible():
            # Try showing hint/nav that reveals more
            break
        try:
            await nxt.click()
        except Exception:
            await page.evaluate("(el) => el.click()", nxt)
        await page.wait_for_timeout(900)


def build_question_html(q: dict) -> str:
    parts = ['<section class="question">', f'<h2>Question {q["number"]}</h2>']
    if q.get("prompt"):
        parts.append(f'<p class="prompt">{escape(q["prompt"])}</p>')
    if q.get("passage_html"):
        parts.append(f'<div class="passage-html">{q["passage_html"]}</div>')
    if q.get("audio_url"):
        url = escape(q["audio_url"])
        parts.append(
            f'<p class="media-link"><strong>Audio link:</strong> '
            f'<a href="{url}">{url}</a></p>'
        )
    if q.get("video_url"):
        url = escape(q["video_url"])
        parts.append(
            f'<p class="media-link"><strong>Video link:</strong> '
            f'<a href="{url}">{url}</a></p>'
        )
    if q.get("options"):
        parts.append('<ol class="options">')
        for i, opt in enumerate(q["options"]):
            cls = ' class="correct"' if i == q.get("correct_index", -1) else ""
            label = escape(opt)
            if cls:
                label += " (Correct)"
            parts.append(f"<li{cls}>{label}</li>")
        parts.append("</ol>")
    if q.get("correct_text"):
        parts.append(
            f'<p><strong>Correct answer:</strong> {escape(q["correct_text"])}</p>'
        )
    if q.get("transcription"):
        parts.append(
            f'<div class="transcription"><strong>Transcription:</strong> '
            f'{escape(q["transcription"])}</div>'
        )
    if q.get("explanation"):
        parts.append(
            f'<div class="explanation"><strong>Explanation:</strong> '
            f'{escape(q["explanation"])}</div>'
        )
    parts.append("</section>")
    return "\n".join(parts)


def build_quiz_document(quiz: dict, questions: list[dict]) -> str:
    content = "\n".join(build_question_html(q) for q in questions)
    return QUIZ_HTML_TEMPLATE.format(
        title=escape(quiz["title"]),
        url=escape(quiz["url"]),
        question_count=len(questions),
        content=content,
    )


async def export_pdf(page, html_path: Path, pdf_path: Path):
    await page.goto(html_path.as_uri(), wait_until="load", timeout=120000)
    await page.emulate_media(media="print")
    await page.pdf(
        path=str(pdf_path),
        format="A4",
        print_background=True,
        margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
    )


def cleanup_work(work_dir: Path):
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)


async def scrape_quiz(page, context, quiz: dict) -> list[dict]:
    await open_quiz(page, quiz)
    work_dir = WORK / quiz["slug"]
    work_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = work_dir / "assets"

    raw = await page.evaluate(EXTRACT_ALL_QUESTIONS_JS)
    print(f"  Found {len(raw)} questions in DOM")
    if not raw:
        raise RuntimeError(f"{quiz['title']}: no questions found")

    questions = []
    for q in raw:
        num = q["number"]
        html_source = q.get("mediaHtml") or q.get("passageHtml") or ""
        local_html = await download_images_in_html(
            context, html_source, quiz["url"], assets_dir, prefix=f"q{num:02d}"
        )
        transcription, explanation = split_transcription(q.get("explanation") or "")
        correct_index = q.get("correctIndex", -1)
        correct_text = ""
        if correct_index >= 0 and q.get("options") and correct_index < len(q["options"]):
            correct_text = q["options"][correct_index]

        audio_url = q.get("audioSrc") or ""
        video_url = q.get("videoSrc") or ""
        iframe = q.get("iframeSrc") or ""
        if not audio_url and iframe and (".mp3" in iframe or "drive.google.com" in iframe):
            audio_url = iframe
        if not video_url and iframe and ("youtube" in iframe or "vimeo" in iframe):
            video_url = iframe

        questions.append(
            {
                "number": num,
                "prompt": q.get("prompt") or "",
                "passage": q.get("passage") or "",
                "passage_html": local_html,
                "options": q.get("options") or [],
                "correct_index": correct_index,
                "correct_text": correct_text,
                "transcription": transcription,
                "explanation": explanation,
                "audio_url": audio_url,
                "video_url": video_url,
            }
        )
    return questions


async def process_quiz(page, context, quiz: dict, skip_existing: bool) -> bool:
    pdf_path = quiz["out_dir"] / quiz["pdf_name"]
    if skip_existing and pdf_path.exists() and pdf_path.stat().st_size > 1000:
        print(f"\nSkipping {quiz['title']} (exists: {pdf_path.name})")
        return True

    work_dir = WORK / quiz["slug"]
    try:
        questions = await scrape_quiz(page, context, quiz)
        html_path = work_dir / f"{quiz['slug']}.html"
        html_path.write_text(build_quiz_document(quiz, questions), encoding="utf-8")
        quiz["out_dir"].mkdir(parents=True, exist_ok=True)
        await export_pdf(page, html_path, pdf_path)
        size_kb = pdf_path.stat().st_size // 1024
        with_ans = sum(1 for q in questions if q.get("correct_text"))
        with_audio = sum(1 for q in questions if q.get("audio_url"))
        with_trans = sum(1 for q in questions if q.get("transcription"))
        print(f"  Saved PDF: {pdf_path} ({size_kb} KB)")
        print(
            f"  Stats: {len(questions)} Q | answers {with_ans} | "
            f"audio {with_audio} | transcriptions {with_trans}"
        )
        return True
    except Exception as exc:
        print(f"  FAILED: {exc}")
        return False
    finally:
        cleanup_work(work_dir)


async def scroll_page(page):
    prev = 0
    for _ in range(80):
        await page.evaluate("window.scrollBy(0, 800)")
        await page.wait_for_timeout(250)
        height = await page.evaluate("document.body.scrollHeight")
        bottom = await page.evaluate("window.scrollY + window.innerHeight")
        if bottom >= height - 5 or height == prev:
            break
        prev = height
    await page.evaluate("window.scrollTo(0, 0)")
    await page.wait_for_timeout(400)


async def extract_lesson_html(page, lesson: dict) -> str:
    print(f"\nOpening lesson: {lesson['title']}")
    await goto_reliable(page, lesson["url"])
    await wait_out_cloudflare(page, timeout_s=45)
    await page.wait_for_timeout(2000)
    await dismiss_overlays(page)
    if not await ensure_logged_in(page):
        raise RuntimeError(f"{lesson['title']}: re-login failed")
    if "login" in page.url.lower() or "content is protected" in (await page.inner_text("body")).lower():
        await goto_reliable(page, lesson["url"])
        await wait_out_cloudflare(page, timeout_s=45)
        await page.wait_for_timeout(2000)
    await scroll_page(page)

    body = (await page.inner_text("body")).lower()
    if "content is protected" in body:
        raise RuntimeError(f"{lesson['title']}: content is protected")

    # First match in CONTENT_SELECTORS wins (ordered by preference)
    for sel in CONTENT_SELECTORS:
        el = await page.query_selector(sel)
        if not el:
            continue
        html = await el.inner_html()
        if len(html.strip()) < 500:
            continue
        # Skip containers that are mostly the curriculum list
        text = await el.inner_text()
        if text.count("Mock Exam") > 10 and "Sujets" not in text[:500]:
            continue
        print(f"  Content via {sel} ({len(html)} chars)")
        return html

    print("  Falling back to body extraction")
    return await page.inner_html("body")


def strip_lazy_attrs(html: str) -> str:
    html = re.sub(
        r'\s(?:data-src|data-lazy-src|data-original|loading|decoding)=["\'][^"\']*["\']',
        "",
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(r'\ssrcset=["\'][^"\']*["\']', "", html, flags=re.IGNORECASE)
    return html


async def download_lesson_images(
    context, html: str, page_url: str, assets_dir: Path
) -> str:
    assets_dir.mkdir(parents=True, exist_ok=True)
    url_to_local: dict[str, str] = {}
    counter = 0

    urls: list[str] = []
    for match in IMG_ATTR_PATTERN.finditer(html):
        src = match.group(2).strip()
        if src and not src.startswith("data:"):
            urls.append(urljoin(page_url, src))
    for match in LAZY_SRC_PATTERN.finditer(html):
        src = match.group(1).strip()
        if src and not src.startswith("data:"):
            urls.append(urljoin(page_url, src))

    unique = []
    seen = set()
    for u in urls:
        if u not in seen:
            seen.add(u)
            unique.append(u)
    print(f"  Downloading {len(unique)} images...")

    for url in unique:
        counter += 1
        ext = guess_extension(url)
        filename = f"img-{counter:03d}{ext}"
        dest = assets_dir / filename
        try:
            resp = await context.request.get(url)
            if resp.ok:
                dest.write_bytes(await resp.body())
                url_to_local[url] = f"assets/{filename}"
                if counter % 50 == 0:
                    print(f"    ...{counter}/{len(unique)}")
        except Exception:
            pass

    def replace_src(match: re.Match) -> str:
        prefix, src, suffix = match.groups()
        absolute = urljoin(page_url, src.strip())
        local = url_to_local.get(absolute)
        if not local:
            return match.group(0)
        return f"{prefix}{local}{suffix}"

    updated = IMG_ATTR_PATTERN.sub(replace_src, html)

    def replace_lazy(match: re.Match) -> str:
        absolute = urljoin(page_url, match.group(1).strip())
        local = url_to_local.get(absolute)
        if not local:
            return match.group(0)
        return f'src="{local}"'

    updated = LAZY_SRC_PATTERN.sub(replace_lazy, updated)
    print(f"  Downloaded {len(url_to_local)}/{len(unique)} images")
    return strip_lazy_attrs(updated)


async def process_lesson(page, context, lesson: dict, skip_existing: bool) -> bool:
    pdf_path = lesson["out_dir"] / lesson["pdf_name"]
    if skip_existing and pdf_path.exists() and pdf_path.stat().st_size > 1000:
        print(f"\nSkipping {lesson['title']} (exists: {pdf_path.name})")
        return True

    work_dir = WORK / lesson["key"]
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        content = await extract_lesson_html(page, lesson)
        local = await download_lesson_images(
            context, content, lesson["url"], work_dir / "assets"
        )
        html_path = work_dir / f"{lesson['key']}.html"
        html_path.write_text(
            LESSON_HTML_TEMPLATE.format(
                title=escape(lesson["title"]),
                url=escape(lesson["url"]),
                content=local,
            ),
            encoding="utf-8",
        )
        lesson["out_dir"].mkdir(parents=True, exist_ok=True)
        await export_pdf(page, html_path, pdf_path)
        print(f"  Saved PDF: {pdf_path} ({pdf_path.stat().st_size // 1024} KB)")
        return True
    except Exception as exc:
        print(f"  FAILED: {exc}")
        return False
    finally:
        cleanup_work(work_dir)


def parse_args():
    p = argparse.ArgumentParser(description="Premium Plan PDF-only scrape")
    p.add_argument("--pilot", action="store_true", help="Only CO1 + CE1")
    p.add_argument("--quizzes-only", action="store_true")
    p.add_argument("--lessons-only", action="store_true")
    p.add_argument("--co", type=int, nargs="*", help="CO exam numbers")
    p.add_argument("--ce", type=int, nargs="*", help="CE exam numbers")
    p.add_argument("--lessons", nargs="*", help="Lesson keys: ee-a ee-b eo-a eo-b")
    p.add_argument("--skip-existing", action="store_true")
    p.add_argument("--headed", action="store_true")
    return p.parse_args()


async def main():
    args = parse_args()
    ensure_dirs()

    profile_dir = ROOT / ".chrome-tef-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        # Real Chrome + persistent profile clears Cloudflare; headless Chromium does not.
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            channel="chrome",
            headless=False,
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else await context.new_page()

        if not await login(page):
            await context.close()
            sys.exit(1)

        ok = 0
        failed = []

        do_quizzes = not args.lessons_only
        do_lessons = not args.quizzes_only

        if args.pilot:
            do_lessons = False
            co_nums = {1}
            ce_nums = {1}
        else:
            co_nums = set(args.co) if args.co is not None else set(range(1, CO_EXAM_COUNT + 1))
            ce_nums = set(args.ce) if args.ce is not None else set(range(1, CE_EXAM_COUNT + 1))

        if do_quizzes:
            co_all = await discover_quizzes(page, "CO", CO_EXAM_COUNT, static_co_quizzes)
            ce_all = await discover_quizzes(page, "CE", CE_EXAM_COUNT, static_ce_quizzes)
            co_sel = [q for q in co_all if q["exam_num"] in co_nums]
            ce_sel = [q for q in ce_all if q["exam_num"] in ce_nums]
            if args.co is not None and len(args.co) == 0:
                co_sel = []
            if args.ce is not None and len(args.ce) == 0:
                ce_sel = []

            print(f"\nWill scrape {len(co_sel)} CO + {len(ce_sel)} CE quizzes")
            for quiz in co_sel + ce_sel:
                if await process_quiz(page, context, quiz, args.skip_existing):
                    ok += 1
                else:
                    failed.append(quiz["slug"])

        if do_lessons:
            lesson_keys = (
                set(args.lessons) if args.lessons is not None else {l["key"] for l in LESSONS}
            )
            lessons = [l for l in LESSONS if l["key"] in lesson_keys]
            print(f"\nWill scrape {len(lessons)} lessons")
            for lesson in lessons:
                if await process_lesson(page, context, lesson, args.skip_existing):
                    ok += 1
                else:
                    failed.append(lesson["key"])

        cleanup_work(WORK)
        await context.close()
        print(f"\n{'=' * 60}")
        print(f"Done. Succeeded: {ok}. Failed: {failed or 'none'}")
        print(f"Output: {PREMIUM}")


if __name__ == "__main__":
    asyncio.run(main())
