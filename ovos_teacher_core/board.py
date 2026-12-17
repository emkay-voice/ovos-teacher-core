"""The board: what the teacher says, written on the screen as it is said.

Hearing and reading go well together. While a lesson runs, the screen shows
the problem big at the top and, under it, the working so far – one line per
thing said, the newest one lit up – like a teacher writing on the board
while talking.

A board is plain data, so every front end can draw it its own way::

    {"title": "37 + 31 = ?",                # the problem (or the topic)
     "lines": ["30 + 30 = 60", "7 + 1 = 8"],  # the working so far, newest last
     "asking": True,                          # the newest line is a question
     "current": "7 + 1 = ?",                  # the line being said now, written
     "drawing": {...},                        # the problem's own drawing data, if any
     "step": 1,                               # the last worked step said (-1: none yet)
     "ask_step": None,                        # the step asked about now, together
     "solving": False,                        # the learner is working it out alone
     "spelling": {"word": "sol", "at": 1},    # only while a word is spelled: the letter said now lit up
     "note": "Not reviewed yet",              # a note that stays on the screen (Board.note)
     "source": [{"name": "sundhed.dk", ...}], # where the line being said comes from, drawn small under it
     "source_label": "Source: sundhed.dk"}    # how that is written, in the teacher's language

``drawing``, ``step``, ``ask_step`` and ``solving`` let a teacher draw the
working the way it is written by hand – a sum set out in columns, filled in
step by step with the carry above – rather than as lines of text.

:func:`svg` draws the plain board in Emkay's colours, for OpenVoiceOS' image page.
"""
from html import escape
from textwrap import wrap
from typing import List, Optional

KEEP = 6            # lines kept on the board, newest last

# Emkay's colours (emkay-voice/design, docs.md)
BACKGROUND = "#05070a"
CARD = "#141b24"
LINE = "#2c3846"
TEXT = "#ffffff"
DIM = "#c7d0dc"
ACCENT = "#22a7f0"
AMBER = "#ffb347"


class Board:
    def __init__(self, title: Optional[str] = None):
        self.plan = None          # calm mode: {"steps": ["Look", "Together", "You", "Done"], "at": 1}
        self.note = None          # a line that stays on the screen: "Not reviewed yet" – kept when cleared
        self.clear(title)

    def clear(self, title: Optional[str] = None, drawing: Optional[dict] = None):
        self.title, self.lines, self.drawing = title, [], drawing
        self.step, self.ask_step, self.solving = -1, None, False
        self.spelling = None

    def write(self, text: str):
        """Add a line – unless it is the title, or the line just written."""
        text = (text or "").strip()
        if not text or text == self.title or (self.lines and self.lines[-1] == text):
            return
        self.lines = (self.lines + [text])[-KEEP:]

    def snapshot(self, current: Optional[str] = None) -> dict:
        """The board while ``current`` is said (written as on the board)."""
        last = current if current is not None else (self.lines[-1] if self.lines else "")
        snap = {"title": self.title, "lines": list(self.lines), "asking": last.strip().endswith("?"),
                "current": last,
                "drawing": self.drawing, "step": self.step, "ask_step": self.ask_step,
                "solving": self.solving}
        if self.spelling:
            snap["spelling"] = dict(self.spelling)
        if self.plan:
            snap["plan"] = {"steps": list(self.plan["steps"]), "at": self.plan["at"]}
        if self.note:
            snap["note"] = self.note
        return snap


PANEL = 0.4         # the share of the width a drawing or picture beside the text takes
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
        ".gif": "image/gif", ".svg": "image/svg+xml"}


def _data_uri(data: bytes, mime: str) -> str:
    import base64
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _image(href: str, x: float, y: float, w: float, h: float) -> str:
    return (f'<image x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" '
            f'preserveAspectRatio="xMidYMid meet" href="{href}"/>')


def side(drawing: Optional[dict], x: float, y: float, w: float, h: float) -> Optional[str]:
    """A drawing or picture in the box beside the text – None when there is
    nothing to draw there.

    - ``{"kind": "picture", "path": ..., "credit": "Picture: NASA"}`` – a
      picture from the teacher's own folder, fitted, its credit under it. No
      credit, no picture: the credit must always be shown.
    - ``{"kind": "svg", "svg": "<svg …>"}`` – the teacher's own drawing (the
      Moon, a chart)."""
    import os
    kind = (drawing or {}).get("kind")
    font = 'font-family="DejaVu Sans, Arial, sans-serif"'
    if kind == "svg" and drawing.get("svg"):
        return _image(_data_uri(drawing["svg"].encode("utf-8"), "image/svg+xml"), x, y, w, h)
    if kind == "picture" and drawing.get("path") and drawing.get("credit"):
        path = drawing["path"]
        mime = MIME.get(os.path.splitext(path)[1].lower())
        if not mime or not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            href = _data_uri(f.read(), mime)
        return (_image(href, x, y, w, h - 30) +
                f'<text x="{x + w / 2:.0f}" y="{y + h - 6:.0f}" {font} font-size="18" fill="{DIM}" '
                f'text-anchor="middle">{escape(drawing["credit"])}</text>')
    return None


