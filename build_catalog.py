"""Run once on your PC to convert the Spring 2027 catalog PDF into courses_spring27.json."""
import json
import sys
from pathlib import Path
import planner

def main():
    pdf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / planner.DEFAULT_CATALOG_PDF
    if not pdf_path.is_file():
        print(f"Catalog PDF not found:\n  {pdf_path}")
        print("\nCopy your Spring 2027 catalog PDF into this folder, then run:")
        print("  py -3.12 build_catalog.py")
        sys.exit(1)

    print(f"Parsing {pdf_path.name}...")
    courses = planner.parse_catalog_pdf(pdf_path)
    out_path = Path(__file__).resolve().parent / planner.DEFAULT_CATALOG_JSON
    out_path.write_text(json.dumps(courses, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done! Saved {len(courses)} courses to {out_path.name}.")

if __name__ == "__main__":
    main()