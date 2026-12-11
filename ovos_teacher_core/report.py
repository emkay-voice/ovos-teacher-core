"""What a learner has been through with a teacher: said, shown and as a PDF.

``summary()`` works out the facts from the progress file – every topic with
its step, how many problems and how many right, what is mastered and due
for review, and the curriculum goals of the learner's grade reached or not.
It knows no language. ``spoken()``, ``svg()`` and ``pdf()`` put it into
words with the teacher's own lines (``topic_<engine>``, ``grade_<grade>``,
``report_*``).

The PDF is written by hand – a few pages of text, lines and bars in the
standard Helvetica – so it needs nothing installed, also in the browser.
"""
import time
import zlib
from html import escape
from textwrap import wrap
from typing import Dict, List, Optional

from . import adaptive
from . import board as plain

GREEN = "#3ecf8e"


class _Words:
    """The teacher's lines, said (numbers in words) or written (digits)."""

    def __init__(self, r, written: bool):
        self.r, self.written = r, written

    def __call__(self, key: str, data: Optional[dict] = None) -> str:
        said, shown = self.r.pair(key, data)
        return shown if self.written else said

    def has(self, key: str) -> bool:
        return self.r.has(key)

    def join(self, items: List[str]) -> str:
        return self.r.join(items)


# ---- the facts --------------------------------------------------------------
def _reached(engine, st: dict, level: str) -> bool:
    lv = st.get("levels", {}).get(level, {})
    if lv.get("mastered_at"):
        return True
    try:
        return st.get("level") is not None and engine.level_index(st["level"]) > engine.level_index(level)
    except (ValueError, KeyError):
        return False


def summary(learner: dict, teacher_id: str, engines: Dict[str, object], curriculum=None,
            now: Optional[float] = None) -> dict:
    now = now or time.time()
    mine = learner.get("teachers", {}).get(teacher_id, {})
    topics = []
    for eid, st in mine.items():
        engine = engines.get(eid)
        if engine is None or not st.get("level"):
            continue
        levels = st.get("levels", {})
        tried = sum(lv.get("tried", 0) for lv in levels.values())
        right = sum(lv.get("right", 0) for lv in levels.values())
        try:
            step = engine.level_index(st["level"]) + 1
        except (ValueError, KeyError):
            step = 1
        mastered = sum(1 for lv in levels.values() if lv.get("mastered_at"))
        topics.append({"engine": eid, "step": step, "steps": len(engine.levels) or 1,
                       "tried": tried, "right": right,
                       "pct": round(100 * right / tried) if tried else None,
                       "mastered": mastered,
                       "due": any(adaptive.review_due(lv, now) for lv in levels.values()),
                       "last_seen": st.get("last_seen")})
    topics.sort(key=lambda t: -(t["last_seen"] or 0))
    tried = sum(t["tried"] for t in topics)
    right = sum(t["right"] for t in topics)
    rated = [t for t in topics if t["tried"] >= 5 and t["pct"] is not None]
    strong = [t["engine"] for t in sorted(rated, key=lambda t: -t["pct"]) if t["pct"] >= 85][:2]
    weak = [t["engine"] for t in sorted(rated, key=lambda t: t["pct"]) if t["pct"] < 70][:2]
    goals = []
    if curriculum is not None:
        for goal in curriculum.for_grade(learner.get("grade")):
            if not goal.practise:
                continue
            refs = [r.split("/") for r in goal.practise]
            done = sum(1 for eid, lv in refs if eid in engines and _reached(engines[eid], mine.get(eid, {}), lv))
            begun = any(mine.get(eid, {}).get("level") for eid, _ in refs)
            engines_in = list(dict.fromkeys(eid for eid, _ in refs))
            goals.append({"id": goal.id, "engines": engines_in,
                          "state": "done" if done == len(refs) else "begun" if begun or done else "not_yet"})
    week = now - 7 * 86400
    return {"name": learner.get("name", ""), "grade": learner.get("grade"), "topics": topics,
            "tried": tried, "right": right, "pct": round(100 * right / tried) if tried else None,
            "mastered": sum(t["mastered"] for t in topics),
            "due": [t["engine"] for t in topics if t["due"]],
            "this_week": [t["engine"] for t in topics if (t["last_seen"] or 0) >= week],
            "strong": strong, "weak": weak, "goals": goals, "made": int(now)}