def svg(board: dict, width: int = 960, height: int = 600) -> str:
    """The board as an SVG picture: the title big, the working under it – and
    a drawing or picture beside it (``drawing``, see :func:`side`), or a
    drawing on the whole screen (``{"kind": "full", "svg": ...}``: a calm
    screen, no text)."""
    drawing = board.get("drawing") or {}
    if drawing.get("kind") == "full" and drawing.get("svg"):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">'
                f'<rect width="{width}" height="{height}" fill="#000"/>'
                f'{_image(_data_uri(drawing["svg"].encode("utf-8"), "image/svg+xml"), 0, 0, width, height)}</svg>')
    pad, title_size, size = 40, 72, 34
    beside = side(drawing, width * (1 - PANEL), pad + 20, width * PANEL - pad - 10, height - 2 * pad - 40) \
        if drawing.get("kind") in ("picture", "svg") else None
    full_width = width
    if beside:
        width = int(width * (1 - PANEL))          # the text keeps to the left
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {full_width} {height}">',
           f'<rect width="{full_width}" height="{height}" fill="{BACKGROUND}"/>',
           f'<rect x="16" y="16" width="{full_width - 32}" height="{height - 32}" rx="28" fill="{CARD}" '
           f'stroke="{LINE}" stroke-width="3"/>']
    if beside:
        out.append(beside)
    font = 'font-family="DejaVu Sans, Arial, sans-serif"'
    if board.get("note"):
        # a note that stays on the screen, small at the top
        out.append(f'<text x="{width / 2}" y="44" {font} font-size="18" fill="{DIM}" '
                   f'text-anchor="middle">{escape(board["note"])}</text>')
    y = pad + title_size + 10
    title = board.get("title")
    if title:
        # as big as fits the room it has (half the board when a drawing is beside it), never past it
        tsize = max(28, min(title_size, int((width - 2 * pad - 20) / (0.62 * len(title)))))
        out.append(f'<text x="{width / 2}" y="{y}" {font} font-size="{tsize}" font-weight="bold" '
                   f'fill="{TEXT}" text-anchor="middle">{escape(title)}</text>')
        y += 30
        out.append(f'<line x1="{pad + 20}" y1="{y}" x2="{width - pad - 20}" y2="{y}" stroke="{LINE}" stroke-width="3"/>')
    y += 20
    spelling = board.get("spelling")
    if spelling and spelling.get("word"):
        # the word big, one box a letter, the one being said lit up
        word = [c for c in spelling["word"] if not c.isspace()]
        at, box = spelling.get("at"), min(96, int((width - 2 * pad) / max(len(word), 1)) - 8)
        x = (width - len(word) * (box + 8)) / 2
        y += 24
        for i, c in enumerate(word):
            lit = at is None or i == at
            out.append(f'<rect x="{x}" y="{y}" width="{box}" height="{box}" rx="14" fill="{BACKGROUND}" '
                       f'stroke="{ACCENT if i == at else LINE}" stroke-width="4"/>')
            out.append(f'<text x="{x + box / 2}" y="{y + box * 0.72}" {font} font-size="{int(box * 0.62)}" '
                       f'font-weight="bold" fill="{ACCENT if i == at else (TEXT if lit else DIM)}" '
                       f'text-anchor="middle">{escape(c)}</text>')
            x += box + 8
        y += box + 10
    lines = board.get("lines") or []
    chars = int((width - 2 * pad - 40) / (size * 0.56))
    rows = []
    for i, line in enumerate(lines):
        newest = i == len(lines) - 1
        for part in wrap(line, chars) or [""]:
            rows.append((part, newest))
    source = board.get("source_label") or (
        " · ".join(x.get("name", "") for x in board.get("source") or [] if x.get("name")) or None)
    room = int((height - y - pad - (70 if board.get("plan") else 0) - (30 if source else 0)) / (size * 1.45))
    rows = rows[-room:] if room > 0 else []
    for text, newest in rows:
        y += int(size * 1.45)
        colour = (AMBER if board.get("asking") else ACCENT) if newest else DIM
        weight = ' font-weight="bold"' if newest else ""
        out.append(f'<text x="{pad + 20}" y="{y}" {font} font-size="{size}"{weight} fill="{colour}">'
                   f'{escape(text)}</text>')
    if source and rows:
        # where the line being said comes from: small and quiet, under it
        out.append(f'<text x="{pad + 20}" y="{y + 30}" {font} font-size="20" fill="{DIM}" '
                   f'font-style="italic">{escape(source)}</text>')
    plan = board.get("plan")
    if plan and plan.get("steps"):
        # calm mode: the lesson's steps along the bottom, the done ones ticked
        steps, at = plan["steps"], plan.get("at", 0)
        w = (width - 2 * pad) / len(steps)
        y0 = height - pad - 30
        for i, label in enumerate(steps):
            x = pad + i * w
            colour = ACCENT if i == at else (TEXT if i < at else LINE)
            out.append(f'<rect x="{x + 6:.0f}" y="{y0 - 26}" width="{w - 12:.0f}" height="44" rx="22" '
                       f'fill="{BACKGROUND}" stroke="{colour}" stroke-width="3"/>')
            mark = "✓ " if i < at else ""
            out.append(f'<text x="{x + w / 2:.0f}" y="{y0 + 4}" {font} font-size="22" '
                       f'fill="{colour if i == at else DIM}" text-anchor="middle"'
                       f'{" font-weight=" + chr(34) + "bold" + chr(34) if i == at else ""}>{escape(mark + label)}</text>')
    out.append("</svg>")
    return "".join(out)
