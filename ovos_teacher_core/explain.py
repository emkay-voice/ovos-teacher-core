"""Explaining a concept at three levels – and "explain it simpler" / "more technical".

Children of very different ages – and grown-ups who want more detail – ask
the same teacher what something is. So a concept can be explained three
ways, and the learner moves between them:

- ``concept_<name>_simple`` – a picture in your head (current is water in a pipe)
- ``concept_<name>_normal`` – the words and the rule
- ``concept_<name>_technical`` – more of the subject, more numbers

``concept_title_<name>`` is written at the top of the board, and
``concept_<name>.voc`` holds what is asked ("what is voltage").

The level to start at follows the learner's grade. "Explain it simpler" and
"more technical" (``explain_simpler.voc`` / ``explain_technical.voc``,
teacher-core's own, in every language) move one level, and say so at either
end. The level asked for last is used for the rest of the conversation.

A teacher turns it on with ``explain_levels = True`` on its TeacherSkill; it
then gets the intents, the :class:`Explain` session and the session command
(so "simpler" works in the middle of a lesson too). See docs/explain.md.
"""
import re
from typing import Callable, Iterable, List, Optional

from .grades import ADULT, GRADE_IDS
from .lesson import Session

LEVELS = ["simple", "normal", "technical"]


def start_level(grade: Optional[str]) -> str:
    """Where to start: the picture for the youngest (up to grade 4), the
    technical one for grade 10 and grown-ups, the words in between."""
    if not grade or grade not in GRADE_IDS:
        return "technical" if grade == ADULT else "normal"
    i = GRADE_IDS.index(grade)
    if i <= GRADE_IDS.index("g4"):
        return "simple"
    if i >= GRADE_IDS.index("g10"):
        return "technical"
    return "normal"


def move(level: str, way: int) -> Optional[str]:
    """One level simpler (``way`` -1) or more technical (+1) – None at the end."""
    i = LEVELS.index(level if level in LEVELS else "normal") + way
    return LEVELS[i] if 0 <= i < len(LEVELS) else None


def key(concept: str, level: str) -> str:
    return f"concept_{concept}_{level}"


def find(utterance: str, concepts: Iterable[str], phrases: Callable[[str], List[str]]) -> Optional[str]:
    """The concept named in ``utterance`` – the longest phrase of
    ``concept_<name>.voc`` wins ("ohms lov" over "lov")."""
    low = f" {(utterance or '').lower()} "
    best, best_len = None, 0
    for name in concepts:
        for phrase in phrases(f"concept_{name}") or []:
            p = phrase.lower().strip()
            if p and len(p) > best_len and re.search(rf"(?<!\w){re.escape(p)}(?!\w)", low):
                best, best_len = name, len(p)
    return best


def sentences(text: str) -> List[str]:
    """A paragraph as its sentences, so the board writes them one by one."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÆØÅÄÖÜÉ\"“»0-9])", text) if s.strip()]


class Explain(Session):
    """A concept said at a level, sentence by sentence, each written on the
    board as it is said, with an optional picture (``drawing``). Then, once
    per conversation, the tip that "simpler" and "more technical" work.

    ``on_explained(concept, level)`` tells the skill what was explained, so
    "simpler" right after is about it. A teacher can subclass it to offer an
    example or an experiment afterwards (override ``after``)."""

    def __init__(self, teacher, concept: str, level: str, drawing: Optional[dict] = None,
                 title: Optional[str] = None, on_explained=None, seed=None):
        super().__init__(teacher, seed)
        self.concept, self.level = concept, level if level in LEVELS else "normal"
        self.on_explained = on_explained
        if title is None:
            t = "concept_title_" + concept
            title = self.r.pair(t)[1] if self.r.has(t) else ""
        self.board.clear(title, drawing)

    def paragraph(self, k: str, data=None):
        said, _ = self.r.pair(k, data)
        for s in sentences(said):
            self._emit((s, s))

    def _run(self):
        self.paragraph(key(self.concept, self.level))
        if self.on_explained:
            self.on_explained(self.concept, self.level)
        if not self.t.told.get("explain_tip"):
            self.t.told["explain_tip"] = True
            self.say("explain_tip")
        yield from self.after()

    def after(self):
        """Hook: what comes after the explanation (an offer, an example)."""
        yield from ()