# ---- in words ------------------------------------------------------------------
def _topics(line, eids: List[str]) -> str:
    return line.join([line(f"topic_{e}") for e in eids])


def spoken(s: dict, r) -> List[str]:
    """A few sentences – not every topic read out. ``r``: the teacher's Renderer."""
    line = _Words(r, written=False)
    out = [line("report_said", {"name": s["name"], "mastered": s["mastered"], "topics": len(s["topics"]),
                                "tried": s["tried"], "pct": s["pct"] or 0})]
    if s["strong"]:
        out.append(line("report_strong", {"topics": _topics(line, s["strong"])}))
    if s["weak"]:
        out.append(line("report_weak", {"topics": _topics(line, s["weak"])}))
    if s["due"]:
        out.append(line("report_due", {"topics": _topics(line, s["due"][:3])}))
    done = [g for g in s["goals"] if g["state"] == "done"]
    if s["goals"]:
        out.append(line("report_goals", {"done": len(done), "goals": len(s["goals"]),
                                         "grade": line(f"grade_{s['grade']}")}))
    return out


def _date(ts: Optional[int], line) -> str:
    if not ts:
        return "–"
    t = time.localtime(ts)
    return line("report_date", {"day": t.tm_mday, "month": line(f"month_{t.tm_mon}"), "year": t.tm_year})


# ---- on the screen -------------------------------------------------------------
def svg(s: dict, r, width: int = 960, height: int = 600) -> str:
    """The overview on the board: the topics with a bar for the steps (green
    when all are mastered), a dot for what is due, and the share right."""
    line = _Words(r, written=True)
    font = 'font-family="DejaVu Sans, Arial, sans-serif"'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">',
           f'<rect width="{width}" height="{height}" fill="{plain.BACKGROUND}"/>',
           f'<rect x="16" y="16" width="{width - 32}" height="{height - 32}" rx="28" fill="{plain.CARD}" '
           f'stroke="{plain.LINE}" stroke-width="3"/>',
           f'<text x="48" y="74" {font} font-size="38" font-weight="bold" fill="{plain.TEXT}">'
           f'{escape(s["name"])}</text>',
           f'<text x="{width - 48}" y="74" {font} font-size="26" fill="{plain.DIM}" text-anchor="end">'
           f'{escape(line("report_board_totals", {"mastered": s["mastered"], "pct": s["pct"] or 0}))}</text>']
    rows = s["topics"][:9]
    if not rows:
        out.append(f'<text x="{width / 2}" y="{height / 2}" {font} font-size="30" fill="{plain.DIM}" '
                   f'text-anchor="middle">{escape(line("progress_none", {"name": s["name"]}))}</text>')
    y = 130
    for t in rows:
        name = line(f"topic_{t['engine']}")
        out.append(f'<text x="48" y="{y + 8}" {font} font-size="26" fill="{plain.TEXT}">{escape(name[:24])}</text>')
        bx, bw = 440, 300
        out.append(f'<rect x="{bx}" y="{y - 14}" width="{bw}" height="24" rx="12" fill="{plain.LINE}"/>')
        done = t["step"] / t["steps"]
        colour = GREEN if t["step"] == t["steps"] and t["mastered"] >= t["steps"] else plain.ACCENT
        out.append(f'<rect x="{bx}" y="{y - 14}" width="{bw * done:.0f}" height="24" rx="12" fill="{colour}"/>')
        out.append(f'<text x="{bx + bw + 16}" y="{y + 8}" {font} font-size="22" fill="{plain.DIM}">'
                   f'{t["step"]}/{t["steps"]}</text>')
        pct = "" if t["pct"] is None else f'{t["pct"]} %'
        out.append(f'<text x="{width - 48}" y="{y + 8}" {font} font-size="24" fill="{plain.TEXT}" '
                   f'text-anchor="end">{pct}</text>')
        if t["due"]:
            out.append(f'<circle cx="28" cy="{y - 2}" r="7" fill="{plain.AMBER}"/>')
        y += 50
    if len(s["topics"]) > len(rows):
        out.append(f'<text x="48" y="{y + 4}" {font} font-size="22" fill="{plain.DIM}">'
                   f'{escape(line("report_more", {"more": len(s["topics"]) - len(rows)}))}</text>')
    out.append("</svg>")
    return "".join(out)


