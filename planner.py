import csv
import io
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

import pdfplumber
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

DEFAULT_CATALOG_PDF = "Course Requirements and Registration Priorities- (Undergraduate), Spring 2027.pdf"
DEFAULT_CATALOG_JSON = "catalog.json"
LEGACY_CATALOG_JSON = "courses_spring27.json"

SCHOOL_CODES = {"gsb", "scai", "ssh", "soe", "som"}

ALIASES = {
    "linquistics and world literature": "linguistics and world literature",
    "political sciences and international relations": "political science and international relations",
    "electrical engineering": "electrical and computer engineering",
}

ALL_MAJORS_LOWER = sorted(
    [
        "business administration (ug)", "economics", "eurasian business",
        "computer science", "mathematics", "robotics engineering", "undeclared scai",
        "anthropology", "chemistry", "history", "linguistics and world literature",
        "physics", "political science and international relations", "sociology", "undeclared ssh",
        "chemical and materials engineering", "civil and environmental engineering",
        "electrical and computer engineering", "geology", "mechanical and aerospace engineering",
        "mining engineering", "petroleum engineering", "undeclared soe",
        "biological sciences", "a six-year medical program", "medical sciences", "nursing", "undeclared som",
    ],
    key=len,
    reverse=True,
)

# NU Grading Scale (Academic Handbook)
GRADE_ORDER = {
    "F": 0, "D": 1, "D+": 2, "C-": 3, "C": 4, "C+": 5,
    "B-": 6, "B": 7, "B+": 8, "A-": 9, "A": 10, "P": 10,
}

GRADE_POINTS = {
    "A": 4.00, "A-": 3.67, "B+": 3.33, "B": 3.00, "B-": 2.67,
    "C+": 2.33, "C": 2.00, "C-": 1.67, "D+": 1.33, "D": 1.00, "F": 0.00,
}

