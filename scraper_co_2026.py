"""
TEF Listening Questions 2026 — MCQ Scraper + PDF
Scrapes all quizzes in the TEF Listening Questions Canada 2026 course (review mode).
Exports HTML + PDF + JSON under co-2026/<slug>/.
Audio is not downloaded — Google Drive link + filename only.
"""

import argparse
import asyncio
import json
import re
import sys
from html import escape
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

BASE_URL = "https://tefcanada.info"
COURSE_URL = f"{BASE_URL}/courses/tef-listening-questions-canada-2026/"
LOGIN_URL = f"{BASE_URL}/login/"
USERNAME = "amritpal.anand@gmail.com"
PASSWORD = "Tef6104$$"
CO_EXAM_COUNT = 11

OUTPUT_DIR = Path(__file__).parent
CO_ROOT = OUTPUT_DIR / "co-2026"

EXTRACT_ALL_QUESTIONS_JS = """
() => {
  const getText = (el) => (el ? el.innerText.replace(/\\s+/g, ' ').trim() : '');
  const questions = [...document.querySelectorAll('.question')];

  return questions.map((block, idx) => {
    const titleEl = block.querySelector('.question-title, .quiz-question-title, h3, h4');
    let prompt = '';
    if (titleEl) {
      const clone = titleEl.cloneNode(true);
      clone.querySelectorAll('iframe, img, audio').forEach((el) => el.remove());
      prompt = getText(clone);
    }
    if (!prompt) {
      const firstLine = block.innerText.split('\\n').map(s => s.trim()).find(s => /^\\d+\\./.test(s));
      prompt = firstLine || '';
    }

    const imageUrls = [...block.querySelectorAll('img')]
      .map((img) => img.src)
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

    const iframeEl = block.querySelector('iframe[src*="drive.google.com"], iframe[src*=".mp3"]');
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

DISCOVER_CO_QUIZZES_JS = """
() => {
  const links = [...document.querySelectorAll('li[data-item-type="lp_quiz"] a.course-item__link')];
  return links
    .map((a) => ({
      url: a.href,
      title: a.querySelector('.course-item-title')?.innerText.trim() || '',
    }))
    .filter((q) => q.url.includes('/quizzes/'))
    .sort((a, b) => {
      const partA = parseInt(a.title.match(/Part\\s+(\\d+)/i)?.[1] || '0', 10);
      const partB = parseInt(b.title.match(/Part\\s+(\\d+)/i)?.[1] || '0', 10);
      if (partA || partB) return partA - partB;
      // First quiz has no "Part N" — keep it first
      if (/2026/i.test(a.title) && !/Part/i.test(a.title)) return -1;
      if (/2026/i.test(b.title) && !/Part/i.test(b.title)) return 1;
      return a.title.localeCompare(b.title);
    });
}
"""

HTML_TEMPLATE = """<!DOCTYPE html>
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
    .audio-file, .audio-link {{
      color: #444;
      font-size: 0.95rem;
      margin: 0 0 0.75rem;
    }}
    .audio-link a {{ color: #1a5fb4; word-break: break-all; }}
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
      <p>{question_count} questions with answers and transcriptions</p>
    </header>
    <main>
{content}
    </main>
  </div>
</body>
</html>
"""


def slug_from_url(url: str, exam_num: int) -> str:
    path = urlparse(url).path.rstrip("/")
    name = Path(path).name
    if name:
        return name
    return f"co-2026-part-{exam_num}"


def make_quiz_config(exam_num: int, url: str, title: str | None = None) -> dict:
    slug = slug_from_url(url, exam_num)
    exam_dir = CO_ROOT / slug
    return {
        "exam_num": exam_num,
        "url": url,
        "slug": slug,
        "title": title or f"CO 2026 – Part {exam_num}",
        "exam_dir": exam_dir,
        "filename_html": f"{slug}.html",
        "filename_pdf": f"{slug}.pdf",
        "total_questions": None,  # varies per part (11–21)
    }


def static_co_quizzes() -> list[dict]:
    """Fallback URLs if course-page discovery fails."""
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
    ]
    quizzes = []
    for i, (path, title) in enumerate(paths, start=1):
        url = f"{COURSE_URL}quizzes/{path}"
        quizzes.append(make_quiz_config(i, url, title))
    return quizzes


def quiz_config_from_discovery(item: dict, exam_num: int) -> dict:
    return make_quiz_config(exam_num, item["url"], item.get("title"))


def audio_filename_from_src(src: str) -> str:
    if not src:
        return ""
    return Path(urlparse(src).path).name


def drive_file_id(iframe_src: str) -> str:
    match = re.search(r"/file/d/([^/]+)", iframe_src)
    return match.group(1) if match else ""


async def drive_filename_from_iframe(context, iframe_src: str, cache: dict) -> str:
    file_id = drive_file_id(iframe_src)
    if not file_id:
        return ""
    if file_id in cache:
        return cache[file_id]

    filename = ""
    for url in (
        f"https://drive.google.com/file/d/{file_id}/view",
        iframe_src.replace("/preview", "/view"),
    ):
        try:
            resp = await context.request.get(url)
            if not resp.ok:
                continue
            html = await resp.text()
            title_match = re.search(r"<title>([^<]+)</title>", html, re.I)
            if title_match:
                title = title_match.group(1).strip()
                title = re.sub(r"\s*-\s*Google Drive\s*$", "", title, flags=re.I).strip()
                if title and title.lower() != "google drive":
                    filename = title
                    break
        except Exception:
            pass

    if not filename:
        filename = f"{file_id}.mp3"

    cache[file_id] = filename
    return filename


async def resolve_audio_fields(context, q: dict, cache: dict) -> None:
    audio_src = q.get("audioSrc") or ""
    iframe_src = q.get("iframeSrc") or ""

    q["audio_drive_url"] = iframe_src
    if audio_src:
        q["audio_filename"] = audio_filename_from_src(audio_src)
    elif iframe_src:
        q["audio_filename"] = await drive_filename_from_iframe(context, iframe_src, cache)
    else:
        q["audio_filename"] = ""


def split_transcription(explanation: str) -> tuple[str, str]:
    """Return (transcription, remaining_explanation)."""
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
        remaining = re.sub(r"^(Explanation|Explication)\s*:\s*", "", remaining, flags=re.I).strip()
        return transcription, remaining
    return "", explanation


async def goto_reliable(page, url: str):
    try:
        await page.goto(url, wait_until="load", timeout=45000)
    except PlaywrightTimeout:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)


async def fill_field(page, selectors: list, value: str) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.fill(value)
            return True
    return False


async def click_element(page, selectors: list) -> bool:
    for sel in selectors:
        el = await page.query_selector(sel)
        if el:
            await el.click()
            return True
    return False


async def login(page) -> bool:
    print(f"Navigating to login page: {LOGIN_URL}")
    await goto_reliable(page, LOGIN_URL)
    await page.wait_for_timeout(1500)

    if not await fill_field(
        page,
        ['input[name="username"]', 'input[name="log"]', 'input[type="email"]'],
        USERNAME,
    ):
        print("Could not find username field.")
        return False
    if not await fill_field(
        page,
        ['input[name="password"]', 'input[name="pwd"]', 'input[type="password"]'],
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
        ],
    ):
        await page.keyboard.press("Enter")

    try:
        await page.wait_for_load_state("load", timeout=20000)
    except PlaywrightTimeout:
        pass
    await page.wait_for_timeout(2000)
    print(f"After login: {page.url}")
    return True


async def dismiss_overlays(page):
    await page.evaluate(
        """() => {
          document.querySelectorAll(
            '.gtranslate_wrapper, #gt_float_wrapper, #gt-wrapper-82035950, .gt_float_switcher'
          ).forEach(el => el.remove());
        }"""
    )


async def discover_co_quizzes(page) -> list[dict]:
    print(f"\nDiscovering CO 2026 quiz URLs from: {COURSE_URL}")
    await goto_reliable(page, COURSE_URL)
    await page.wait_for_timeout(2000)
    await dismiss_overlays(page)

    items = await page.evaluate(DISCOVER_CO_QUIZZES_JS)
    quizzes = []
    for i, item in enumerate(items, start=1):
        quizzes.append(quiz_config_from_discovery(item, i))

    if len(quizzes) >= CO_EXAM_COUNT:
        print(f"  Found {len(quizzes)} quiz URLs from course page.")
        return quizzes[:CO_EXAM_COUNT]

    print(f"  Discovery found {len(quizzes)} URLs; using static fallback list.")
    return static_co_quizzes()


async def open_quiz(page, quiz: dict):
    print(f"\nOpening quiz: {quiz['title']}")
    print(f"  URL: {quiz['url']}")
    await goto_reliable(page, quiz["url"])
    await page.wait_for_timeout(2000)
    await dismiss_overlays(page)

    body = (await page.inner_text("body")).lower()
    if "content is protected" in body:
        raise RuntimeError(
            f"{quiz['title']}: content is protected — login, enrollment, or review access required."
        )

    gate_selectors = [
        'button:has-text("Review")',
        'a:has-text("Review")',
        'button:has-text("Continue")',
        'a:has-text("Continue")',
        'button:has-text("Start")',
        'a:has-text("Start")',
        '.start-quiz',
        '.lp-button-start',
    ]
    for sel in gate_selectors:
        el = await page.query_selector(sel)
        if el and await el.is_visible():
            print(f"  Clicking gate: {sel}")
            await page.evaluate("(el) => el.click()", el)
            await page.wait_for_timeout(2000)
            await dismiss_overlays(page)
            break


def guess_extension(url: str) -> str:
    ext = Path(urlparse(url).path).suffix.lower()
    return ext if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"} else ".jpg"


async def download_passage_images_async(
    context, passage_html: str, page_url: str, exam_dir: Path, qnum: int
) -> str:
    if not passage_html:
        return passage_html

    assets_dir = exam_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    pattern = re.compile(
        r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'][^>]*>)',
        re.IGNORECASE | re.DOTALL,
    )
    img_counter = 0
    result = passage_html

    for match in pattern.finditer(passage_html):
        src = match.group(2)
        if src.startswith("data:"):
            continue
        absolute = urljoin(page_url, src)
        img_counter += 1
        ext = guess_extension(absolute)
        filename = f"q{qnum:02d}-img-{img_counter:03d}{ext}"
        dest = assets_dir / filename
        rel = f"assets/{filename}"
        try:
            resp = await context.request.get(absolute)
            if resp.ok:
                dest.write_bytes(await resp.body())
                result = result.replace(match.group(0), match.group(1) + rel + match.group(3), 1)
        except Exception:
            pass

    return result


def build_question_html(q: dict) -> str:
    parts = [f'<section class="question">', f'<h2>Question {q["number"]}</h2>']

    if q.get("prompt"):
        parts.append(f'<p class="prompt">{escape(q["prompt"])}</p>')

    if q.get("media_html") or q.get("passage_html"):
        html = q.get("media_html") or q.get("passage_html")
        parts.append(f'<div class="passage-html">{html}</div>')

    if q.get("audio_filename"):
        parts.append(
            f'<p class="audio-file"><strong>Audio file:</strong> '
            f'{escape(q["audio_filename"])}</p>'
        )

    if q.get("audio_drive_url"):
        url = escape(q["audio_drive_url"])
        parts.append(
            f'<p class="audio-link"><strong>Audio link:</strong> '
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


def build_document(quiz: dict, questions: list[dict]) -> str:
    content = "\n".join(build_question_html(q) for q in questions)
    return HTML_TEMPLATE.format(
        title=escape(quiz["title"]),
        url=escape(quiz["url"]),
        question_count=len(questions),
        content=content,
    )


async def export_pdf(page, html_path: Path, pdf_path: Path):
    await page.goto(html_path.as_uri(), wait_until="load", timeout=60000)
    await page.emulate_media(media="print")
    await page.pdf(
        path=str(pdf_path),
        format="A4",
        print_background=True,
        margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
    )


async def scrape_quiz(page, context, quiz: dict) -> list[dict]:
    await open_quiz(page, quiz)
    exam_dir = quiz["exam_dir"]
    exam_dir.mkdir(parents=True, exist_ok=True)

    raw_questions = await page.evaluate(EXTRACT_ALL_QUESTIONS_JS)
    expected = quiz.get("total_questions")
    if expected and len(raw_questions) != expected:
        print(
            f"  Warning: expected {expected} questions, "
            f"found {len(raw_questions)}"
        )
    else:
        print(f"  Found {len(raw_questions)} questions in DOM")

    if not raw_questions:
        raise RuntimeError(
            f"{quiz['title']}: no questions found. Complete the quiz and use Review mode."
        )

    drive_cache: dict[str, str] = {}
    questions = []
    for q in raw_questions:
        num = q["number"]
        html_source = q.get("mediaHtml") or q.get("passageHtml") or ""
        q["media_html"] = await download_passage_images_async(
            context, html_source, quiz["url"], exam_dir, num
        )
        q["passage_html"] = q["media_html"]
        await resolve_audio_fields(context, q, drive_cache)
        transcription, explanation = split_transcription(q.get("explanation") or "")
        q["transcription"] = transcription
        q["explanation"] = explanation
        q["correct_index"] = q.get("correctIndex", -1)
        if q.get("correct_index", -1) >= 0 and q.get("options"):
            q["correct_text"] = q["options"][q["correct_index"]]
        else:
            q["correct_text"] = ""

        if not q.get("options"):
            print(f"    Warning: no options found for Q{num}")
        if not q.get("correct_text"):
            print(f"    Warning: no correct answer found for Q{num}")
        if not q.get("audio_filename"):
            print(f"    Warning: no audio filename found for Q{num}")
        if not q.get("transcription"):
            print(f"    Warning: no transcription found for Q{num}")

        questions.append(q)

    return questions


async def process_one_quiz(page, context, quiz: dict, skip_existing: bool) -> bool:
    exam_dir = quiz["exam_dir"]
    pdf_path = exam_dir / quiz["filename_pdf"]
    html_path = exam_dir / quiz["filename_html"]

    if skip_existing and pdf_path.exists():
        print(f"\nSkipping {quiz['title']} (PDF already exists: {pdf_path})")
        return True

    print(f"\n{'=' * 60}")
    print(f"Scraping {quiz['title']} (exam {quiz['exam_num']}/{CO_EXAM_COUNT})")
    print(f"{'=' * 60}")

    try:
        questions = await scrape_quiz(page, context, quiz)
    except Exception as exc:
        print(f"  FAILED: {exc}")
        return False

    html_path.write_text(build_document(quiz, questions), encoding="utf-8")
    print(f"  Saved HTML: {html_path}")

    await export_pdf(page, html_path, pdf_path)
    print(f"  Saved PDF: {pdf_path} ({pdf_path.stat().st_size // 1024} KB)")

    with_answers = sum(1 for q in questions if q.get("correct_text"))
    with_audio = sum(1 for q in questions if q.get("audio_filename"))
    with_drive = sum(1 for q in questions if q.get("audio_drive_url"))
    with_imgs = sum(1 for q in questions if q.get("media_html"))
    with_trans = sum(1 for q in questions if q.get("transcription"))
    print(f"  Extracted {len(questions)} questions")
    print(f"    With correct answer: {with_answers}/{len(questions)}")
    print(f"    With audio filename: {with_audio}/{len(questions)}")
    print(f"    With Drive link: {with_drive}/{len(questions)}")
    print(f"    With images: {with_imgs}/{len(questions)}")
    print(f"    With transcription: {with_trans}/{len(questions)}")

    debug_path = exam_dir / f"{quiz['slug']}-data.json"
    debug_path.write_text(json.dumps(questions, ensure_ascii=False, indent=2), encoding="utf-8")

    return True


def parse_args():
    parser = argparse.ArgumentParser(
        description="Scrape TEF Listening Questions 2026 quizzes and export HTML + PDF."
    )
    parser.add_argument(
        "--exam",
        type=int,
        action="append",
        dest="exams",
        help="Scrape a specific part number (1-11). Can be repeated. Part 1 = main quiz.",
    )
    parser.add_argument("--from", type=int, dest="from_exam", default=1, help="Start part number")
    parser.add_argument("--to", type=int, dest="to_exam", default=CO_EXAM_COUNT, help="End part number")
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip quizzes whose PDF already exists",
    )
    return parser.parse_args()


def select_quizzes(all_quizzes: list[dict], args) -> list[dict]:
    by_num = {q["exam_num"]: q for q in all_quizzes}

    if args.exams:
        selected = []
        for n in args.exams:
            if n in by_num:
                selected.append(by_num[n])
            else:
                print(f"Warning: exam {n} not found in quiz list.")
        return selected

    return [q for q in all_quizzes if args.from_exam <= q["exam_num"] <= args.to_exam]


async def main():
    args = parse_args()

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

        if not await login(page):
            await browser.close()
            sys.exit(1)

        all_quizzes = await discover_co_quizzes(page)
        quizzes = select_quizzes(all_quizzes, args)

        if not quizzes:
            print("No quizzes selected.")
            await browser.close()
            sys.exit(1)

        print(f"\nWill scrape {len(quizzes)} exam(s). This may take a while...")
        ok = 0
        failed = []

        for quiz in quizzes:
            success = await process_one_quiz(page, context, quiz, args.skip_existing)
            if success:
                ok += 1
            else:
                failed.append(quiz["exam_num"])

        await browser.close()

        print(f"\n{'=' * 60}")
        print(f"Done: {ok}/{len(quizzes)} exams succeeded.")
        if failed:
            print(f"Failed exams: {failed}")
        print(f"Output directory: {CO_ROOT}")


if __name__ == "__main__":
    asyncio.run(main())