# ---- as a PDF ------------------------------------------------------------------
class _Pdf:
    """Just enough PDF: A4 pages with text in Helvetica, lines and boxes."""

    W, H = 595, 842

    def __init__(self):
        self.pages: List[List[str]] = []
        self.page()

    def page(self):
        self.ops: List[str] = []
        self.pages.append(self.ops)
        self.y = self.H - 56

    @staticmethod
    def _text(s: str) -> str:
        raw = str(s).replace("–", "-").replace("’", "'").encode("cp1252", "replace").decode("latin-1")
        return raw.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def text(self, x, y, s, size=11, bold=False, grey=False, right=False):
        if right:
            x -= len(str(s)) * size * 0.5          # near enough for numbers and short words
        colour = "0.45 0.45 0.45 rg" if grey else "0.1 0.1 0.12 rg"
        self.ops.append(f"BT {colour} /{'F2' if bold else 'F1'} {size} Tf {x:.1f} {y:.1f} Td "
                        f"({self._text(s)}) Tj ET")

    def box(self, x, y, w, h, rgb):
        self.ops.append(f"{rgb[0]} {rgb[1]} {rgb[2]} rg {x:.1f} {y:.1f} {w:.1f} {h:.1f} re f")

    def rule(self, x1, y, x2, grey=0.8):
        self.ops.append(f"{grey} {grey} {grey} RG 0.7 w {x1:.1f} {y:.1f} m {x2:.1f} {y:.1f} l S")

    def check(self, x, y):
        self.ops.append(f"0.13 0.55 0.3 RG 1.6 w {x:.1f} {y + 4:.1f} m {x + 3:.1f} {y + 1:.1f} l "
                        f"{x + 9:.1f} {y + 9:.1f} l S")

    def need(self, h):
        if self.y - h < 50:
            self.page()

    def build(self) -> bytes:
        objs: List[bytes] = []
        objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(self.pages)))
        objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>".encode())
        objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        for i, ops in enumerate(self.pages):
            objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.W} {self.H}] "
                        f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {6 + 2 * i} 0 R >>".encode())
            body = zlib.compress("\n".join(ops).encode("latin-1"))
            objs.append(f"<< /Length {len(body)} /Filter /FlateDecode >>\nstream\n".encode() + body + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, obj in enumerate(objs, 1):
            offsets.append(len(out))
            out += f"{n} 0 obj\n".encode() + obj + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
        out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        return bytes(out)


# ---- a teacher's section, in words (docs/staffroom.md) ------------------------------
def section(s: dict, r, teacher: str, title: str = "", learner: Optional[dict] = None) -> dict:
    """``summary()`` put into the teacher's words, as plain JSON: what the
    staff room shows of this teacher. Teachers that are no skill (Code Teacher
    in Emkay Blocks) write the same by hand."""
    line = _Words(r, written=True)
    titles = lambda eids: [line(f"topic_{e}") for e in eids]
    mistakes = []
    for eid, st in ((learner or {}).get("teachers", {}).get(teacher, {}) or {}).items():
        for m, n in (st.get("mistakes") or {}).items():
            if n >= 3 and r.has(f"mistake_name_{m}"):    # the ones that keep coming back
                mistakes.append({"title": line(f"mistake_name_{m}"), "topic": line(f"topic_{eid}"), "count": n})
    mistakes.sort(key=lambda m: -m["count"])
    covered = [line(f"topic_{eid}") for eid, st in sorted(
        ((learner or {}).get("teachers", {}).get(teacher, {}) or {}).items(),
        key=lambda kv: -(kv[1] or {}).get("covered_at", 0)) if (st or {}).get("covered_at")]
    return {"teacher": teacher, "title": title, "made": s["made"], "grade": s.get("grade"),
            "mastered": s["mastered"], "tried": s["tried"], "pct": s["pct"],
            "strong": titles(s["strong"]), "weak": titles(s["weak"]), "due": titles(s["due"]),
            "this_week": titles(s["this_week"]),
            "topics": [{"title": line(f"topic_{t['engine']}"), "step": t["step"], "steps": t["steps"],
                        "tried": t["tried"], "pct": t["pct"], "due": t["due"], "last_seen": t["last_seen"],
                        "full": t["step"] == t["steps"] and t["mastered"] >= t["steps"]} for t in s["topics"]],
            "goals": [{"title": line(f"goal_{g['id']}") if line.has(f"goal_{g['id']}") else _topics(line, g["engines"]),
                       "state": g["state"]} for g in s["goals"]],
            "mistakes": mistakes[:5], "covered": covered}


def _header(pdf: _Pdf, name: str, grade: Optional[str], made: Optional[int], line):
    L = 56
    pdf.text(L, pdf.y, name, size=22, bold=True)
    pdf.y -= 22
    grade_said = line("grade_" + grade) if grade and line.has("grade_" + grade) else ""
    pdf.text(L, pdf.y, f"{grade_said}   ·   {line('report_made', {'date': _date(made, line)})}"
             if grade_said else line("report_made", {"date": _date(made, line)}), size=10, grey=True)
    pdf.y -= 30


def _section_pages(pdf: _Pdf, sec: dict, line, name: str = "", heading: bool = False):
    """One teacher's section. ``heading``: its title over it (the staff room)."""
    L = 56
    R = pdf.W - 56
    if heading:
        pdf.need(140)
        pdf.box(L, pdf.y - 6, R - L, 26, (0.13, 0.65, 0.94))
        pdf.text(L + 10, pdf.y + 2, sec.get("title") or sec.get("teacher", ""), size=14, bold=True)
        pdf.y -= 34
    # the totals in (up to) three boxes – the section's own, or steps / exercises / right
    pct = sec.get("pct")
    if sec.get("boxes") is not None:
        facts = [(b.get("value", ""), b.get("label", "")) for b in sec["boxes"]][:3]
    else:
        facts = [(sec.get("mastered", 0), line("report_pdf_mastered")), (sec.get("tried", 0), line("report_pdf_tried"))]
        if pct is not None:                  # nothing to be right in: no box rather than "–"
            facts.append((f"{pct} %", line("report_pdf_right")))
    bw = (R - L - 20) / 3
    for i, (value, label) in enumerate(facts):
        x = L + i * (bw + 10)
        pdf.box(x, pdf.y - 44, bw, 54, (0.94, 0.95, 0.97))
        pdf.text(x + 12, pdf.y - 14, value, size=20, bold=True)
        pdf.text(x + 12, pdf.y - 34, label, size=9, grey=True)
    if facts:
        pdf.y -= 74
    for key, items in (("report_pdf_strong", sec.get("strong")), ("report_pdf_weak", sec.get("weak")),
                       ("report_pdf_due", sec.get("due")), ("report_pdf_week", sec.get("this_week")),
                       ("report_pdf_covered", sec.get("covered"))):
        if items:
            pdf.text(L, pdf.y, line(key), size=10, bold=True)
            for part in wrap(line.join(items), 62):
                pdf.text(L + 110, pdf.y, part, size=10)
                pdf.y -= 14
            pdf.y -= 2
    pdf.y -= 14
    # the topics
    topics = sec.get("topics") or []
    pdf.text(L, pdf.y, line("report_pdf_topics"), size=14, bold=True)
    pdf.y -= 20
    cols = [(L, line("report_pdf_topic")), (L + 200, sec.get("step_label") or line("report_pdf_step")),
            (L + 330, sec.get("tried_label") or line("report_pdf_tried")),
            (L + 395, line("report_pdf_right")), (L + 450, line("report_pdf_last"))]
    rated = pct is not None or any(t.get("pct") is not None for t in topics)
    if not rated:                                       # nothing to be right in: no column for it
        cols = [c for c in cols if c[0] != L + 395]
    for x, head in cols:
        pdf.text(x, pdf.y, head, size=9, bold=True, grey=True)
    pdf.y -= 6
    pdf.rule(L, pdf.y, R)
    pdf.y -= 16
    if any(t.get("due") for t in topics):
        pdf.box(R - 120, pdf.y + 24, 5, 5, (0.95, 0.65, 0.15))
        pdf.text(R - 110, pdf.y + 22, line("report_pdf_due_dot"), size=8, grey=True)
    if not topics and not sec.get("covered"):
        pdf.text(L, pdf.y, line("progress_none", {"name": name}), size=11, grey=True)
        pdf.y -= 18
    for t in topics:
        pdf.need(20)
        if t.get("due"):                               # due for review: a dot, as on the screen
            pdf.box(L - 11, pdf.y + 2, 5, 5, (0.95, 0.65, 0.15))
        title = t.get("title", "")
        pdf.text(L, pdf.y, title if len(title) <= 34 else title[:33] + "…", size=10)
        steps = max(int(t.get("steps") or 1), 1)
        step = min(int(t.get("step") or 0), steps)
        bx = L + 200
        pdf.box(bx, pdf.y - 1, 80, 8, (0.88, 0.9, 0.93))
        pdf.box(bx, pdf.y - 1, 80 * step / steps, 8, (0.13, 0.55, 0.3) if t.get("full") else (0.12, 0.5, 0.85))
        pdf.text(bx + 86, pdf.y, f"{step}/{steps}", size=9)
        pdf.text(L + 330, pdf.y, t.get("tried", 0), size=10)
        if rated:
            pdf.text(L + 395, pdf.y, "–" if t.get("pct") is None else f"{t['pct']} %", size=10)
        pdf.text(L + 450, pdf.y, _date(t.get("last_seen"), line), size=9, grey=True)
        if t.get("note"):                              # "leader · 84 of 90 bpm", small under the title
            pdf.y -= 11
            pdf.text(L, pdf.y, t["note"][:60], size=8, grey=True)
        pdf.y -= 18
    # the mistakes that keep coming back
    if sec.get("mistakes"):
        pdf.need(40)
        pdf.y -= 10
        pdf.text(L, pdf.y, line("report_pdf_mistakes"), size=14, bold=True)
        pdf.y -= 20
        for m in sec["mistakes"]:
            pdf.need(16)
            pdf.text(L, pdf.y, m.get("title", ""), size=10)
            pdf.text(L + 330, pdf.y, m.get("topic", ""), size=9, grey=True)
            pdf.text(R, pdf.y, f"{m.get('count', '')} x", size=9, grey=True, right=True)
            pdf.y -= 16
    # the grade's goals
    if sec.get("goals"):
        pdf.need(60)
        pdf.y -= 14
        grade = sec.get("grade")
        pdf.text(L, pdf.y, line("report_pdf_goals", {"grade": line("grade_" + grade) if grade else ""}),
                 size=14, bold=True)
        pdf.y -= 20
        for g in sec["goals"]:
            pdf.need(18)
            state = g.get("state")
            if state == "done":
                pdf.check(L, pdf.y - 1)
            elif state == "begun":
                pdf.box(L + 1, pdf.y + 1, 7, 7, (0.95, 0.65, 0.15))
            else:
                pdf.box(L + 1, pdf.y + 1, 7, 7, (0.85, 0.86, 0.88))
            pdf.text(L + 18, pdf.y, g.get("title", ""), size=10)
            if state in ("done", "begun", "not_yet"):
                pdf.text(R, pdf.y, line(f"report_goal_{state}"), size=9, grey=True, right=True)
            pdf.y -= 16
        pdf.y -= 4
        pdf.text(L, pdf.y, line("report_pdf_goals_note"), size=8, grey=True)
        pdf.y -= 12
    pdf.y -= 18


def pdf(summaries: List[dict], r, subject: str = "", teacher: str = "") -> bytes:
    """One teacher's PDF: a learner on each page (or more, if there is much)."""
    line = _Words(r, written=True)
    doc = _Pdf()
    for i, s in enumerate(summaries):
        if i:
            doc.page()
        _header(doc, f"{subject} - {s['name']}" if subject else s["name"], s.get("grade"), s["made"], line)
        _section_pages(doc, section(s, r, teacher, subject), line, s["name"])
    return doc.build()


def staffroom_pdf(learners: List[dict], r, now: Optional[float] = None) -> bytes:
    """The staff room: every teacher's section of each learner, one after the
    other – maths next to reading next to programming. ``learners``: learner
    dicts from the progress file (with their ``sections``)."""
    line = _Words(r, written=True)
    doc = _Pdf()
    for i, ln in enumerate(learners):
        if i:
            doc.page()
        secs = [sec for _, sec in sorted((ln.get("sections") or {}).items(),
                                         key=lambda kv: (kv[1].get("title") or kv[0]).lower())]
        made = int(now or time.time())
        _header(doc, line("report_pdf_staffroom", {"name": ln.get("name", "")}), ln.get("grade"), made, line)
        if ln.get("calm"):
            doc.text(56, doc.y + 2, line("calm_mode_name"), size=9, grey=True)
            doc.y -= 24                     # the first section's heading starts below it
        if not secs:
            doc.text(56, doc.y, line("progress_none", {"name": ln.get("name", "")}), size=11, grey=True)
        for sec in secs:
            _section_pages(doc, sec, line, ln.get("name", ""), heading=True)
    return doc.build()
