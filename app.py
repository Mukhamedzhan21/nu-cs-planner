import io
import json
from pathlib import Path

from flask import Flask, render_template, request, send_file

import planner

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB max upload

BASE_DIR = Path(__file__).resolve().parent
CATALOG = planner.load_catalog(BASE_DIR)


def get_catalog() -> dict:
    global CATALOG
    if not CATALOG["courses"]:
        CATALOG = planner.load_catalog(BASE_DIR)
    return CATALOG


@app.route("/", methods=["GET", "POST"])
def index():
    catalog = get_catalog()
    courses = catalog["courses"]
    catalog_missing = len(courses) == 0
    error = None
    result = None

    form_state = {
        "year": 2,
        "pending_grad": False,
        "kll_level": "",
        "ielts": "",
        "include_ip": False,
        "filter_mode": "degree",
        "dept_filter": "",
        "pasted_text": "",
        "manual_courses": "",
    }

    if request.method == "POST":
        try:
            year = max(1, min(6, int(request.form.get("year", "2"))))
        except ValueError:
            year = 2
        pending_grad = request.form.get("pending_grad") == "on"
        kll_level = request.form.get("kll_level", "").strip() or None
        ielts_raw = request.form.get("ielts", "").strip()
        ielts = None
        if ielts_raw:
            try:
                ielts = float(ielts_raw)
            except ValueError:
                error = "Invalid IELTS score — ignored."

        include_ip = request.form.get("include_ip") == "on"
        filter_mode = request.form.get("filter_mode", "degree")
        dept_filter = request.form.get("dept_filter", "").strip().upper()
        pasted_text = request.form.get("pasted_text", "")
        manual_courses = request.form.get("manual_courses", "")

        form_state.update({
            "year": year,
            "pending_grad": pending_grad,
            "kll_level": kll_level or "",
            "ielts": ielts_raw,
            "include_ip": include_ip,
            "filter_mode": filter_mode,
            "dept_filter": dept_filter,
            "pasted_text": pasted_text,
            "manual_courses": manual_courses,
        })

        if catalog_missing:
            error = "Course catalog is missing. Run build_catalog.py to generate catalog.json."
        else:
            passed: dict[str, str | None] = {}

            # 1. Uploaded transcript PDF (processed strictly in memory)
            uploaded = request.files.get("transcript_pdf")
            if uploaded and uploaded.filename:
                try:
                    pdf_bytes = io.BytesIO(uploaded.read())
                    passed.update(planner.parse_transcript_pdf(pdf_bytes, include_in_progress=include_ip))
                except Exception as exc:
                    error = f"Could not read transcript PDF: {exc}"

            # 2. Pasted transcript text
            if pasted_text.strip():
                text_passed = planner.parse_transcript_lines(pasted_text.splitlines(), include_in_progress=include_ip)
                for code, grade in text_passed.items():
                    if code not in passed:
                        passed[code] = grade

            # 3. Manual course additions
            if manual_courses.strip():
                planner.parse_manual_courses(manual_courses, passed)

            audit, eligible_rows, locked_core = planner.plan_courses(
                courses=courses,
                passed=passed,
                year=year,
                pending_grad=pending_grad,
                kll_level=kll_level,
                ielts=ielts,
                filter_mode=filter_mode,
                dept_filter=dept_filter,
            )

            detected_list = [
                f"{c} ({g or 'IP/Pass'})"
                for c, g in sorted(passed.items())
                if "/" not in c
            ]

            # Stateless payload for PDF / CSV downloads on Vercel
            export_payload = json.dumps({
                "passed": passed,
                "year": year,
                "pending_grad": pending_grad,
                "kll_level": kll_level,
                "ielts": ielts,
                "filter_mode": filter_mode,
                "dept_filter": dept_filter,
            })

            result = {
                "audit": audit,
                "eligible_rows": eligible_rows,
                "locked_core": locked_core,
                "detected_list": detected_list,
                "export_payload": export_payload,
            }

    return render_template(
        "index.html",
        term=catalog["term"],
        updated_at=catalog["updated_at"],
        catalog_count=len(courses),
        catalog_missing=catalog_missing,
        error=error,
        form=form_state,
        result=result,
    )


def _recompute_from_payload():
    payload = json.loads(request.form.get("payload", "{}"))
    catalog = get_catalog()
    year = int(payload.get("year", 2))
    audit, eligible_rows, _ = planner.plan_courses(
        courses=catalog["courses"],
        passed=payload.get("passed", {}),
        year=year,
        pending_grad=bool(payload.get("pending_grad", False)),
        kll_level=payload.get("kll_level"),
        ielts=payload.get("ielts"),
        filter_mode=payload.get("filter_mode", "degree"),
        dept_filter=payload.get("dept_filter", ""),
    )
    return catalog, audit, eligible_rows, year


@app.route("/export-pdf", methods=["POST"])
def export_pdf():
    catalog, audit, eligible_rows, year = _recompute_from_payload()
    pdf_buf = planner.export_pdf_bytes(eligible_rows, audit, year, term=catalog["term"])
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{catalog['slug']}_CS_year{year}_plan.pdf",
    )


@app.route("/export-csv", methods=["POST"])
def export_csv():
    catalog, _, eligible_rows, year = _recompute_from_payload()
    csv_buf = planner.export_csv_bytes(eligible_rows)
    return send_file(
        csv_buf,
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name=f"{catalog['slug']}_CS_year{year}_plan.csv",
    )


if __name__ == "__main__":
    app.run(debug=True)