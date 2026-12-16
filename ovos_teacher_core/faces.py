"""The face's expressions at a lesson's moments (docs/faces.md).

A face that reacts – pleased at a right answer, thinking along when it's
hard – is one bus message, ``ovos.face.expression`` with ``{"name": …,
"seconds": …}``. ovos-gui-web draws it; a GUI that doesn't know the message,
or no screen at all, ignores it – so it is safe on any OpenVoiceOS.

A lesson marks a moment (``Session.moment("right")``) on the line just said;
the skill sends the expression after that line. ``MOMENTS`` are teacher-core's
choices; a teacher changes or adds its own with ``TeacherSkill.FACES``
(``{"right": ("loving", 3)}``), or marks any line with ``Session.face(name)``.

Calm mode: the same face for the same thing every time – only ``happy`` and
the normal face, held shorter – and a teacher can't change that. The safety
layer never shows one, and a learner can have them off (``no_faces``).
"""
from typing import Dict, Optional, Tuple

#: the bus message the face listens for
MESSAGE = "ovos.face.expression"

#: moment -> (expression, seconds). Never "sad" at a learner's answer.
MOMENTS: Dict[str, Tuple[str, float]] = {
    "right": ("happy", 3),           # a right answer
    "streak": ("proud", 3),          # a run of right answers
    "done": ("proud", 3),            # a lesson finished
    "nearly": ("almost", 3),         # nearly right (Verdict.NEARLY)
    "wrong": ("pondering", 3),       # not right yet – thinking along with the learner
    "hint": ("look-up", 2),          # a hint
    "break": ("sleepy", 3),          # "I need a break" – then the normal face again
    "quiz": ("surprised", 2),        # a quiz starts
}

#: calm mode: these moments, always ``happy``, nothing else
CALM_MOMENTS = ("right", "streak", "done")
CALM_FACE = "happy"
CALM_SECONDS = 2


def data(name: Optional[str], seconds: Optional[float] = None) -> Optional[dict]:
    """The message's data – None for no expression."""
    if not name:
        return None
    out = {"name": str(name)}
    if seconds:
        out["seconds"] = seconds
    return out


def for_moment(moment: str, own: Optional[dict] = None, calm: bool = False) -> Optional[dict]:
    """The expression for ``moment`` – the teacher's own (``own``) before
    teacher-core's – or None. Calm mode ignores the teacher's own."""
    if calm:
        return data(CALM_FACE, CALM_SECONDS) if moment in CALM_MOMENTS else None
    pick = (own or {}).get(moment, MOMENTS.get(moment))
    if pick is None:
        return None                      # a teacher may turn a moment off: {"quiz": None}
    if isinstance(pick, str):
        pick = (pick, None)
    return data(*pick)


def calm(expr: Optional[dict]) -> Optional[dict]:
    """An expression a teacher asked for itself, as calm mode allows it."""
    if not expr or expr.get("name") != CALM_FACE:
        return None
    return data(CALM_FACE, min(expr.get("seconds") or CALM_SECONDS, CALM_SECONDS))


def off_for(learner: Optional[dict]) -> bool:
    """Whether this learner has the faces turned off."""
    return bool(learner and learner.get("no_faces"))
