"""
CO 2026 Listening + CE 2026 Reading — PDF-only scrape
Two folders under 2026-exports/. Images in PDF; audio as links only.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import sys
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

BASE_URL = "https://tefcanada.info"
LOGIN_URL = f"{BASE_URL}/login/"
USERNAME = "Pavittarbir2299@gmail.com"
PASSWORD = "Brampton@123"

LISTENING_COURSE = f"{BASE_URL}/courses/tef-listening-questions-canada-2026/"
READING_COURSE = f"{BASE_URL}/courses/tef-canada-reading-questions-2026/"

ROOT = Path(__file__).parent
EXPORT = ROOT / "2026-exports"
LISTEN_DIR = EXPORT / "1-listening-co-2026"
READ_DIR = EXPORT / "2-reading-ce-2026"
WORK = EXPORT / "_work"
PROFILE = ROOT / ".chrome-2026-profile"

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
      const firstLine = block.innerText.split('\\n').map(s => s.trim()).find(s => /^\\d+/.test(s));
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

    const iframeEl = block.querySelector(
      'iframe[src*="drive.google.com"], iframe[src*=".mp3"], iframe[src*="youtube"]'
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
      iframeSrc,
      options,
      correctIndex,
      explanation,
    };
  });
}
"""

DISCOVER_QUIZZES_JS = """
() => {
  const links = [...document.querySelectorAll('li[data-item-type="lp_quiz"] a.course-item__link')];
  return links.map((a) => ({
    url: a.href,
    title: (a.querySelector('.course-item-title')?.innerText || a.innerText || '').trim(),
  })).filter((q) => q.url.includes('/quizzes/'));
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
    .media-link {{ color: #444; font-size: 0.95rem; margin: 0 0 0.75rem; }}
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

IMG_ATTR_PATTERN = re.compile(
    r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'][^>]*>)',
    re.IGNORECASE | re.DOTALL,
)


def ensure_dirs():
    for d in (LISTEN_DIR, READ_DIR, WORK):
        d.mkdir(parents=True, exist_ok=True)


def slug_from_url(url: str) -> str:
    name = Path(urlparse(url).path.rstrip("/")).name
    return name or "quiz"


def sort_listening(items: list[dict]) -> list[dict]:
    def key(item):
        m = re.search(r"Part\s+(\d+)", item.get("title", ""), re.I)
        if m:
            return (1, int(m.group(1)))
        if re.search(r"Listening|2026", item.get("title", ""), re.I) and not re.search(
            r"Part", item.get("title", ""), re.I
        ):
            return (0, 0)
        return (2, item.get("title", ""))

    return sorted(items, key=key)


def sort_reading(items: list[dict]) -> list[dict]:
    def key(item):
        title = item.get("title", "")
        m = re.search(r"Part\s+(\d+)", title, re.I)
        if m:
            return (1, int(m.group(1)))
        if re.search(r"Reading Practice|Reading Questions", title, re.I):
            return (0, 0)
        return (2, title)

    return sorted(items, key=key)


def make_quiz(kind: str, exam_num: int, url: str, title: str) -> dict:
    slug = slug_from_url(url)
    if kind == "listening":
        out_dir = LISTEN_DIR
        pdf_name = f"{exam_num:02d}-{slug}.pdf"
    else:
        out_dir = READ_DIR
        pdf_name = f"{exam_num:02d}-{slug}.pdf"
    return {
        "kind": kind,
        "exam_num": exam_num,
        "url": url,
        "title": title,
        "slug": slug,
        "pdf_name": pdf_name,
        "out_dir": out_dir,
    }


def static_listening() -> list[dict]:
    paths = [
        ("tef-2026-personalized-listening-quiz/", "TEF Listening Questions – 2026"),
        ("co-2026-part-2/", "CO 2026 – Part 2"),
        ("co-2026-part-3/", "CO 2026 – Part 3"),
        ("co-2026-part-4/", "CO 2026 – Part 4"),
        ("co-2026-part-5/", "CO 2026 – Part 5"),
        ("co-2026-part-6/", "CO 2026 – Part 6"),
        ("co-2026-part-7/", "CO 2026 – Part 7"),
        ("co-2026-part-8/", "CO 2026 – Part 8"),
        ("co-2026-part-9/", "CO 2026 – Part 9"),
        ("co-2026-part-10/", "CO 2026 – Part 10"),
        ("co-2026-part-11/", "CO 2026 – Part 11"),
        ("co-2026-part-12/", "CO 2026 – Part 12"),
    ]
    return [
        make_quiz("listening", i, f"{LISTENING_COURSE}quizzes/{path}", title)
        for i, (path, title) in enumerate(paths, start=1)
    ]


def static_reading() -> list[dict]:
    paths = [
        ("tef-reading-practice-2026/", "TEF Reading Practice – 2026"),
        ("ce-2026-part-2/", "CE 2026 – Part 2"),
        ("ce-2026-part-3/", "CE 2026 – Part 3"),
        ("ce-2026-part-4/", "CE 2026 – Part 4"),
    ]
    return [
        make_quiz("reading", i, f"{READING_COURSE}quizzes/{path}", title)
        for i, (path, title) in enumerate(paths, start=1)
    ]


async def goto_reliable(page, url: str):
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except PlaywrightTimeout:
        await page.goto(url, wait_until="load", timeout=30000)


async def wait_out_cloudflare(page, timeout_s: int = 60) -> bool:
    elapsed = 0
    while elapsed < timeout_s:
        title = (await page.title()).lower()
        body = (await page.inner_text("body")).lower()[:400]
        if "just a moment" not in title and "performing security verification" not in body:
            return True
        await page.wait_for_timeout(2000)
        elapsed += 2
        print(f"  Waiting for Cloudflare... {elapsed}s")
    return False


async def fill_field(page, selectors: list, value: str) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            await el.fill("")
            await el.type(value, delay=15)
            return True
    return False


async def click_element(page, selectors: list) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            return True
    return False


async def login(page, verify_url: str) -> bool:
    print(f"Navigating to login: {LOGIN_URL}")
    await goto_reliable(page, LOGIN_URL)
    if not await wait_out_cloudflare(page):
        print("Cloudflare did not clear.")
        return False
    await page.wait_for_timeout(800)

    body = (await page.inner_text("body")).lower()
    if ("log out" in body or "logout" in body or "profile" in body) and "username or email" not in body:
        print("Already logged in.")
    else:
        if not await fill_field(
            page,
            ['input[name="username"]', 'input[name="log"]', '#username', 'input[type="email"]'],
            USERNAME,
        ):
            print("Could not find username field.")
            return False
        if not await fill_field(
            page,
            ['input[name="password"]', 'input[name="pwd"]', '#password', 'input[type="password"]'],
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
                'button:has-text("Log in")',
                'button:has-text("Login")',
            ],
        ):
            await page.keyboard.press("Enter")
        try:
            await page.wait_for_load_state("load", timeout=20000)
        except PlaywrightTimeout:
            pass
        await page.wait_for_timeout(2000)
        await wait_out_cloudflare(page, 30)

    await goto_reliable(page, verify_url)
    await wait_out_cloudflare(page, 30)
    body = (await page.inner_text("body")).lower()
    if "content is protected" in body and "part" not in body and "quiz" not in body:
        print("Login did not unlock course.")
        return False
    print(f"Course OK: {page.url}")
    return True


async def dismiss_overlays(page):
    await page.evaluate(
        """() => {
          document.querySelectorAll(
            '.gtranslate_wrapper, #gt_float_wrapper, .gt_float_switcher'
          ).forEach(el => el.remove());
        }"""
    )


async def ensure_logged_in(page, verify_url: str) -> bool:
    body = (await page.inner_text("body")).lower()
    if "content is protected" in body or (
        "login ➔" in body and "log out" not in body and "logout" not in body
    ):
        print("  Session missing — re-login...")
        return await login(page, verify_url)
    return True


async def discover_course(page, course_url: str, kind: str) -> list[dict]:
    print(f"\nDiscovering {kind} quizzes: {course_url}")
    await goto_reliable(page, course_url)
    await wait_out_cloudflare(page, 45)
    await page.wait_for_timeout(1500)
    await dismiss_overlays(page)
    if not await ensure_logged_in(page, course_url):
        raise RuntimeError("re-login failed during discovery")
    await goto_reliable(page, course_url)
    await page.wait_for_timeout(1500)

    items = await page.evaluate(DISCOVER_QUIZZES_JS)
    if kind == "listening":
        items = sort_listening(items)
        fallback = static_listening
        expected = 12
    else:
        items = sort_reading(items)
        fallback = static_reading
        expected = 4

    quizzes = []
    for i, item in enumerate(items, start=1):
        quizzes.append(make_quiz(kind, i, item["url"], item["title"] or f"{kind} {i}"))

    if len(quizzes) >= expected:
        print(f"  Found {len(quizzes)} quizzes.")
        return quizzes[: max(expected, len(quizzes))]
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
        remaining = re.sub(r"Transcription\s*:\s*.+", "", explanation, flags=re.I | re.S).strip()
        remaining = re.sub(r"^(Explanation|Explication)\s*:\s*", "", remaining, flags=re.I).strip()
        return transcription, remaining
    # Whole explanation may be transcription-only for listening
    if explanation.strip().lower().startswith("transcription"):
        return re.sub(r"^Transcription\s*:\s*", "", explanation, flags=re.I).strip(), ""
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
        filename = f"{prefix}-{counter:03d}{guess_extension(absolute)}"
        dest = assets_dir / filename
        try:
            resp = await context.request.get(absolute)
            if resp.ok:
                dest.write_bytes(await resp.body())
                result = result.replace(
                    match.group(0), match.group(1) + f"assets/{filename}" + match.group(3), 1
                )
        except Exception:
            pass
    return result


async def expand_all_questions(page, max_clicks: int = 120):
    """Walk one-at-a-time quiz UI so Review/take mode can accumulate DOM questions."""
    for _ in range(max_clicks):
        try:
            count = await page.evaluate("() => document.querySelectorAll('.question').length")
        except Exception:
            await page.wait_for_timeout(800)
            continue
        # If many questions already in DOM (review bulk), stop
        if count >= 40:
            break
        nxt = await page.query_selector(
            'button:has-text("Next"), a:has-text("Next"), .button-next-question, .lp-button-next'
        )
        if not nxt or not await nxt.is_visible():
            break
        try:
            await nxt.click()
        except Exception:
            await page.evaluate("(el) => el.click()", nxt)
        await page.wait_for_timeout(600)


async def open_quiz(page, quiz: dict, course_url: str):
    print(f"\nOpening {quiz['title']}")
    print(f"  URL: {quiz['url']}")
    last_err = None
    for attempt in range(3):
        try:
            await goto_reliable(page, quiz["url"])
            await wait_out_cloudflare(page, 45)
            break
        except Exception as exc:
            last_err = exc
            print(f"  Nav retry {attempt + 1}: {exc}")
            await page.wait_for_timeout(1500)
    else:
        raise RuntimeError(f"Navigation failed: {last_err}")

    await page.wait_for_timeout(1200)
    await dismiss_overlays(page)
    if not await ensure_logged_in(page, course_url):
        raise RuntimeError(f"{quiz['title']}: re-login failed")
    body = (await page.inner_text("body")).lower()
    if "content is protected" in body:
        await goto_reliable(page, quiz["url"])
        await page.wait_for_timeout(1500)
        body = (await page.inner_text("body")).lower()
        if "content is protected" in body:
            raise RuntimeError(f"{quiz['title']}: content is protected")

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
            try:
                async with page.expect_navigation(timeout=12000, wait_until="domcontentloaded"):
                    await el.click()
            except Exception:
                try:
                    await el.click()
                except Exception:
                    await page.evaluate("(el) => el.click()", el)
            await page.wait_for_timeout(2500)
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
                print("  No Review — Start (answers may be blank)")
                try:
                    async with page.expect_navigation(timeout=15000, wait_until="domcontentloaded"):
                        await el.click()
                except Exception:
                    try:
                        await el.click()
                    except Exception:
                        await page.evaluate("(el) => el.click()", el)
                await page.wait_for_timeout(2500)
                await dismiss_overlays(page)
                await expand_all_questions(page)
                break
    else:
        # Some review UIs still paginate
        count = await page.evaluate("() => document.querySelectorAll('.question').length")
        if count < 5:
            await expand_all_questions(page)


def build_question_html(q: dict) -> str:
    parts = ['<section class="question">', f'<h2>Question {q["number"]}</h2>']
    if q.get("prompt"):
        parts.append(f'<p class="prompt">{escape(q["prompt"])}</p>')
    if q.get("passage_html"):
        parts.append(f'<div class="passage-html">{q["passage_html"]}</div>')
    if q.get("audio_url"):
        url = escape(q["audio_url"])
        parts.append(
            f'<p class="media-link"><strong>Audio link:</strong> <a href="{url}">{url}</a></p>'
        )
    if q.get("options"):
        parts.append('<ol class="options">')
        for i, opt in enumerate(q["options"]):
            cls = ' class="correct"' if i == q.get("correct_index", -1) else ""
            label = escape(opt) + (" (Correct)" if cls else "")
            parts.append(f"<li{cls}>{label}</li>")
        parts.append("</ol>")
    if q.get("correct_text"):
        parts.append(f'<p><strong>Correct answer:</strong> {escape(q["correct_text"])}</p>')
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


def build_document(quiz: dict, questions: list[dict]) -> str:
    return QUIZ_HTML_TEMPLATE.format(
        title=escape(quiz["title"]),
        url=escape(quiz["url"]),
        question_count=len(questions),
        content="\n".join(build_question_html(q) for q in questions),
    )


async def export_pdf(page, html_path: Path, pdf_path: Path):
    await page.goto(html_path.as_uri(), wait_until="load", timeout=180000)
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


async def scrape_quiz(page, context, quiz: dict, course_url: str) -> list[dict]:
    await open_quiz(page, quiz, course_url)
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
            context, html_source, quiz["url"], assets_dir, prefix=f"q{num:03d}"
        )
        transcription, explanation = split_transcription(q.get("explanation") or "")
        # Listening often puts transcription in explanation field without label after split
        if not transcription and quiz["kind"] == "listening" and explanation and not q.get("options"):
            pass
        if (
            not transcription
            and quiz["kind"] == "listening"
            and (q.get("explanation") or "").lower().find("transcription") >= 0
        ):
            transcription, explanation = split_transcription(q.get("explanation") or "")
        # If explanation looks like a transcript (long text, no "correct") keep as transcription for CO
        if (
            quiz["kind"] == "listening"
            and not transcription
            and explanation
            and len(explanation) > 40
            and not re.search(r"\b(correct|incorrect|point)\b", explanation, re.I)
        ):
            transcription, explanation = explanation, ""

        correct_index = q.get("correctIndex", -1)
        correct_text = ""
        if correct_index >= 0 and q.get("options") and correct_index < len(q["options"]):
            correct_text = q["options"][correct_index]

        audio_url = q.get("audioSrc") or ""
        iframe = q.get("iframeSrc") or ""
        if not audio_url and iframe:
            audio_url = iframe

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
            }
        )
    return questions


async def process_quiz(
    page, context, quiz: dict, course_url: str, skip_existing: bool
) -> bool:
    pdf_path = quiz["out_dir"] / quiz["pdf_name"]
    if skip_existing and pdf_path.exists() and pdf_path.stat().st_size > 1000:
        print(f"\nSkipping {quiz['title']} ({pdf_path.name})")
        return True

    work_dir = WORK / quiz["slug"]
    try:
        questions = await scrape_quiz(page, context, quiz, course_url)
        html_path = work_dir / f"{quiz['slug']}.html"
        html_path.write_text(build_document(quiz, questions), encoding="utf-8")
        quiz["out_dir"].mkdir(parents=True, exist_ok=True)
        await export_pdf(page, html_path, pdf_path)
        ans = sum(1 for q in questions if q.get("correct_text"))
        audio = sum(1 for q in questions if q.get("audio_url"))
        trans = sum(1 for q in questions if q.get("transcription"))
        print(
            f"  Saved {pdf_path.name} ({pdf_path.stat().st_size // 1024} KB) | "
            f"{len(questions)} Q | ans {ans} | audio {audio} | trans {trans}"
        )
        return True
    except Exception as exc:
        print(f"  FAILED: {exc}")
        return False
    finally:
        cleanup_work(work_dir)


def parse_args():
    p = argparse.ArgumentParser(description="CO+CE 2026 PDF-only scrape")
    p.add_argument("--pilot", action="store_true", help="Listening Part 12 + Reading Practice only")
    p.add_argument("--listening-only", action="store_true")
    p.add_argument("--reading-only", action="store_true")
    p.add_argument("--skip-existing", action="store_true")
    p.add_argument("--listening", type=int, nargs="*", help="Listening exam numbers 1-12")
    p.add_argument("--reading", type=int, nargs="*", help="Reading exam numbers 1-4")
    return p.parse_args()


async def main():
    args = parse_args()
    ensure_dirs()
    PROFILE.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=False,
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else await context.new_page()

        do_listen = not args.reading_only
        do_read = not args.listening_only
        if args.pilot:
            do_listen = True
            do_read = True

        verify = LISTENING_COURSE if do_listen else READING_COURSE
        if not await login(page, verify):
            await context.close()
            sys.exit(1)

        ok = 0
        failed = []

        if do_listen:
            all_l = await discover_course(page, LISTENING_COURSE, "listening")
            if args.pilot:
                # Prefer part 12 if present, else last; also try part 5
                by_num = {q["exam_num"]: q for q in all_l}
                sel = []
                for n in (12, 5, len(all_l)):
                    if n in by_num and by_num[n] not in sel:
                        sel.append(by_num[n])
                        break
                listen_sel = sel[:1]
            elif args.listening is not None:
                listen_sel = [q for q in all_l if q["exam_num"] in set(args.listening)]
            else:
                listen_sel = all_l

            print(f"\nWill scrape {len(listen_sel)} listening quiz(zes)")
            for quiz in listen_sel:
                if await process_quiz(
                    page, context, quiz, LISTENING_COURSE, args.skip_existing
                ):
                    ok += 1
                else:
                    failed.append(quiz["slug"])

        if do_read:
            all_r = await discover_course(page, READING_COURSE, "reading")
            if args.pilot:
                read_sel = all_r[:1]
            elif args.reading is not None:
                read_sel = [q for q in all_r if q["exam_num"] in set(args.reading)]
            else:
                read_sel = all_r

            print(f"\nWill scrape {len(read_sel)} reading quiz(zes)")
            for quiz in read_sel:
                if await process_quiz(
                    page, context, quiz, READING_COURSE, args.skip_existing
                ):
                    ok += 1
                else:
                    failed.append(quiz["slug"])

        cleanup_work(WORK)
        await context.close()
        print(f"\n{'=' * 60}")
        print(f"Done. Succeeded: {ok}. Failed: {failed or 'none'}")
        print(f"Output: {EXPORT}")


if __name__ == "__main__":
    asyncio.run(main())
