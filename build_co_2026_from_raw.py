"""
Build co-2026 HTML/PDF/JSON from raw question dumps (browser-assisted scrape).
Usage:
  python3 build_co_2026_from_raw.py co-2026-raw/co-2026-part-2.json
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright

# Reuse helpers from scraper_co_2026
from scraper_co_2026 import (
    CO_ROOT,
    build_document,
    download_passage_images_async,
    drive_filename_from_iframe,
    export_pdf,
    make_quiz_config,
    split_transcription,
)


def audio_filename_from_src(src: str) -> str:
    if not src:
        return ""
    return Path(urlparse(src).path).name


async def resolve_audio(context, q: dict, cache: dict) -> None:
    audio_src = q.get("audioSrc") or ""
    iframe_src = q.get("iframeSrc") or ""
    q["audio_drive_url"] = iframe_src
    if audio_src:
        q["audio_filename"] = audio_filename_from_src(audio_src)
    elif iframe_src:
        q["audio_filename"] = await drive_filename_from_iframe(context, iframe_src, cache)
    else:
        q["audio_filename"] = ""


async def build_one(raw_path: Path) -> Path:
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    exam_num = int(payload["exam_num"])
    url = payload["url"]
    title = payload["title"]
    quiz = make_quiz_config(exam_num, url, title)
    exam_dir = quiz["exam_dir"]
    exam_dir.mkdir(parents=True, exist_ok=True)

    raw_questions = payload["questions"]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        drive_cache: dict[str, str] = {}
        questions = []
        for q in raw_questions:
            num = q["number"]
            html_source = q.get("mediaHtml") or q.get("passageHtml") or ""
            if not html_source and q.get("imageUrls"):
                html_source = "\n".join(f'<img src="{u}" alt="">' for u in q["imageUrls"])
            q["media_html"] = await download_passage_images_async(
                context, html_source, url, exam_dir, num
            )
            q["passage_html"] = q["media_html"]
            await resolve_audio(context, q, drive_cache)
            transcription, explanation = split_transcription(q.get("explanation") or "")
            q["transcription"] = transcription
            q["explanation"] = explanation
            q["correct_index"] = q.get("correctIndex", -1)
            if q.get("correct_index", -1) >= 0 and q.get("options"):
                q["correct_text"] = q["options"][q["correct_index"]]
            else:
                q["correct_text"] = ""
            questions.append(q)

        html_path = exam_dir / quiz["filename_html"]
        pdf_path = exam_dir / quiz["filename_pdf"]
        html_path.write_text(build_document(quiz, questions), encoding="utf-8")
        await export_pdf(page, html_path, pdf_path)

        debug_path = exam_dir / f"{quiz['slug']}-data.json"
        debug_path.write_text(json.dumps(questions, ensure_ascii=False, indent=2), encoding="utf-8")

        with_answers = sum(1 for q in questions if q.get("correct_text"))
        with_audio = sum(1 for q in questions if q.get("audio_filename"))
        with_drive = sum(1 for q in questions if q.get("audio_drive_url"))
        with_trans = sum(1 for q in questions if q.get("transcription"))
        print(f"{quiz['title']}: {len(questions)} Q | answers {with_answers} | drive {with_drive} | audio {with_audio} | trans {with_trans}")
        print(f"  PDF: {pdf_path} ({pdf_path.stat().st_size // 1024} KB)")

        await browser.close()
    return pdf_path


async def main():
    if len(sys.argv) < 2:
        print("Usage: python3 build_co_2026_from_raw.py <raw.json> [more.json...]")
        sys.exit(1)
    for arg in sys.argv[1:]:
        await build_one(Path(arg))


if __name__ == "__main__":
    asyncio.run(main())
