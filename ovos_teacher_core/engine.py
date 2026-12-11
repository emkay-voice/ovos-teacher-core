"""The engine contract.

An engine makes one kind of problem: addition facts, long division, capitals
of Europe, spelling words. Engines know nothing about a school subject's
words or about languages. Everything a learner hears is made by the teacher
skill from the structured data an engine returns, using the teacher's
dialogs.

Difficulty follows three ideas:

* every engine has a grade band (``grade_from`` .. ``grade_to``) on the
  shared grade ladder (:mod:`ovos_teacher_core.grades`);
* its knobs (``params``) are the ones teachers use, in plain words – number
  range, digits, carrying never / mixed / always, which tables – never an
  abstract "level 7";
* its ``levels`` are named presets of those knobs, easy to hard, each tagged
  with the grade where it belongs. The teacher moves a learner up and down
  them. Levels can be written in the engine or loaded from the teacher's YAML.

A small engine::

    class Doubles(Engine):
        id = "doubles"
        grade_from, grade_to = "g1", "g3"
        params = [Param("max", "int", default=10, min=1, max=100)]
        levels = [Level("to_10", "g1", {"max": 10}), Level("to_50", "g2", {"max": 50})]

        def make(self, params, rng):
            n = rng.randint(1, params["max"])
            p = Problem(question="double", data={"n": n}, answer=2 * n,
                        display=f"2 × {n} = ?",
                        steps=[Step("double_add", {"n": n, "answer": 2 * n})],
                        hints=[Step("hint_double_add", {"n": n})])
            p.add_mistake(n, "forgot_to_double")
            p.add_mistake(2 * n + 1, "counted_on", nearly=True)
            return p
"""
import random
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

# how an engine suits a device
VOICE = "voice"    # works well spoken only
SCREEN = "screen"  # needs the screen
BOTH = "both"      # spoken, better with the screen

# the kinds of answer
NUMBER = "number"  # 12, -6, 0.75
TEXT = "text"      # a word or a few words: "København", "hus"
CHOICE = "choice"  # one of the problem's ``choices``
ORDER = "order"    # the problem's items in the right order


class Verdict(str, Enum):
    RIGHT = "right"
    WRONG = "wrong"
    NEARLY = "nearly"


@dataclass(frozen=True)
class Check:
    """The result of checking an answer.

    ``mistake`` names the typical mistake the answer shows ("forgot_carry"),
    if it shows one; the teacher has a dialog for it.
    """
    verdict: Verdict
    mistake: Optional[str] = None

    @property
    def right(self) -> bool:
        return self.verdict == Verdict.RIGHT


@dataclass
class Param:
    """One knob, in a teacher's terms.

    ``kind`` is "int", "float", "bool", "choice" (one of ``choices``) or
    "list" (a list of values, each in ``choices`` when choices are given).
    """
    name: str
    kind: str
    default: Any = None
    min: Optional[float] = None
    max: Optional[float] = None
    choices: Optional[List[Any]] = None

    def validate(self, value):
        if self.kind == "int" and not (isinstance(value, int) and not isinstance(value, bool)):
            raise ValueError(f"{self.name}: {value!r} is not a whole number")
        if self.kind == "float" and not isinstance(value, (int, float)):
            raise ValueError(f"{self.name}: {value!r} is not a number")
        if self.kind == "bool" and not isinstance(value, bool):
            raise ValueError(f"{self.name}: {value!r} is not true or false")
        if self.kind in ("int", "float"):
            if self.min is not None and value < self.min:
                raise ValueError(f"{self.name}: {value} is below {self.min}")
            if self.max is not None and value > self.max:
                raise ValueError(f"{self.name}: {value} is above {self.max}")
        if self.kind == "choice" and self.choices is not None and value not in self.choices:
            raise ValueError(f"{self.name}: {value!r} is not one of {self.choices}")
        if self.kind == "list":
            if not isinstance(value, list) or not value:
                raise ValueError(f"{self.name}: {value!r} is not a list")
            if self.choices is not None and any(v not in self.choices for v in value):
                raise ValueError(f"{self.name}: {value!r} has values outside {self.choices}")
        return value


