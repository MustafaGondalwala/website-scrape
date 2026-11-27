"""
Post-processor: extract just the lesson content from the raw scraped Markdown files.
Produces clean standalone files without navigation, headers, or footers.
"""

import re
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent

FILES = [
    {
        "input": "expression-ecrite-section-a.md",
        "output": "expression-ecrite-section-a-CLEAN.md",
        "title": "Sujets pour l'Expression écrite : Section A",
    },
    {
        "input": "expression-ecrite-section-b.md",
        "output": "expression-ecrite-section-b-CLEAN.md",
        "title": "Sujets pour l'Expression écrite : Section B",
    },
]

def extract_lesson_content(text: str, title: str) -> str:
    """
    Extract the lesson content block.
    The lesson content starts at the SECOND occurrence of the lesson title
    (first is in the curriculum sidebar, second is the actual lesson body).
    It ends before the Prev/Next navigation links or Quick Links footer.
    """
    # Find all occurrences of the lesson title heading
    pattern = re.compile(r"^# .*?" + re.escape(title.split(":")[1].strip()), re.MULTILINE | re.IGNORECASE)
    matches = list(pattern.finditer(text))

    if len(matches) >= 2:
        start = matches[1].start()
    elif len(matches) == 1:
        start = matches[0].start()
    else:
        # Fallback: look for PLEASE REVIEW
        m = re.search(r"PLEASE REVIEW BEFORE PROCEEDING", text)
        start = m.start() if m else 0

    # Find where lesson content ends (navigation footer)
    end_patterns = [
        r"^\[Prev\]",
        r"^\[Next\]",
        r"^#### Quick Links",
        r"^TEF Canada official logo",
        r"^\*\*\*\n\n\[Prev\]",
    ]
    end = len(text)
    for ep in end_patterns:
        m = re.search(ep, text[start:], re.MULTILINE)
        if m:
            candidate = start + m.start()
            if candidate < end:
                end = candidate

    content = text[start:end].strip()
    return content


def clean_text(content: str) -> str:
    # Strip trailing nav artifacts (Complete button, Prev/Next, section references)
    trail_patterns = [
        re.compile(r"\n+Complete\s*\n[\s\S]*$"),
        re.compile(r"\n+\[Prev\][\s\S]*$"),
        re.compile(r"\n+\[Next\][\s\S]*$"),
        re.compile(r"\n+Critères d.évaluation[\s\S]*$"),
        re.compile(r"\n+Sujets pour l.Expression[\s\S]*$", re.IGNORECASE),
    ]
    for pat in trail_patterns:
        content = pat.sub("", content)

    # Remove lines that are just navigation or metadata artifacts
    lines = content.split("\n")
    cleaned = []
    skip_patterns = [
        re.compile(r"^\s*\[Skip to content\]"),
        re.compile(r"^\s*\d+ of \d+ items"),
    ]
    for line in lines:
        if any(p.match(line) for p in skip_patterns):
            continue
        cleaned.append(line)
    content = "\n".join(cleaned)
    # Collapse 3+ blank lines to 2
    content = re.sub(r"\n{3,}", "\n\n", content)
    return content.strip()


def process_file(cfg: dict):
    input_path = OUTPUT_DIR / cfg["input"]
    output_path = OUTPUT_DIR / cfg["output"]

    if not input_path.exists():
        print(f"Input file not found: {input_path}")
        return

    raw = input_path.read_text(encoding="utf-8")
    extracted = extract_lesson_content(raw, cfg["title"])
    cleaned = clean_text(extracted)

    output_path.write_text(cleaned, encoding="utf-8")
    lines = cleaned.count("\n") + 1
    print(f"Saved: {output_path.name}  ({lines} lines, {len(cleaned)} chars)")


if __name__ == "__main__":
    for cfg in FILES:
        process_file(cfg)
    print("\nClean extraction complete.")
