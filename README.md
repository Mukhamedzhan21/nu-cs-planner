# NU BSc Computer Science — Course Planner & Degree Audit

A lightweight web application built with Flask for Nazarbayev University (SCAI) BSc Computer Science students to audit their 240 ECTS degree progress, check course prerequisites, sort eligible courses by registration priority, and export clean PDF/CSV plans.

## Features

* **Degree Audit (240 ECTS):** Tracks Required Core courses, 200-level WCS Core, Kazakh Language Core (based on KLL placement level), Technical Electives, Natural Science Electives, Social Science Elective, and Open Elective.
* **Prerequisite & Antirequisite Checker:** Evaluates complex `AND`/`OR` prerequisite expressions, grade minimums, IELTS scores, and KLL placement levels against your completed courses.
* **Registration Priority Sorter:** Automatically ranks eligible courses by your year of study and SCAI CS registration priority (`1st Priority` through `4th Priority`, `Open Reg`, `General Reg`, or `Instructor Perm`).
* **Retake Detection:** Flags completed CS core courses that fall below the Academic Handbook's minimum grade requirement.
* **Stateless Exports:** Download a formatted **PDF Report** or **CSV** spreadsheet of your eligible courses and audit summary.
* **Dynamic Semester Support:** Course data and term metadata live in a single `catalog.json` file, so updating for a new semester requires no code or HTML edits.

## Privacy

* Transcript PDFs are processed **strictly in memory** during each request using `io.BytesIO`.
* No transcripts, grades, or generated reports are ever saved to disk or stored on the server.

## Project Structure

```text
nu-cs-planner/
├── app.py               # Flask web application and routes
├── planner.py           # Degree audit logic, parsers, and PDF/CSV exporters
├── build_catalog.py     # Utility script to convert catalog PDFs into catalog.json
├── catalog.json         # Active semester metadata and course list
├── requirements.txt     # Python dependencies (flask, pdfplumber, reportlab)
├── .gitignore           # Prevents committing personal transcripts and exports
└── templates/
    └── index.html       # Web interface template
```

## Updating for a New Semester

When the registrar releases a new undergraduate course catalog PDF (e.g., Fall 2027), you only need to regenerate and push `catalog.json`:

1. Open your terminal inside the project folder and run `build_catalog.py` with the path to the new catalog PDF:
   ```bash
   py -3.12 build_catalog.py "C:\path\to\Fall 2027 Catalog.pdf"
   ```
   *(Replace `py -3.12` with `python` or your local Python command.)*
2. Confirm the script prints the parsed course count and detected term name, updating `catalog.json`.
3. Commit and push `catalog.json` to GitHub (via VS Code Source Control or by uploading it directly on GitHub).
4. Vercel will automatically detect the push and redeploy the live site with the updated semester title, course count, `Updated YYYY-MM-DD` date, and export filenames.

> **Note:** If the BSc Computer Science Academic Handbook changes (e.g., new required core courses, minimum grade rules, or approved non-CSCI technical electives), update those lists directly in `planner.py`.

## Running Locally

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the Flask development server:
   ```bash
   python app.py
   ```
3. Open `http://127.0.0.1:5000` in your browser.

## Deployment (Vercel)

This repository is configured for zero-config deployment on Vercel as a Python Serverless Function:
* Ensure `app.py` (with a top-level `app = Flask(__name__)` instance) and `requirements.txt` remain at the repository root.
* Any push to the `main` branch automatically triggers a new production deployment.