"""An answer: what is said line by line, and the board that follows along.

Some teachers are mostly answerers – the Space Teacher ("what can I see in
the sky tonight?"), the health teacher ("is 38.2 a fever?"), the cooking
teacher ("how long does an egg boil?"). Their lessons are an extra; most
people only ask. An :class:`Answer` is that kind of reply:

    a = Answer(r.pair("title_tonight")[1], place="Kvistgård", drawing={"kind": "svg", "svg": moon})
    a.add(r.pair("moon_tonight", {"phase": ...}))
    a.add(r.pair("planets_tonight", {...}))
    a.offer, a.then = "qa_offer_map", "map"        # "shall I show it on the star map?"
    self.say_answer(a)                              # from an intent
    return a                                        # from answer_question: common query

``say_answer`` says the lines one by one with the board showing each as it is
said, then asks the offer; "yes" calls the teacher's ``then_<name>(data)``.
The same answer returned from ``answer_question`` goes through OVOS' common
query, and is said, shown and followed up the same way. No learner is needed
for an answer – only for a lesson.

    a.lesson = "fractions"          # no offer of its own: "shall we practise fractions?" and the lesson
    a.add(pair, drawing=card)       # a drawing for this line only (the answer's drawing for the rest)
    a.concept, a.level = "voltage", "simple"   # "explain it simpler" is about it afterwards
"""
from typing import List, Optional, Tuple


class Answer:
    def __init__(self, title: str = "", place: str = "", drawing: Optional[dict] = None, kind: str = "",
                 conf: float = 0.8):
        self.title, self.place, self.drawing, self.kind, self.conf = title, place, drawing, kind, conf
        self.lines: List[Tuple[str, str]] = []          # (said, written)
        self.drawings: List[Optional[dict]] = []        # a line's own drawing, or None: the answer's
        self.offer: Optional[str] = None                # a dialog key asked as yes/no afterwards
        self.offer_data: Optional[dict] = None
        self.then: Optional[str] = None                 # "yes" calls the teacher's then_<name>(data)
        self.lesson: Optional[str] = None               # an engine: "shall we practise it?" when no offer
        self.concept: Optional[str] = None              # the concept explained ("explain it simpler")
        self.level: Optional[str] = None                # … and at which level

    def add(self, pair, drawing: Optional[dict] = None) -> "Answer":
        """A line: (said, written) – a Renderer.pair – or one string for both,
        and optionally a drawing shown while this line is said."""
        self.lines.append(tuple(pair) if isinstance(pair, (tuple, list)) else (pair, pair))
        self.drawings.append(drawing)
        return self

    def drawing_at(self, i: int) -> Optional[dict]:
        own = self.drawings[i] if 0 <= i < len(self.drawings) else None
        return own if own is not None else self.drawing

    @property
    def said(self) -> str:
        return " ".join(s for s, _ in self.lines)

    def board(self, upto: Optional[int] = None) -> dict:
        """The board while line ``upto`` is said (all of it when None)."""
        written = [w for _, w in self.lines]
        upto = len(written) - 1 if upto is None else upto
        b = {"title": self.title, "lines": written[:upto + 1],
             "current": written[min(upto, len(written) - 1)] if written else "",
             "asking": False, "drawing": self.drawing_at(min(upto, len(written) - 1)) if written else self.drawing}
        if self.place:
            b["place"] = self.place
        return b

    def to_data(self) -> dict:
        """As plain JSON, for common query's callback data."""
        return {"answer": self.said, "conf": self.conf, "lesson": False, "kind": "own",
                "answer_kind": self.kind, "lines": [list(x) for x in self.lines], "title": self.title,
                "place": self.place, "drawing": self.drawing, "offer": self.offer,
                "offer_data": self.offer_data, "then": self.then, "lesson_engine": self.lesson,
                "drawings": self.drawings if any(d is not None for d in self.drawings) else None,
                "concept": self.concept, "level": self.level}

    @classmethod
    def from_data(cls, data: dict) -> "Answer":
        a = cls(data.get("title") or "", data.get("place") or "", data.get("drawing"),
                data.get("answer_kind") or "", data.get("conf", 0.8))
        a.lines = [tuple(x) for x in data.get("lines") or []]
        a.offer, a.offer_data, a.then = data.get("offer"), data.get("offer_data"), data.get("then")
        a.drawings = list(data.get("drawings") or [None] * len(a.lines))
        a.lesson, a.concept, a.level = data.get("lesson_engine"), data.get("concept"), data.get("level")
        return a