@dataclass
class Level:
    """A named preset of an engine's knobs, tagged with its typical grade."""
    id: str
    grade: str
    params: Dict[str, Any] = field(default_factory=dict)
    screen: bool = False          # needs the screen (a picture to read off); left out without one


@dataclass
class Step:
    """One step of the worked solution, or one hint.

    ``key`` names a dialog in the teacher, filled with ``data``. When ``ask``
    is set the step can become a small question for the learner ("what is 7
    plus 3?"); ``ask`` is its answer and ``ask_key`` names the question's
    dialog.
    """
    key: str
    data: Dict[str, Any] = field(default_factory=dict)
    ask: Any = None
    ask_key: Optional[str] = None


@dataclass
class Problem:
    """One problem, as data.

    ``question`` names the teacher's dialog that asks it, filled with ``data``.
    ``display`` is a short written form for the screen ("7 + 5 = ?");
    ``drawing`` optional data for the teacher's picture of it.
    """
    question: str
    data: Dict[str, Any]
    answer: Any
    kind: str = NUMBER
    accepted: List[Any] = field(default_factory=list)   # answers that also count
    choices: List[Any] = field(default_factory=list)    # for CHOICE and ORDER
    display: str = ""
    drawing: Optional[Dict[str, Any]] = None
    steps: List[Step] = field(default_factory=list)
    hints: List[Step] = field(default_factory=list)     # a small nudge first, nearly the answer last
    mistakes: Dict[Any, str] = field(default_factory=dict)
    nearly: List[Any] = field(default_factory=list)     # answers that are "nearly"
    explain_after_right: Optional[bool] = None          # say the steps after a right answer too (None: the engine's)
    # filled in by Engine.generate
    engine: str = ""
    level: str = ""
    seed: int = 0

    def add_mistake(self, answer, mistake: str, nearly: bool = False):
        """Register a typical wrong answer – unless it happens to be right."""
        key = _norm(answer, self.kind)
        if answer is None or key in self._right_keys():
            return
        self.mistakes.setdefault(key, mistake)
        if nearly and key not in self.nearly:
            self.nearly.append(key)

    def _right_keys(self):
        return {_norm(a, self.kind) for a in [self.answer, *self.accepted]}

    def to_dict(self) -> dict:
        d = asdict(self)
        d["mistakes"] = [[k, v] for k, v in self.mistakes.items()]  # keys may not be strings
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Problem":
        d = dict(d)
        d["steps"] = [Step(**s) for s in d.get("steps", [])]
        d["hints"] = [Step(**s) for s in d.get("hints", [])]
        d["mistakes"] = {_norm(k, d.get("kind", NUMBER)): v for k, v in d.get("mistakes", [])}
        return cls(**d)


