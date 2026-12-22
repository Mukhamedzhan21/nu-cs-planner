"""Convert an NU course catalog PDF into catalog.json with automatic term metadata."""
from datetime import date
import json
import re
import sys
from pathlib import Path
import planner


def detect_term(filename: str) -> tuple[str, str]:
    m = re.search(r"(Spring|Summer|Fall)\s*(20\d{2})", filename, re.I)
    if m:
        season = m.group(1).title()
        year = m.group(2)
        return f"{season} {year}", f"{season.lower()}{year[-2:]}"
    term = input("Enter semester name (e.g., Fall 2027): ").strip()
    slug = re.sub(r"[^a-z0-9]+", "", term.lower()) or "current"
    return term, slug


def find_catalog_pdf(folder: Path) -> Path | None:
    if len(sys.argv) > 1:
        p = Path(sys.argv[1])
        return p if p.is_file() else None
    candidates = [
        p for p in folder.glob("*.pdf")
        if "transcript" not in p.name.lower() and not p.name.endswith("_plan.pdf")
    ]
    if not candidates:
        return None
    season_matches = [
        p for p in candidates if re.search(r"(Spring|Summer|Fall)\s*(20\d{2})", p.name, re.I)
    ]
    pool = season_matches if season_matches else candidates
    return max(pool, key=lambda p: p.stat().st_mtime)


def main():
    folder = Path(__file__).resolve().parent
    pdf_path = find_catalog_pdf(folder)
    if not pdf_path:
        print("No catalog PDF found in this folder.")
        print("Usage: py -3.12 build_catalog.py <path_to_catalog_pdf>")
        sys.exit(1)

    term, slug = detect_term(pdf_path.name)
    print(f"Parsing '{pdf_path.name}' as {term}...")
    courses = planner.parse_catalog_pdf(pdf_path)
    if not courses:
        print("Warning: 0 courses were parsed. catalog.json was not written.")
        sys.exit(1)

    payload = {
        "term": term,
        "slug": slug,
        "updated_at": date.today().isoformat(),
        "courses": courses,
    }
    out_path = folder / planner.DEFAULT_CATALOG_JSON
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done! Saved {len(courses)} courses for {term} to {out_path.name}.")


if __name__ == "__main__":
    main()