PASSING_GRADES = {"A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "P", "S", "TC", "TR", "CR"}
NON_PASSING_GRADES = {"F", "NP", "U", "W", "AW", "AU", "I", "WF", "WP"}
IN_PROGRESS_GRADES = {"IP", "IN PROGRESS", "--", ""}

COURSE_CODE_RE = re.compile(
    r"\b([A-Z]{2,5})\s*(\d{3}[A-Z0-9.]?(?:\s*/\s*[A-Z]{2,5}\s*\d{3}[A-Z0-9.]?)?)\b"
)
GRADE_TOKEN_RE = re.compile(
    r"(?<![A-Z0-9])(A-|A|B\+|B-|B|C\+|C-|C|D\+|D|F|P|NP|S|U|W|AW|AU|I|IP|TC|TR|CR)(?![A-Z0-9+-])"
)

# BSc in Computer Science Academic Handbook Requirements (240 ECTS)
CS_REQUIRED_CORE = [
    # Year 1
    ("MATH 161", "Calculus I", "C", 8, 1, "Fall"),
    ("PHYS 161", "Physics for Scientists and Engineers I with Lab", "C-", 8, 1, "Fall"),
    ("CSCI 151", "Programming for Scientists and Engineers", "C-", 8, 1, "Fall"),
    ("WCS 150", "Rhetoric and Composition", "C-", 6, 1, "Fall/Spring"),
    ("MATH 162", "Calculus II", "C", 8, 1, "Spring"),
    ("PHYS 162", "Physics for Scientists and Engineers II with Lab", "D", 8, 1, "Spring"),
    ("CSCI 152", "Performance and Data Structures", "C-", 8, 1, "Spring"),
    ("HST 100", "History of Kazakhstan", "D", 6, 1, "Fall/Spring"),
    # Year 2
    ("CSCI 231", "Computer Systems & Organization", "D", 6, 2, "Fall"),
    ("CSCI 235", "Programming Languages", "D", 8, 2, "Fall"),
    ("MATH 273", "Linear Algebra with Applications", "D", 8, 2, "Fall"),
    ("MATH 251", "Discrete Mathematics", "D", 6, 2, "Fall"),
    ("CSCI 272", "Formal Languages", "D", 6, 2, "Spring"),
    ("CSCI 270", "Algorithms", "D", 6, 2, "Spring"),
    ("ROBT 206", "Microcontrollers with Lab", "D", 8, 2, "Spring"),
    ("MATH 321", "Probability", "D", 6, 2, "Spring"),
    # Year 3
    ("CSCI 390", "Artificial Intelligence", "D", 6, 3, "Fall"),
    ("CSCI 341", "Database Systems", "D", 6, 3, "Fall"),
    ("CSCI 361", "Software Engineering", "D", 6, 3, "Fall"),
    ("CSCI 333", "Computer Networks", "D", 6, 3, "Spring"),
    ("CSCI 332", "Operating Systems", "D", 6, 3, "Spring"),
    ("CSCI 307", "Research Methods", "D", 6, 3, "Spring"),
    ("BUS 101", "Core Course in Business", "D", 6, 3, "Spring"),
    # Year 4
    ("CSCI 408", "Senior Project I", "C-", 6, 4, "Fall"),
    ("CSCI 409", "Senior Project II", "D", 6, 4, "Spring"),
    ("PHIL 210", "Ethics", "D", 6, 4, "Spring"),
]

CS_REQUIRED_CODES = {c[0] for c in CS_REQUIRED_CORE}
CS_REQUIRED_MAP = {c[0]: c for c in CS_REQUIRED_CORE}

WCS_200_CORE_CODES = {
    "WCS 200", "WCS 210", "WCS 220", "WCS 230", "WCS 240",
    "WCS 250", "WCS 260", "WCS 270", "ASC 200",
}

APPROVED_NON_CSCI_TECH_ELECTIVES = {
    "MATH 322", "MATH 351", "MATH 407", "MATH 417",
    "PHYS 270",
    "ROBT 205", "ROBT 305", "ROBT 310", "ROBT 407", "ROBT 414",
}

NAT_SCI_DEPTS = {"PHYS", "CHEM", "BIOL", "GEOL"}
SOC_SCI_DEPTS = {"ANT", "ECON", "PLS", "SOC", "LING"}
SOC_SCI_CROSSOVER_CODES = {
    "WCS 101", "WCS 135", "WCS 201", "WCS 203", "WCS 204", "WCS 205", "WCS 206",
    "ASC 200", "WCS 220", "WCS 250", "WCS 270", "WCS 304", "WCS 305",
    "WCS 390", "WCS 391", "WCS 392", "TUR 180", "TUR 455", "TUR 555",
}

PRIORITY_ORDER = {
    "1st Priority": 1,
    "2nd Priority": 2,
    "3rd Priority": 3,
    "4th Priority": 4,
    "Open Reg": 5,
    "General Reg": 6,
    "Instructor Perm": 7,
}


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def normalize_course_code(code: str) -> str:
    c = re.sub(r"\s+", " ", code.strip().upper())
    c = re.sub(r"\b([A-Z]{2,5})(\d{3})", r"\1 \2", c)
    return c


def split_crosslisted(abbr: str) -> set[str]:
    parts = [normalize_course_code(p) for p in abbr.split("/") if p.strip()]
    res = set(parts)
    if len(parts) > 1:
        res.add("/".join(parts))
    return res


def parse_code_parts(code: str) -> tuple[str, int] | None:
    m = re.match(r"^([A-Z]{2,5})\s+(\d{3})", normalize_course_code(code))
    if not m:
        return None
    return m.group(1), int(m.group(2))


def meets_grade(user_grade: str | None, min_grade: str) -> bool:
    if user_grade is None:
        return True
    return GRADE_ORDER.get(user_grade, 0) >= GRADE_ORDER.get(min_grade, 0)


def normalize_rule_text(text: str) -> str:
    t = clean_text(text).lower()
    for wrong, right in ALIASES.items():
        if wrong == "electrical engineering":
            t = re.sub(r"\belectrical engineering\b", right, t)
        else:
            t = t.replace(wrong, right)
    return t


def parse_catalog_pdf(pdf_source) -> list[dict]:
    """Extract all course rows from an NU catalog PDF (path or file-like object)."""
    courses = []
    with pdfplumber.open(pdf_source) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    if not row:
                        continue
                    cells = [clean_text(c) for c in row]
                    while len(cells) < 12:
                        cells.append("")

                    row_num, abbr, title = cells[0], cells[1], cells[2]
                    if abbr.lower() == "abbr" or title.lower() == "title":
                        continue

                    if re.fullmatch(r"\d+", row_num) and abbr:
                        courses.append({
                            "num": int(row_num),
                            "abbr": normalize_course_code(abbr),
                            "title": title,
                            "cr_us": cells[3],
                            "cr_ects": cells[4],
                            "prereq": cells[5],
                            "coreq": cells[6],
                            "antireq": cells[7],
                            "priorities": [cells[8], cells[9], cells[10], cells[11]],
                        })
                    elif not row_num and not abbr and courses:
                        prev = courses[-1]
                        if cells[2]:
                            prev["title"] = (prev["title"] + " " + cells[2]).strip()
                        if cells[5]:
                            prev["prereq"] = (prev["prereq"] + " " + cells[5]).strip()
                        if cells[6]:
                            prev["coreq"] = (prev["coreq"] + " " + cells[6]).strip()
                        if cells[7]:
                            prev["antireq"] = (prev["antireq"] + " " + cells[7]).strip()
                        for i in range(4):
                            if cells[8 + i]:
                                sep = " " if prev["priorities"][i] else ""
                                prev["priorities"][i] += sep + cells[8 + i]
    return courses


def load_catalog(base_dir: Path | None = None) -> dict:
    """Load catalog metadata and courses from catalog.json (with legacy fallback)."""
    root = base_dir or Path(__file__).resolve().parent
    json_path = root / DEFAULT_CATALOG_JSON
    if json_path.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "courses" in data:
            return {
                "term": data.get("term", "Current Term"),
                "slug": data.get("slug", "current"),
                "updated_at": data.get("updated_at", ""),
                "courses": data["courses"],
            }
        return {"term": "Spring 2027", "slug": "spring27", "updated_at": "", "courses": data}

    legacy_path = root / LEGACY_CATALOG_JSON
    if legacy_path.is_file():
        courses = json.loads(legacy_path.read_text(encoding="utf-8"))
        return {"term": "Spring 2027", "slug": "spring27", "updated_at": "", "courses": courses}

    pdf_path = root / DEFAULT_CATALOG_PDF
    if pdf_path.is_file():
        return {"term": "Spring 2027", "slug": "spring27", "updated_at": "", "courses": parse_catalog_pdf(pdf_path)}

    return {"term": "Current Term", "slug": "current", "updated_at": "", "courses": []}


def record_grade(passed: dict[str, str | None], code_str: str, grade: str, include_in_progress: bool) -> None:
    g = grade.strip().upper()
    if g in NON_PASSING_GRADES:
        return
    if g in IN_PROGRESS_GRADES:
        if not include_in_progress:
            return
        mapped_grade = None
    elif g in PASSING_GRADES:
        mapped_grade = "P" if g in {"S", "TC", "TR", "CR"} else g
    else:
        return

    for alias in split_crosslisted(code_str):
        if alias not in passed:
            passed[alias] = mapped_grade
        else:
            existing = passed[alias]
            if existing is None or mapped_grade is None:
                passed[alias] = existing if existing is not None else mapped_grade
            elif GRADE_ORDER.get(mapped_grade, 0) > GRADE_ORDER.get(existing, 0):
                passed[alias] = mapped_grade


def parse_transcript_lines(lines: list[str], include_in_progress: bool = False) -> dict[str, str | None]:
    passed: dict[str, str | None] = {}
    grade_pat = r"(A-|A|B\+|B-|B|C\+|C-|C|D\+|D|F|P|NP|S|U|W|AW|AU|I|IP|TC|TR|CR)"

    for line in lines:
        m_code = COURSE_CODE_RE.search(line)
        if not m_code:
            continue
        code = normalize_course_code(f"{m_code.group(1)} {m_code.group(2)}")
        rest = line[m_code.end():]

        grade = None
        m1 = re.search(rf"(?<![A-Z0-9]){grade_pat}\s+\d+(?:\.\d+)?", rest)
        m2 = re.search(rf"\d+(?:\.\d+)?\s+{grade_pat}(?![A-Z0-9+-])", rest)
        m3 = re.search(rf"\s{grade_pat}\s*$", rest)

        if m2:
            grade = m2.group(1)
        elif m1:
            grade = m1.group(1)
        elif m3:
            grade = m3.group(1)

        if grade:
            record_grade(passed, code, grade, include_in_progress)
        elif include_in_progress and re.search(r"\b\d+(?:\.\d+)?\b", rest):
            record_grade(passed, code, "IP", include_in_progress)
    return passed


def parse_transcript_pdf(pdf_source, include_in_progress: bool = False) -> dict[str, str | None]:
    """Extract passed courses from an unofficial transcript PDF (path or BytesIO stream)."""
    passed: dict[str, str | None] = {}
    all_lines: list[str] = []

    with pdfplumber.open(pdf_source) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    if not row:
                        continue
                    cells = [clean_text(c) for c in row]
                    code_found = None
                    grade_found = None
                    has_credits = False

                    for cell in cells:
                        if not code_found:
                            mc = COURSE_CODE_RE.search(cell)
                            if mc:
                                code_found = normalize_course_code(f"{mc.group(1)} {mc.group(2)}")
                                continue
                        if re.fullmatch(r"\d+(?:\.\d+)?", cell):
                            has_credits = True
                        if GRADE_TOKEN_RE.fullmatch(cell.upper()):
                            grade_found = cell.upper()

                    if code_found:
                        if grade_found:
                            record_grade(passed, code_found, grade_found, include_in_progress)
                        elif include_in_progress and has_credits:
                            record_grade(passed, code_found, "IP", include_in_progress)

            text = page.extract_text() or ""
            all_lines.extend(text.splitlines())

    text_passed = parse_transcript_lines(all_lines, include_in_progress)
    for code, grade in text_passed.items():
        if code not in passed:
            passed[code] = grade
    return passed


def parse_manual_courses(raw: str, passed: dict[str, str | None]) -> None:
    for entry in re.split(r"[,\n;]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        if ":" in entry:
            code_part, grade_part = entry.split(":", 1)
            code = normalize_course_code(code_part)
            grade = grade_part.strip().upper()
            if grade not in GRADE_ORDER:
                grade = None
        else:
            code = normalize_course_code(entry)
            grade = None

        for alias in split_crosslisted(code):
            passed[alias] = grade


# =====================================================================
# Prerequisite & Priority Evaluators
# =====================================================================
def tokenize_req(expr: str) -> list[str]:
    tokens = []
    s = expr.strip()
    i, n = 0, len(s)
    buf = []
    paren_stack = []

    def flush_buf():
        text = "".join(buf).strip()
        if text:
            tokens.append(text)
        buf.clear()

    while i < n:
        if "META" not in paren_stack:
            m_op = re.match(r"^(AND|OR)(?=\s|\()", s[i:])
            if m_op and (i == 0 or s[i - 1] in " )"):
                flush_buf()
                tokens.append(m_op.group(1))
                i += len(m_op.group(1))
                continue

        ch = s[i]
        if ch == "(":
            if not "".join(buf).strip() and "META" not in paren_stack:
                flush_buf()
                tokens.append("(")
                paren_stack.append("GROUP")
            else:
                buf.append(ch)
                paren_stack.append("META")
            i += 1
        elif ch == ")":
            if paren_stack and paren_stack[-1] == "GROUP":
                flush_buf()
                tokens.append(")")
                paren_stack.pop()
            else:
                buf.append(ch)
                if paren_stack:
                    paren_stack.pop()
            i += 1
        else:
            buf.append(ch)
            i += 1

    flush_buf()
    return tokens


def eval_atom(atom: str, passed: dict[str, str | None], ielts: float | None, kll_level: str | None) -> bool:
    a = atom.strip()
    if not a:
        return True

    m_subj = re.search(r'Subject\s+"([A-Z]+)"\s+BETWEEN\s+(\d+)\s+and\s+(\d+)', a, re.I)
    if m_subj:
        subj, lo, hi = m_subj.group(1).upper(), int(m_subj.group(2)), int(m_subj.group(3))
        for code in passed:
            parts = parse_code_parts(code)
            if parts and parts[0] == subj and lo <= parts[1] <= hi:
                return True
        return False

    m_ielts = re.search(r'Test\s+"IELTS"\s+BETWEEN\s+([\d.]+)\s+and\s+([\d.]+)', a, re.I)
    if m_ielts:
        return ielts is not None and float(m_ielts.group(1)) <= ielts <= float(m_ielts.group(2))

    m_kll = re.search(r'KLL\s+"([^"]+)"', a, re.I)
    if m_kll:
        if not kll_level:
            return False
        kll_order = {"A2": 0, "B1.2": 1, "B2.2": 2, "C1.1": 3}
        req_code = re.search(r"\[(B1\.2|B2\.2|C1\.1)\]", m_kll.group(1))
        if req_code:
            return kll_order.get(kll_level.upper(), -1) >= kll_order[req_code.group(1)]
        return False

    m_course = re.match(
        r"^([A-Z]{2,5}\s*\d+[A-Za-z0-9.]*(?:\s*/\s*[A-Z]{2,5}\s*\d+[A-Za-z0-9.]*)?)", a
    )
    if not m_course:
        return False

    candidate_codes = split_crosslisted(m_course.group(1))
    req_grade = None
    m_grade = re.search(r"\(([A-FP][+-]?)(?:\s+and\s+above)?\)\s*$", a)
    if m_grade:
        req_grade = m_grade.group(1).upper()

    for code in candidate_codes:
        if code in passed:
            if req_grade is None or meets_grade(passed[code], req_grade):
                return True
    return False


def eval_req_expr(expr: str, passed: dict[str, str | None], ielts: float | None, kll_level: str | None) -> bool:
    if not expr or not expr.strip():
        return True
    tokens = tokenize_req(expr)
    pos = [0]

    def parse_or():
        val = parse_and()
        while pos[0] < len(tokens) and tokens[pos[0]] == "OR":
            pos[0] += 1
            val = val or parse_and()
        return val

    def parse_and():
        val = parse_primary()
        while pos[0] < len(tokens) and tokens[pos[0]] == "AND":
            pos[0] += 1
            val = val and parse_primary()
        return val

    def parse_primary():
        if pos[0] >= len(tokens):
            return True
        tok = tokens[pos[0]]
        if tok == "(":
            pos[0] += 1
            val = parse_or()
            if pos[0] < len(tokens) and tokens[pos[0]] == ")":
                pos[0] += 1
            return val
        pos[0] += 1
        return eval_atom(tok, passed, ielts, kll_level)

    return parse_or()


def token_matches_cs(token: str, user_year: int, pending_grad: bool) -> bool:
    t = normalize_rule_text(token)
    if not t or "instructor's permission" in t:
        return False

    year_match = re.search(r"(\d+)\s*year\s*ug", t)
    if year_match and int(year_match.group(1)) != user_year:
        return False
    if "pending graduation" in t and not pending_grad:
        return False

    token_school = None
    for sc in SCHOOL_CODES:
        if re.search(rf"\b{sc}\b", t):
            token_school = sc
            break
    if token_school and token_school != "scai":
        return False

    if "undeclared" in t:
        return False

    token_major = None
    for m in ALL_MAJORS_LOWER:
        if "undeclared" in m:
            continue
        if m in t:
            token_major = m
            break

    if token_major:
        return token_major == "computer science"
    return token_school == "scai"


def get_cs_priority(course: dict, year: int, pending_grad: bool) -> str:
    labels = ["1st Priority", "2nd Priority", "3rd Priority", "4th Priority"]
    has_any_priority = any(bool(cell) for cell in course["priorities"])

    if not has_any_priority:
        return "Open Reg"

    for idx, cell in enumerate(course["priorities"]):
        if not cell:
            continue
        if "instructor's permission" in cell.lower():
            return "Instructor Perm"
        tokens = re.split(r"[,;]+|\.(?=\s+[A-Z])", cell)
        for token in tokens:
            if token_matches_cs(token, year, pending_grad):
                return labels[idx]

    return "General Reg"


# =====================================================================
# BSc Computer Science Degree Audit & Classification
# =====================================================================
def is_kazakh_course(abbr: str) -> bool:
    return any(c.startswith("KAZ ") or c.startswith("KFL ") for c in split_crosslisted(abbr))


def is_tech_elective(abbr: str) -> bool:
    for code in split_crosslisted(abbr):
        if code in CS_REQUIRED_CODES:
            continue
        if code in APPROVED_NON_CSCI_TECH_ELECTIVES:
            return True
        parts = parse_code_parts(code)
        if parts and parts[0] == "CSCI" and parts[1] >= 200:
            return True
    return False


def is_nat_sci_elective(abbr: str, title: str = "") -> bool:
    if "non-science" in title.lower() or "non-major" in title.lower():
        return False
    for code in split_crosslisted(abbr):
        if code in {"PHYS 161", "PHYS 162"}:
            return False
        parts = parse_code_parts(code)
        if parts and parts[0] in NAT_SCI_DEPTS and parts[1] >= 100:
            return True
    return False


def is_soc_sci_elective(abbr: str) -> bool:
    for code in split_crosslisted(abbr):
        if code in SOC_SCI_CROSSOVER_CODES:
            return True
        parts = parse_code_parts(code)
        if parts and parts[0] in SOC_SCI_DEPTS:
            return True
    return False


def is_wcs_200_core(abbr: str) -> bool:
    return any(code in WCS_200_CORE_CODES for code in split_crosslisted(abbr))


def is_kazakh_needed_course(abbr: str, kll_level: str | None, passed: dict[str, str | None]) -> bool:
    codes = split_crosslisted(abbr)
    if kll_level == "A2":
        needed = [c for c in ["KAZ 150", "KAZ 201", "KAZ 202"] if c not in passed]
        return any(c in needed for c in codes)
    if kll_level == "B1.2":
        needed = [c for c in ["KAZ 201", "KAZ 202"] if c not in passed]
        return any(c in needed for c in codes)
    if kll_level == "B2.2":
        has_202 = "KAZ 202" in passed
        has_choice = any(
            c in {"KAZ 211", "KAZ 212"} or (parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and 300 <= parse_code_parts(c)[1] < 400)
            for c in passed
        )
        if not has_202 and "KAZ 202" in codes:
            return True
        if not has_choice:
            return any(
                c in {"KAZ 211", "KAZ 212"} or (parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and 300 <= parse_code_parts(c)[1] < 400)
                for c in codes
            )
        return False
    if kll_level == "C1.1":
        adv_passed = [
            c for c in passed
            if "/" not in c and parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and parse_code_parts(c)[1] >= 300
        ]
        if len(adv_passed) >= 2:
            return False
        return any(parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and parse_code_parts(c)[1] >= 300 for c in codes)
    if kll_level == "KFL":
        needed = [c for c in ["KFL 101", "KFL 102", "KFL 201"] if c not in passed]
        return any(c in needed for c in codes)

    kaz_passed = [c for c in passed if "/" not in c and (c.startswith("KAZ ") or c.startswith("KFL "))]
    if len(kaz_passed) >= 2:
        return False
    return any(c.startswith("KAZ ") or c.startswith("KFL ") for c in codes)


def audit_cs_degree(passed: dict[str, str | None], kll_level: str | None) -> dict:
    unique_passed = {c: g for c, g in passed.items() if "/" not in c}
    used = set()

    core_done, core_retake, core_missing = [], [], []
    for code, title, min_g, ects, yr, term in CS_REQUIRED_CORE:
        if code in unique_passed:
            g = unique_passed[code]
            if meets_grade(g, min_g):
                core_done.append((code, g or "IP/Pass", ects))
            else:
                core_retake.append((code, title, g, min_g, yr))
            used.add(code)
        else:
            core_missing.append((code, title, min_g, ects, yr, term))

    wcs2_done = []
    for code in sorted(unique_passed):
        if code not in used and code in WCS_200_CORE_CODES:
            wcs2_done.append(code)
            used.add(code)
            break

    kaz_done, kaz_needed_desc = [], []
    if kll_level == "A2":
        for req in ["KAZ 150", "KAZ 201", "KAZ 202"]:
            (kaz_done if req in unique_passed else kaz_needed_desc).append(req)
            if req in unique_passed:
                used.add(req)
    elif kll_level == "B1.2":
        for req in ["KAZ 201", "KAZ 202"]:
            (kaz_done if req in unique_passed else kaz_needed_desc).append(req)
            if req in unique_passed:
                used.add(req)
    elif kll_level == "B2.2":
        if "KAZ 202" in unique_passed:
            kaz_done.append("KAZ 202")
            used.add("KAZ 202")
        else:
            kaz_needed_desc.append("KAZ 202")
        choice_hit = next(
            (c for c in sorted(unique_passed) if c not in used and (c in {"KAZ 211", "KAZ 212"} or (parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and 300 <= parse_code_parts(c)[1] < 400))),
            None,
        )
        if choice_hit:
            kaz_done.append(choice_hit)
            used.add(choice_hit)
        else:
            kaz_needed_desc.append("KAZ 211 / KAZ 212 / KAZ 3XX")
    elif kll_level == "C1.1":
        adv = [c for c in sorted(unique_passed) if c not in used and parse_code_parts(c) and parse_code_parts(c)[0] == "KAZ" and parse_code_parts(c)[1] >= 300]
        for c in adv[:2]:
            kaz_done.append(c)
            used.add(c)
        for _ in range(max(0, 2 - len(kaz_done))):
            kaz_needed_desc.append("KAZ 3XX or 4XX")
    elif kll_level == "KFL":
        for req in ["KFL 101", "KFL 102", "KFL 201"]:
            (kaz_done if req in unique_passed else kaz_needed_desc).append(req)
            if req in unique_passed:
                used.add(req)
    else:
        kaz_any = [c for c in sorted(unique_passed) if c not in used and (c.startswith("KAZ ") or c.startswith("KFL "))]
        for c in kaz_any[:2]:
            kaz_done.append(c)
            used.add(c)
        for _ in range(max(0, 2 - len(kaz_done))):
            kaz_needed_desc.append("Kazakh Language Course")

    tech_done = []
    for code in sorted(unique_passed):
        if code not in used and is_tech_elective(code) and len(tech_done) < 4:
            tech_done.append(code)
            used.add(code)

    natsci_done = []
    for code in sorted(unique_passed):
        if code not in used and is_nat_sci_elective(code) and len(natsci_done) < 2:
            natsci_done.append(code)
            used.add(code)

    socsci_done = []
    for code in sorted(unique_passed):
        if code not in used and is_soc_sci_elective(code) and len(socsci_done) < 1:
            socsci_done.append(code)
            used.add(code)

    open_done = []
    for code in sorted(unique_passed):
        if code not in used and len(open_done) < 1:
            open_done.append(code)
            used.add(code)

    total_pts, total_cr = 0.0, 0
    for code, grade in unique_passed.items():
        if grade in GRADE_POINTS:
            ects = CS_REQUIRED_MAP[code][3] if code in CS_REQUIRED_MAP else 6
            total_pts += GRADE_POINTS[grade] * ects
            total_cr += ects
    est_gpa = (total_pts / total_cr) if total_cr > 0 else None

    return {
        "core_done": core_done,
        "core_total": len(CS_REQUIRED_CORE),
        "core_retake": core_retake,
        "core_missing": core_missing,
        "wcs2_done": wcs2_done,
        "kaz_done": kaz_done,
        "kaz_total": len(kaz_done) + len(kaz_needed_desc),
        "kaz_needed_desc": kaz_needed_desc,
        "tech_done": tech_done,
        "natsci_done": natsci_done,
        "socsci_done": socsci_done,
        "open_done": open_done,
        "est_gpa": est_gpa,
    }


def classify_spring_course(course: dict, audit: dict, kll_level: str | None, passed: dict[str, str | None]) -> tuple[int, str]:
    abbr = course["abbr"]
    title = course["title"]
    codes = split_crosslisted(abbr)

    missing_codes = {c[0]: c for c in audit["core_missing"]}
    for c in codes:
        if c in missing_codes:
            return (1, f"REQUIRED CORE (Yr {missing_codes[c][4]})")

    if not audit["wcs2_done"] and is_wcs_200_core(abbr):
        return (2, "WCS 200-LEVEL CORE")

    if is_kazakh_course(abbr):
        if audit["kaz_needed_desc"] and is_kazakh_needed_course(abbr, kll_level, passed):
            return (2, "KAZAKH CORE")
        return (7, "Extra / Beyond Degree Req")

    if len(audit["tech_done"]) < 4 and is_tech_elective(abbr):
        return (3, f"TECHNICAL ELECTIVE ({len(audit['tech_done'])}/4 done)")

    if len(audit["natsci_done"]) < 2 and is_nat_sci_elective(abbr, title):
        return (4, f"NATURAL SCIENCE ELECTIVE ({len(audit['natsci_done'])}/2 done)")

    if not audit["socsci_done"] and is_soc_sci_elective(abbr):
        return (5, "SOCIAL SCIENCE ELECTIVE (0/1 done)")

    if not audit["open_done"]:
        return (6, "OPEN ELECTIVE (0/1 done)")

    return (7, "Extra / Beyond Degree Req")


def plan_courses(
    courses: list[dict],
    passed: dict[str, str | None],
    year: int,
    pending_grad: bool = False,
    kll_level: str | None = None,
    ielts: float | None = None,
    filter_mode: str = "degree",
    dept_filter: str = "",
) -> tuple[dict, list[tuple[int, str, str, dict]], list[tuple[str, str, dict]]]:
    """Run degree audit and return (audit, eligible_rows, locked_core) sorted by 1) Priority, 2) Degree Role."""
    audit = audit_cs_degree(passed, kll_level)
    dept_filter = dept_filter.strip().upper()
    only_degree_relevant = (filter_mode == "degree")

    eligible_rows = []
    locked_core = []

    for course in courses:
        if filter_mode == "dept" and dept_filter and not course["abbr"].upper().startswith(dept_filter):
            continue

        codes = split_crosslisted(course["abbr"])
        if any(c in passed for c in codes):
            continue

        if course["antireq"] and eval_req_expr(course["antireq"], passed, ielts, kll_level):
            continue

        priority = get_cs_priority(course, year, pending_grad)
        rank, role_tag = classify_spring_course(course, audit, kll_level, passed)

        if not eval_req_expr(course["prereq"], passed, ielts, kll_level):
            if rank <= 3:
                locked_core.append((role_tag, priority, course))
            continue

        if only_degree_relevant and rank >= 6:
            continue

        eligible_rows.append((rank, role_tag, priority, course))

    # Sort by: 1) Priority, 2) Degree Role, 3) Course Code
    eligible_rows.sort(key=lambda x: (PRIORITY_ORDER.get(x[2], 9), x[0], x[3]["abbr"]))
    return audit, eligible_rows, locked_core


# =====================================================================
# In-Memory Exports (Vercel-Compatible)
# =====================================================================
def export_csv_bytes(rows: list[tuple[int, str, str, dict]]) -> io.BytesIO:
    text_buf = io.StringIO()
    text_buf.write("sep=,\n")
    writer = csv.writer(text_buf)
    writer.writerow(["Priority", "Degree Role", "Abbr", "Title", "Cr(US)", "Cr(ECTS)", "CoRequisite"])
    for _, role, priority, c in rows:
        writer.writerow([priority, role, c["abbr"], c["title"], c["cr_us"], c["cr_ects"], c["coreq"]])
    out = io.BytesIO(text_buf.getvalue().encode("utf-8-sig"))
    out.seek(0)
    return out


def export_pdf_bytes(
    rows: list[tuple[int, str, str, dict]],
    audit: dict,
    year: int,
    term: str = "Current Term",
) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )

    styles = getSampleStyleSheet()
    navy = colors.HexColor("#1B365D")
    slate = colors.HexColor("#4A5568")
    light_bg = colors.HexColor("#F4F6F9")
    border_col = colors.HexColor("#D2D8E0")
    warn_bg = colors.HexColor("#FFF5F5")
    warn_red = colors.HexColor("#C53030")

    title_style = ParagraphStyle("DocTitle", parent=styles["Heading1"], fontSize=16, leading=20, textColor=colors.white, spaceAfter=2)
    subtitle_style = ParagraphStyle("DocSub", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#DCE6F2"))
    section_style = ParagraphStyle("SectionHdr", parent=styles["Heading2"], fontSize=11.5, textColor=navy, spaceBefore=12, spaceAfter=6)
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#1A202C"))
    cell_bold = ParagraphStyle("CellBold", parent=cell_style, fontName="Helvetica-Bold")
    hdr_style = ParagraphStyle("TableHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, textColor=colors.white)

    story = []

    gpa_txt = f" | Estimated GPA: {audit['est_gpa']:.2f} / 4.00" if audit["est_gpa"] is not None else ""
    banner = Table(
        [
            [Paragraph(f"BSc Computer Science — {escape(term)} Course Plan", title_style)],
            [Paragraph(f"Year {year} Undergraduate (SCAI) | {len(rows)} Eligible Courses{gpa_txt}", subtitle_style)],
        ],
        colWidths=[182 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), navy),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (0, 0), 10),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
    ]))
    story.append(banner)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("Degree Audit Summary (240 ECTS)", section_style))
    audit_data = [
        [Paragraph("Requirement", hdr_style), Paragraph("Progress", hdr_style), Paragraph("Details", hdr_style)],
        [Paragraph("Required Core", cell_bold), Paragraph(f"{len(audit['core_done'])} / {audit['core_total']}", cell_style), Paragraph(f"{len(audit['core_missing'])} remaining", cell_style)],
        [Paragraph("200-Level WCS Core", cell_bold), Paragraph(f"{len(audit['wcs2_done'])} / 1", cell_style), Paragraph(escape(", ".join(audit["wcs2_done"]) or "Remaining"), cell_style)],
        [Paragraph("Kazakh Language Core", cell_bold), Paragraph(f"{len(audit['kaz_done'])} / {audit['kaz_total']}", cell_style), Paragraph(escape(", ".join(audit["kaz_needed_desc"]) or "Completed"), cell_style)],
        [Paragraph("Technical Electives", cell_bold), Paragraph(f"{len(audit['tech_done'])} / 4", cell_style), Paragraph(escape(", ".join(audit["tech_done"]) or "None yet"), cell_style)],
        [Paragraph("Natural Science Electives", cell_bold), Paragraph(f"{len(audit['natsci_done'])} / 2", cell_style), Paragraph(escape(", ".join(audit["natsci_done"]) or "None yet"), cell_style)],
        [Paragraph("Social Science Elective", cell_bold), Paragraph(f"{len(audit['socsci_done'])} / 1", cell_style), Paragraph(escape(", ".join(audit["socsci_done"]) or "Remaining"), cell_style)],
        [Paragraph("Open Elective", cell_bold), Paragraph(f"{len(audit['open_done'])} / 1", cell_style), Paragraph(escape(", ".join(audit["open_done"]) or "Remaining"), cell_style)],
    ]
    audit_table = Table(audit_data, colWidths=[46 * mm, 26 * mm, 110 * mm])
    audit_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), slate),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(audit_table)

    if audit["core_retake"]:
        story.append(Spacer(1, 4 * mm))
        retake_lines = "<br/>".join(
            f"<b>{escape(code)}</b> ({escape(title)}): Got {escape(str(g))}, needs {escape(min_g)}+"
            for code, title, g, min_g, _ in audit["core_retake"]
        )
        warn_box = Table(
            [[Paragraph(f"<font color='#C53030'><b>Retake Required:</b></font><br/>{retake_lines}", cell_style)]],
            colWidths=[182 * mm],
        )
        warn_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), warn_bg),
            ("BOX", (0, 0), (-1, -1), 0.8, warn_red),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(warn_box)

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(f"Eligible {escape(term)} Courses (Sorted by Priority & Degree Role)", section_style))

    table_data = [[
        Paragraph("Priority", hdr_style),
        Paragraph("Degree Role", hdr_style),
        Paragraph("Course", hdr_style),
        Paragraph("Title & CoRequisites", hdr_style),
        Paragraph("ECTS", hdr_style),
    ]]

    for _, role_tag, priority, c in rows:
        title_html = escape(c["title"])
        if c["coreq"]:
            title_html += f"<br/><font size='7.5' color='#4A5568'><i>CoReq: {escape(c['coreq'])}</i></font>"
        table_data.append([
            Paragraph(escape(priority), cell_bold),
            Paragraph(escape(role_tag), cell_style),
            Paragraph(escape(c["abbr"]), cell_bold),
            Paragraph(title_html, cell_style),
            Paragraph(escape(c["cr_ects"]), cell_style),
        ])

    course_table = Table(table_data, colWidths=[26 * mm, 42 * mm, 24 * mm, 76 * mm, 14 * mm], repeatRows=1)
    course_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light_bg]),
        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (4, 0), (4, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(course_table)

    doc.build(story)
    buf.seek(0)
    return buf