class Engine:
    """Base class for every engine. Subclasses set the class attributes and
    write :meth:`make`; they may override :meth:`check` and :meth:`near`."""
    id: str = ""
    grade_from: str = ""
    grade_to: str = ""
    voice_fit: str = VOICE
    params: List[Param] = []
    levels: List[Level] = []
    explain_after_right: bool = False   # say the working after a right answer too (Problem can override)
    max_hints: Optional[int] = None     # with a hint(problem, given, n) hook: how many it may give

    # ---- levels --------------------------------------------------------
    def level(self, level_id: str) -> Level:
        for lvl in self.levels:
            if lvl.id == level_id:
                return lvl
        raise KeyError(f"{self.id}: no level {level_id!r}")

    def level_index(self, level_id: str) -> int:
        return [lvl.id for lvl in self.levels].index(level_id)

    def needs_screen(self, level_id: str) -> bool:
        """Can this level only be done with the screen? The whole engine when its
        ``voice_fit`` is SCREEN, else the level marked ``screen: true``."""
        return self.voice_fit == SCREEN or self.level(level_id).screen

    def usable_levels(self, screen: bool = True) -> List[Level]:
        """The levels that can be done – all of them with a screen."""
        return [lvl for lvl in self.levels if screen or not self.needs_screen(lvl.id)]

    def resolve(self, level: Level) -> Dict[str, Any]:
        """The level's knobs with defaults filled in, checked."""
        values = {p.name: p.default for p in self.params}
        unknown = set(level.params) - set(values)
        if unknown:
            raise ValueError(f"{self.id}/{level.id}: unknown knobs {sorted(unknown)}")
        values.update(level.params)
        for p in self.params:
            p.validate(values[p.name])
        return values

    # ---- problems ------------------------------------------------------
    def generate(self, level_id: str, seed: Optional[int] = None) -> Problem:
        """Make a problem at a level. The same seed gives the same problem."""
        if seed is None:
            seed = random.randrange(2 ** 31)
        params = self.resolve(self.level(level_id))
        problem = self.make(params, random.Random(seed))
        problem.engine, problem.level, problem.seed = self.id, level_id, seed
        return problem

    def make(self, params: Dict[str, Any], rng: random.Random) -> Problem:
        raise NotImplementedError

    def problem_for(self, data: Dict[str, Any]) -> Optional[Problem]:
        """Homework help: the problem for values the teacher heard
        ("3x + 4 = 19" -> {"a": 3, "b": 4, "c": 19}). None if this engine
        can't make that problem."""
        return None

    # ---- answers -------------------------------------------------------
    def check(self, problem: Problem, answer) -> Check:
        """Right, wrong or nearly, and the typical mistake if it is one."""
        if answer is None:
            return Check(Verdict.WRONG)
        key = _norm(answer, problem.kind)
        if key in problem._right_keys():
            return Check(Verdict.RIGHT)
        mistake = problem.mistakes.get(key)
        if key in problem.nearly or self.near(problem, answer):
            return Check(Verdict.NEARLY, mistake)
        return Check(Verdict.WRONG, mistake)

    def near(self, problem: Problem, answer) -> bool:
        """Is a wrong answer nearly right? By default: a text one letter off
        (for words of four letters or more), or an order with one pair swapped."""
        if problem.kind == TEXT:
            given, right = _norm(answer, TEXT), _norm(problem.answer, TEXT)
            return len(right) >= 4 and _distance(given, right) == 1
        if problem.kind == ORDER:
            given, right = list(answer), list(problem.answer)
            if len(given) != len(right):
                return False
            off = [i for i, (a, b) in enumerate(zip(given, right)) if a != b]
            return len(off) == 2 and off[1] == off[0] + 1 and \
                given[off[0]] == right[off[1]] and given[off[1]] == right[off[0]]
        return False


# ---- helpers ---------------------------------------------------------------

def _norm(value, kind):
    """A comparable form of an answer."""
    if kind == NUMBER:
        try:
            f = float(value)
        except (TypeError, ValueError):
            return value
        return int(f) if f.is_integer() else round(f, 9)
    if kind == TEXT:
        text = unicodedata.normalize("NFC", str(value)).casefold()
        text = re.sub(r"[^\w\s-]", "", text)
        return re.sub(r"\s+", " ", text).strip()
    if kind == ORDER:
        return tuple(value)
    return value


def _distance(a: str, b: str) -> int:
    """Edit distance (insert, delete, change, swap two letters)."""
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            if prev2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


@dataclass
class Topic:
    """A topic of a teacher that has no engine for it – it teaches its own
    way (the dance teacher's dances, the music teacher's songs). It still
    names the topic and its grades, so the pipeline, the catalogue, school
    time and the announcement know what the teacher teaches.
    ``TeacherSkill.make_topics()`` gives them."""
    id: str
    grade_from: str = "p4"
    grade_to: str = "a"
