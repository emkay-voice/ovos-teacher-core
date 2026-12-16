"""Lessons: the way Emkay teaches, the same in every teacher.

* :class:`Lesson` – I show you, we do one together, you practise. Also quick
  practice ("give me ten") and review, which are practice only.
* :class:`Homework` – explains a problem the learner brings, step by step,
  then offers to do one like it together.
* :class:`Quiz` – several learners take turns, each at their own level.

Everything is text in, text out, so lessons are tested without OpenVoiceOS
and can be used from any front end::

    turn = lesson.start()              # Turn(lines=[...], expect=True)
    while not lesson.done:
        turn = lesson.respond(heard)   # the learner's words, or None if silent

``Turn.lines`` are said in order; when ``expect`` is true the last line is a
question. ``Turn.boards`` holds, for each line, the board to show while it is
said (see :mod:`ovos_teacher_core.board`): the problem and the working so far,
written. "Hint", "say it again", "I don't know" and "stop" work everywhere.

The dialogs a lesson uses are shared (teacher-core's ``locale/``) except the
subject's own, which every teacher has: ``topic_<engine>``,
``q_<question>``, ``step_<key>``, ``ask_<ask_key>``, its hint keys,
``mistake_<mistake>`` and, if it likes, ``answer_<question>`` and
``pattern_<mistake>``.
"""
import random
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, Optional

from . import adaptive, faces
from .board import Board
from .speech import AnswerReader, _words, in_lang
from .grades import ADULT
from .safety import Safety
from .engine import Level, Engine, Problem, Step, Verdict


@dataclass
class Turn:
    lines: List[str]
    expect: bool
    display: Optional[str] = None
    done: bool = False
    boards: List[dict] = None      # one per line: what the screen shows while it is said
    answer_lang: Optional[str] = None   # the answer is expected in this language (not the teacher's)
    answer_mode: Optional[str] = None   # "speech", "text" or "either": how it may be given
    live: Optional[dict] = None   # {"until": [events], "timeout": s}: the next sentence goes to the pipeline


@dataclass
class Teacher:
    """What a lesson needs from the teacher skill."""
    id: str                       # the teacher's name in the learners file: "math"
    engines: Dict[str, Engine]
    renderer: "object"            # speech.Renderer
    reader: "object"              # speech.AnswerReader
    progress: "object"            # progress.Progress
    practice_count: int = 6
    explain: str = "normal"       # "short": skip "I show you" when the level is known
    screen: bool = True           # False: no screen – levels that need one are left out
    told: dict = field(default_factory=dict)   # what has been said once already (shared by lessons)
    safety: "object" = None       # safety.Safety – made from the renderer's language if not given
    faces: dict = field(default_factory=dict)  # the teacher's own expressions per moment (faces.py)


class _Stop(Exception):
    pass


class _Pause(Exception):
    pass


class _Safe(Exception):
    """A child told something serious: the safety layer takes over (safety.py)."""

    def __init__(self, kind: str, danger: bool):
        super().__init__(kind)
        self.kind, self.danger = kind, danger


class Session:
    """The plumbing every kind of lesson shares."""

    def __init__(self, teacher: Teacher, seed: Optional[int] = None):
        self.t = teacher
        self.r = teacher.renderer
        self.rng = random.Random(seed)
        self.display = None
        self.last_problem: Optional[Problem] = None
        self._recent = []
        self.done = False
        self.board = Board()
        self._out = []
        self._boards = []
        self._gen = None
        self.listening = True          # False: the next turn is a pause, nobody is asked anything
        self._answer_how = (None, None)  # (answer_lang, answer_mode) of the question being asked
        self._live = None                # set by live(): the next sentence is not for the lesson
        # every lesson listens for a child telling something serious – it can't be turned off
        self.safety = teacher.safety or Safety(teacher.renderer.lang)
        self.safe_stopped = False        # True when the safety layer ended it (nothing more is said)
        self.stopped = False             # True when it ended early ("stop", a pause, the safety layer)
        self.calm = False                # calm mode for this learner (set_calm)

    # ---- public --------------------------------------------------------
    def start(self) -> Turn:
        self._gen = self._wrapped()
        try:
            next(self._gen)
            return self._turn(True)
        except StopIteration:
            return self._turn(False)

    def respond(self, heard: Optional[str]) -> Turn:
        if self.done:
            return Turn([], False, self.display, True, [])
        try:
            self._gen.send(heard)
            return self._turn(True)
        except StopIteration:
            return self._turn(False)

    def stop(self) -> Turn:
        if not self.done:
            self.stopped = True
            if self._gen:
                self._gen.close()
            self._finish(stopped=True)
        return self._turn(False)

    # ---- for subclasses ------------------------------------------------
    def _run(self):
        yield from ()

    def _finish(self, stopped=False):
        self.done = True

    def say(self, key, data=None):
        self._emit(self.r.pair(key, data))

    def _emit(self, line):
        """Say a line, and write it on the board. ``line`` is (said, written)."""
        said, written = line if isinstance(line, tuple) else (line, line)
        self.board.write(written)
        self._out.append(said)
        self._boards.append(self.board.snapshot(current=written))

    def _face_learners(self) -> List[dict]:
        """Whoever sees the face now: the learner, or the quiz's (the one whose turn it is)."""
        one = getattr(self, "turn_learner", None) or getattr(self, "learner", None)
        return [one] if one else list(getattr(self, "learners", None) or [])

    def _mark(self, expr: Optional[dict]):
        """Put an expression on the line just said – the skill sends it after the line."""
        if not expr or not self._boards or self.safe_stopped or self._boards[-1] is None:
            return
        if any(faces.off_for(ln) for ln in self._face_learners()):
            return
        self._boards[-1]["face"] = expr

    def moment(self, name: str):
        """The face for one of a lesson's moments (faces.MOMENTS: right, nearly,
        wrong, hint, break, quiz, done …), on the line just said."""
        self._mark(faces.for_moment(name, self.t.faces, self.calm))

    def face(self, name: str, seconds: Optional[float] = 3):
        """A teacher's own expression on the line just said – "loving" at a good
        dish. Kept short; calm mode lets only "happy" through."""
        expr = faces.data(name, seconds)
        self._mark(faces.calm(expr) if self.calm else expr)

    def _turn(self, expect):
        lines, self._out = self._out, []
        boards, self._boards = self._boards, []
        (answer_lang, answer_mode), self._answer_how = self._answer_how, (None, None)
        live, self._live = (self._live, None) if not self.done else (None, None)
        return Turn(lines, expect and self.listening and not self.done, self.display, self.done, boards,
                    answer_lang, answer_mode, live)

    def _wrapped(self):
        try:
            yield from self._run()
            self._finish()
        except _Stop:
            self.stopped = True
            self._finish(stopped=True)
        except _Pause:
            self.stopped = True
            self.say("lesson_paused")
            self._finish(stopped=True)
        except _Safe as safe:
            # calm and kind, a grown-up, the helpline – and the lesson stops. No
            # summary, no "bye", and nothing about it is kept anywhere.
            self.done = self.safe_stopped = self.stopped = True
            self.listening = False
            for board in self._boards:      # no expression at all – calm and neutral
                if board:
                    board.pop("face", None)
            for said, board in self.safety.response(safe.kind, self.r, safe.danger, self.grownup()):
                self._out.append(said)
                self._boards.append(board)

    def grownup(self) -> bool:
        """True only when everyone in the session is known to be a grown-up
        (grade ``a``) – the safety layer then answers as to a grown-up."""
        learner = getattr(self, "learner", None)
        if learner:
            return learner.get("grade") == ADULT
        learners = getattr(self, "learners", None) or []
        return bool(learners) and all((ln or {}).get("grade") == ADULT for ln in learners)

    def spell(self, word: str, lang: Optional[str] = None, slow: bool = False):
        """Spell ``word`` letter by letter with the letter names of ``lang``
        (the teacher's own if None; another language is said in its voice).
        The board shows the word, one box a letter. ``slow``: one letter at a
        time, each lit up as it is said, with a pause between them."""
        from . import spelling
        lang = lang or self.r.lang
        own = lang.lower() == (self.r.lang or "").lower()
        if not slow:
            self.board.spelling = {"word": word, "at": None}
            said = spelling.say(word, lang, voice_lang=None if own else self.r.lang)
            self._out.append(said)
            self._boards.append(self.board.snapshot(current=" ".join(spelling.letters(word))))
            return
        at = 0
        for group in spelling._groups(word, lang):
            self.board.spelling = {"word": word, "at": at}
            said = spelling._said(group, lang)
            self._out.append(said if own else in_lang(said, lang))
            self._boards.append(self.board.snapshot(current="".join(group)))
            at += len(group)

    def set_calm(self, on: bool):
        """Calm mode: short lines, the same words each time, quiet praise, the
        plan said first and shown, and how many are left (docs/calm.md)."""
        self.calm = bool(on)
        self.r.calm = self.calm

    def plan(self, steps, count: Optional[int] = None):
        """Calm mode: "First … Then … Then we are done.", and the steps on the board.

        ``steps``: the session's own steps, ``[("talk", {"topic": …}), ("questions",
        {"count": 3})]`` – said with ``calm_step_<key>`` and shown with
        ``calm_label_<key>`` (the teacher's or teacher-core's). A lesson gives its
        phases and count: ``plan(["show", "together", "practise"], 6)``."""
        if not self.calm:
            return
        if count is not None or all(isinstance(x, str) for x in steps):
            known = [("show", {}), ("together", {}), ("practise", {"count": count})]
            steps = [(k, d) for k, d in known if k in steps]
        for i, (k, d) in enumerate(steps):
            self.say("calm_first" if i == 0 else "calm_then", {"step": self.r.line("calm_step_" + k, d)})
        self.say("calm_end")
        self.board.plan = {"steps": [self.r.pair("calm_label_" + k, d)[1] for k, d in steps]
                           + [self.r.pair("calm_label_done")[1]], "at": 0}

    def say_sourced(self, key: str, data=None, sources: Optional[List[dict]] = None):
        """Say a line, and show where it comes from small under it on the screen
        (``sources``: ``[{"name": "sundhed.dk", "title": …, "url": …, "checked": …}]``)."""
        said, written = self.r.pair(key, data)
        self._emit((said, written))
        if sources:
            names = []
            for x in sources:
                if x.get("name") and x["name"] not in names:
                    names.append(x["name"])
            snap = self._boards[-1]
            snap["source"] = [dict(x) for x in sources]
            snap["source_label"] = self.r.pair("source_line", {"sources": self.r.join(names)})[1]

    def plan_at(self, i: int):
        if self.board.plan:
            self.board.plan["at"] = i

    def live(self, line, until=("ovos.utterance.handled",), timeout: float = 30):
        """Say ``line`` ("say something to me"), then let the next sentence go
        to the assistant itself – the real pipeline – instead of the lesson.
        The lesson goes on when one of the events in ``until`` comes (or after
        ``timeout`` seconds), and gets ``{"event": name, "data": {...},
        "utterance": what was said}`` back – None if nothing came. So a lesson
        can show something live and talk about what really happened::

            got = yield from self.live(self.r.pair("say_something"), until=["emkay.xray.turn"])
        """
        self._emit(line)
        self._live = {"until": list(until), "timeout": timeout}
        got = yield
        return got if isinstance(got, dict) else None

    def take_break(self):
        """A break: the lesson waits quietly until the child is ready – then the
        question is asked again. A long, quiet break ends the lesson kindly."""
        self.say("break_start")
        self.moment("break")
        quiet = 0
        while True:
            heard = yield
            if heard is None or not heard.strip():
                quiet += 1
                if quiet >= 20:
                    raise _Pause()
                continue
            kind = self.safety.heard(heard, in_lesson=True)
            if kind:
                raise _Safe(kind, self.safety.danger(heard))
            if self.t.reader.command(heard) == "stop":
                raise _Stop()
            self.say("break_back")
            return

    def ask(self, line, problem=None, answer_lang: Optional[str] = None, answer_mode: Optional[str] = None):
        """Say ``line`` and wait: ("answer", value) or ("command", name).

        ``answer_lang``: the answer is expected in another language than the
        teacher's ("hvad hedder hund på engelsk?" – answered in en-US); it is
        sent to the listener as ``request_lang``. ``answer_mode``: "speech",
        "text" (written, e.g. spelling) or "either" – a hint a device with a
        keyboard can use to open its text field. Others ignore both."""
        silent = misheard = 0
        while True:
            self._emit(line)
            self._answer_how = (answer_lang, answer_mode)
            heard = yield
            kind = self.safety.heard(heard or "", in_lesson=True)
            if kind:
                raise _Safe(kind, self.safety.danger(heard))
            if heard is None or not heard.strip():
                # some children think for a long time – that is fine. First a
                # kind word and the question again, then a gentle check, and
                # only then a pause.
                silent += 1
                if silent >= 3:
                    raise _Pause()
                self.say("take_your_time" if silent == 1 else "still_there")
                continue
            kind, value = self.t.reader.read(heard, problem)
            if kind == "command" and value == "stop":
                raise _Stop()
            if kind == "command" and value == "pause":
                # "I need a break": calm, and on from where we were
                yield from self.take_break()
                silent = misheard = 0
                continue
            if kind == "command" and value == "repeat":
                continue
            if kind == "nothing":
                # not understood – twice we ask again; the third time we go on
                # (with help), so a child is never stuck in a loop of "what?"
                misheard += 1
                if misheard >= 3:
                    return "nothing", None
                self.say("didnt_understand")
                continue
            return kind, value

    def problem(self, engine: Engine, level: str) -> Problem:
        """A new problem – not one of the last few again, if it can be helped."""
        for _ in range(12):
            p = engine.generate(level, self.rng.randrange(2 ** 31))
            if p.data not in self._recent:
                break
        self._recent = (self._recent + [p.data])[-3:]
        self.display, self.last_problem = p.display, p
        self.board.clear(self.title(p), p.drawing)
        return p

    def title(self, p: Problem) -> str:
        """The problem at the top of the board, written the way this language
        writes it (``write_q_<question>``: "2/3 af 36 = ?", "56 : 8 = ?",
        "14.35 → 15.10") – else the engine's own ``display``."""
        own = self.r.variants("write_q_" + p.question)
        return self.r.fill(own[0], p.data, written=True) if own else p.display

    def question(self, p: Problem):
        return self.r.pair("q_" + p.question, p.data)

    def step(self, i: int, s):
        """Say worked step ``i``; the board knows how far the working has come."""
        self.board.step, self.board.ask_step = i, None
        self.say("step_" + s.key, s.data)

    def steps(self, p: Problem):
        for i, s in enumerate(p.steps):
            self.step(i, s)

    def answer(self, p: Problem):
        self.board.step, self.board.ask_step = len(p.steps), None
        key = "answer_" + p.question
        self.say(key if self.r.has(key) else "answer_is", {**p.data, "answer": p.answer})

    def together(self, engine: Engine, p: Problem):
        """We do one together: the steps become small questions. A problem
        whose steps ask nothing is asked straight away, with help at hand."""
        self.say("together_intro")
        if not any(s.ask is not None for s in p.steps):
            yield from self.solve(engine, p)
            return
        self.say("q_" + p.question, p.data)
        # the steps after the last small question usually say the answer:
        # they wait until the learner has given it
        last_ask = max(i for i, s in enumerate(p.steps) if s.ask is not None)
        for i, s in enumerate(p.steps[:last_ask + 1]):
            if s.ask is None:
                self.step(i, s)
                continue
            self.board.ask_step = i
            kind, value = yield from self.ask(self.r.pair("ask_" + s.ask_key, s.data))
            if kind == "answer" and _same(value, s.ask):
                self.say("praise_short")
            else:
                self.say("together_help")
            self.step(i, s)
        line, hinted = self.r.pair("together_final", p.data), False
        while True:
            kind, value = yield from self.ask(line, p)
            if kind == "command" and value == "hint" and p.hints and not hinted:
                self.say(p.hints[0].key, p.hints[0].data)
                self.moment("hint")
                line, hinted = self.r.pair("ask_again"), True
                continue
            break
        if kind == "answer" and engine.check(p, value).right:
            self.board.step = len(p.steps)
            self.say("right", {"answer": p.answer})
            self.moment("right")
        else:
            for i in range(last_ask + 1, len(p.steps)):
                self.step(i, p.steps[i])
            self.answer(p)

    def solve(self, engine: Engine, p: Problem, streak: int = 0):
        """One problem on your own. Returns (result, mistake)."""
        q = self.question(p)
        line, hints, tries, mistake = q, 0, 0, None
        given, taken = None, set()          # the last answer, and choices a hint took away
        self.board.solving = True

        def hint():
            nonlocal hints
            step = self.hint_for(engine, p, hints, given, taken)
            hints += 1
            if step is None:
                return False
            self.say(step.key, step.data)
            self.moment("hint")
            return True

        while True:
            kind, value = yield from self.ask(line, p)
            line = q
            if kind == "command" and value == "hint":
                while hints < self._hint_count(engine, p):
                    if hint():
                        line = self.r.pair("ask_again")
                        break
                else:
                    self.say("no_more_hints")
                continue
            if kind == "nothing" or kind == "command" and value == "dont_know":
                self.say("explain_intro")
                self.steps(p)
                self.answer(p)
                return adaptive.WRONG, mistake
            if kind != "answer":
                self.say("didnt_understand")
                continue
            given = value
            check = engine.check(p, value)
            if check.right:
                self.board.step = len(p.steps)
                if hints or tries:
                    self.say("right_after_help", {"answer": p.answer})
                    self.moment("right")
                    self._explain_right(engine, p)
                    return adaptive.RIGHT_WITH_HELP, mistake
                self.say("right_streak" if streak >= 2 else "right",
                         {"answer": p.answer, "streak": streak + 1})
                self.moment("streak" if streak >= 2 else "right")
                self._explain_right(engine, p)
                return adaptive.RIGHT, None
            tries += 1
            mistake = check.mistake or mistake
            if tries == 1:
                data = {**p.data, "given": value, "answer": p.answer}
                nearly = check.verdict == Verdict.NEARLY
                self.say("nearly" if nearly else "not_quite")
                self.moment("nearly" if nearly else "wrong")
                if check.mistake and self.r.has("mistake_" + check.mistake):
                    self.say("mistake_" + check.mistake, data)
                else:
                    while hints < self._hint_count(engine, p) and not hint():
                        pass
                line = self.r.pair("try_again")
                continue
            self.say("explain_intro")
            self.steps(p)
            self.answer(p)
            return adaptive.WRONG, mistake

    def _explain_right(self, engine: Engine, p: Problem):
        """The working after a right answer too, when the engine or the problem
        asks for it (``explain_after_right``) – "what is in common, and what is
        different" is worth hearing also when you knew it."""
        flag = getattr(p, "explain_after_right", None)
        if flag is None:
            flag = getattr(engine, "explain_after_right", False)
        if flag and p.steps:
            self.steps(p)

    @staticmethod
    def _hint_count(engine: Engine, p: Problem) -> int:
        return getattr(engine, "max_hints", None) or len(p.hints)

    def hint_for(self, engine: Engine, p: Problem, n: int, given=None, taken=None) -> Optional[Step]:
        """The ``n``-th hint, knowing the answer just given.

        An engine may make it itself: ``hint(problem, given, n)`` returning a
        Step (or None for none). Otherwise it is ``p.hints[n]`` – and a hint
        with a ``not_it`` field (or the built-in ``Step("hint_not_it")``) on a
        choice problem gets a wrong choice that isn't the one just said, nor
        one already taken away: "it isn't Easter"."""
        own = getattr(engine, "hint", None)
        if callable(own):
            step = own(p, given, n)
            if step is not None or not p.hints:
                return step
        if n >= len(p.hints):
            return None
        step = p.hints[n]
        if step.key == "hint_not_it" or "not_it" in (step.data or {}):
            taken = taken if taken is not None else set()
            left = [c for c in (p.choices or []) if not _same(c, p.answer)
                    and not (given is not None and _same(c, given)) and c not in taken]
            if not left:
                return None
            pick = self.rng.choice(left)
            taken.add(pick)
            step = Step(step.key, {**(step.data or {}), "not_it": pick})
        return step

def _same(a, b):
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().casefold() == str(b).strip().casefold()


class Lesson(Session):
    """I show you, we do one together, you practise – or practice only.

    ``mode`` is "lesson", "explain" (shown and done together again, whatever
    the learner's level – "explain it to me again"), "quick" (practice only,
    ``count`` problems) or "review" (practice only, on a mastered level that
    is due). A lesson that shows an example starts with the teacher's
    ``intro_<engine>`` dialog, if it has one: what this is and how it is done.
    """

    def __init__(self, teacher: Teacher, learner: dict, engine_id: str, level: Optional[str] = None,
                 mode: str = "lesson", count: Optional[int] = None, seed: Optional[int] = None):
        super().__init__(teacher, seed)
        self.learner = learner
        self.engine = teacher.engines[engine_id]
        st = teacher.progress.state(learner, teacher.id, engine_id)
        self.placing = teacher.progress.tried(learner, teacher.id, engine_id) == 0
        self.level = level or st.get("level") or adaptive.start_level(self.engine, learner["grade"])
        self.left_out = not teacher.screen and len(self.engine.usable_levels(False)) < len(self.engine.levels)
        self.level = self._usable(self.level)
        self.mode = mode
        self.count = count or {"review": 4, "explain": 3}.get(mode, teacher.practice_count)
        known = st["levels"].get(self.level, {}).get("tried", 0) > 0
        if mode == "explain":
            self.phases = ["show", "together", "practise"]
        elif mode != "lesson":
            self.phases = ["practise"]
        elif known:
            self.phases = ["practise"] if teacher.explain == "short" else ["together", "practise"]
        else:
            self.phases = ["show", "together", "practise"]
        self.results: List[str] = []
        self.right = self.total = self.levels_up = 0
        self.streak = 0

    def _topic(self):
        return self.r.line("topic_" + self.engine.id)

    def _usable(self, level_id: str, step: int = 0) -> str:
        """``level_id`` if it can be done here, else the nearest one that can – a
        lower one first (``step`` -1/+1: only further down/up). Without a screen,
        levels that need one are left out."""
        if self.t.screen or not self.engine.needs_screen(level_id):
            if step == 0:
                return level_id
        ids = [lvl.id for lvl in self.engine.levels]
        i = ids.index(level_id)
        ok = lambda k: self.t.screen or not self.engine.needs_screen(ids[k])
        if step:
            k = i + step
            while 0 <= k < len(ids) and not ok(k):
                k += step
            return ids[k] if 0 <= k < len(ids) else None
        for k in list(range(i - 1, -1, -1)) + list(range(i + 1, len(ids))):
            if ok(k):
                return ids[k]
        return level_id

    def _run(self):
        name = self.learner["name"]
        self.set_calm(self.learner.get("calm"))
        self.board.clear(self._topic())
        key = {"lesson": "lesson_intro", "explain": "explain_again", "quick": "quick_intro",
               "review": "lesson_review"}[self.mode]
        self.say(key, {"topic": self._topic(), "name": name, "count": self.count})
        self.plan(self.phases, self.count)
        stage = 0
        if self.left_out and not self.t.told.get("screen"):
            self.t.told["screen"] = True          # once: some of this needs a screen
            self.say("screen_left_out", {"topic": self._topic()})
        if "show" in self.phases:
            if self.r.has("intro_" + self.engine.id):
                self.say("intro_" + self.engine.id)
            p = self.problem(self.engine, self.level)
            self.say("show_intro")
            self.say("q_" + p.question, p.data)
            self.steps(p)
            self.answer(p)
            stage += 1
        if "together" in self.phases:
            self.plan_at(stage)
            yield from self.together(self.engine, self.problem(self.engine, self.level))
            stage += 1
        self.plan_at(stage)
        if self.mode in ("lesson", "explain"):
            self.say("practice_intro", {"count": self.count})
        for i in range(self.count):
            left = self.count - i
            if self.calm and i:
                # how many are left – and a warning before it ends
                self.say("calm_last" if left == 1 else "calm_two_left" if left == 2 else "calm_left", {"left": left})
            elif i:
                self.say("next_problem", {"n": i + 1, "count": self.count})
            p = self.problem(self.engine, self.level)
            result, mistake = yield from self.solve(self.engine, p, self.streak)
            self._record(result, mistake)

    def _record(self, result, mistake):
        t, ln, eid = self.t, self.learner, self.engine.id
        self.total += 1
        self.right += adaptive.is_right(result)
        self.streak = self.streak + 1 if result == adaptive.RIGHT else 0
        self.results.append(result)
        t.progress.record(ln, t.id, eid, self.level, result, mistake)
        if self.mode == "review":
            return
        step = adaptive.move(self.results, self.placing)
        data = {"topic": self._topic(), "name": ln["name"]}
        if step == "up":
            old = self.level
            nxt = self._usable(self.level, +1)
            if nxt:
                self.level = nxt
                self.levels_up += 1
                self.say("level_up", data)
            else:
                self.say("top_level", data)
            t.progress.set_level(ln, t.id, eid, self.level, mastered=old)
            self.results = []
        elif step == "down" and self._usable(self.level, -1):
            self.level = self._usable(self.level, -1)
            self.placing = False
            t.progress.set_level(ln, t.id, eid, self.level)
            self.say("level_down", data)
            self.results = []

    def _finish(self, stopped=False):
        if self.done:
            return
        self.done = True
        t, ln, eid = self.t, self.learner, self.engine.id
        if self.board.plan:
            self.plan_at(len(self.board.plan["steps"]) - 1)     # done
        st = t.progress.state(ln, t.id, eid)
        st["level"] = st.get("level") or self.level
        if self.mode == "review" and self.total:
            t.progress.reviewed(ln, t.id, eid, self.level, passed=self.right >= self.total - 1)
        if not stopped and self.total:
            t.progress.covered(ln, t.id, eid)
        pattern = adaptive.mistake_pattern(st)
        t.progress.save()
        if stopped and not self.total:
            self.say("bye", {"name": ln["name"]})
            return
        if self.total:
            self.say("summary", {"right": self.right, "total": self.total, "name": ln["name"]})
            if not stopped:
                self.moment("done")
        if self.levels_up:
            self.say("summary_level_up", {"name": ln["name"]})
        if pattern and self.r.has("pattern_" + pattern):
            self.say("pattern_" + pattern, {"topic": self._topic()})
            t.progress.talked_about(ln, t.id, eid, pattern)
            t.progress.save()
        self.say("bye", {"name": ln["name"]})


class Homework(Session):
    """Explain a problem the learner brought, then offer one like it together."""

    def __init__(self, teacher: Teacher, engine_id: str, problem: Problem, seed: Optional[int] = None):
        super().__init__(teacher, seed)
        self.engine = teacher.engines[engine_id]
        self.p = problem
        self.display, self.last_problem = problem.display, problem
        self.board.clear(self.title(problem), problem.drawing)

    def _run(self):
        # homework is the learner's own: best when they find the answer
        # themselves, with the steps as small questions – or shown, if they'd rather
        kind, value = (None, None)
        if any(s.ask is not None for s in self.p.steps) and self.r.has("homework_together"):
            kind, value = yield from self.ask(self.r.pair("homework_together", self.p.data))
        if kind == "command" and value == "yes":
            yield from self.together(self.engine, self.p)
        else:
            self.say("homework_intro")
            self.say("q_" + self.p.question, self.p.data)
            self.steps(self.p)
            self.answer(self.p)
        kind, value = yield from self.ask(self.r.pair("homework_offer"))
        if kind == "command" and value == "yes":
            yield from self.together(self.engine, self.problem(self.engine, self.p.level or self.engine.levels[0].id))
        self.say("bye", {})


class Concept(Session):
    """What a word means – "what is a denominator?" – said and written, then
    an example worked through if the learner wants one."""

    def __init__(self, teacher: Teacher, concept: str, engine_id: Optional[str] = None,
                 level: Optional[str] = None, seed: Optional[int] = None):
        super().__init__(teacher, seed)
        self.concept, self.level = concept, level
        self.engine = teacher.engines.get(engine_id) if engine_id else None
        self.board.clear(self.r.pair("concept_title_" + concept)[1] if self.r.has("concept_title_" + concept)
                         else "", None)

    def _run(self):
        self.say("concept_" + self.concept)
        if self.engine is None:
            self.say("bye", {})
            return
        kind, value = yield from self.ask(self.r.pair("concept_offer"))
        if kind == "command" and value == "yes":
            p = self.problem(self.engine, self.level or self.engine.levels[0].id)
            self.say("concept_example")
            self.say("q_" + p.question, p.data)
            self.steps(p)
            self.answer(p)
            kind, value = yield from self.ask(self.r.pair("homework_offer"))
            if kind == "command" and value == "yes":
                yield from self.together(self.engine, self.problem(self.engine, self.level or self.engine.levels[0].id))
        self.say("bye", {})


class Quiz(Session):
    """Several learners take turns, each at their own level of one engine."""

    def __init__(self, teacher: Teacher, learners: List[dict], engine_id: str,
                 rounds: int = 3, seed: Optional[int] = None):
        super().__init__(teacher, seed)
        self.learners = learners
        self.engine = teacher.engines[engine_id]
        self.rounds = rounds
        self.score = {l["name"]: 0 for l in learners}

    def _level(self, learner):
        st = self.t.progress.state(learner, self.t.id, self.engine.id)
        return st.get("level") or adaptive.start_level(self.engine, learner["grade"])

    def _run(self):
        names = [l["name"] for l in self.learners]
        self.say("quiz_intro", {"names": self.r.join(names),
                                "rounds": self.rounds, "topic": self.r.line("topic_" + self.engine.id)})
        self.moment("quiz")
        for _ in range(self.rounds):
            for learner in self.learners:
                self.turn_learner = learner
                self.say("quiz_turn", {"name": learner["name"]})
                p = self.problem(self.engine, self._level(learner))
                result, mistake = yield from self.solve(self.engine, p)
                self.t.progress.record(learner, self.t.id, self.engine.id, p.level, result, mistake)
                if result == adaptive.RIGHT:
                    self.score[learner["name"]] += 2
                elif result == adaptive.RIGHT_WITH_HELP:
                    self.score[learner["name"]] += 1

    def _finish(self, stopped=False):
        if self.done:
            return
        self.done = True
        self.t.progress.save()
        for name, points in self.score.items():
            self.say("quiz_score", {"name": name, "points": points})
        best = max(self.score.values()) if self.score else 0
        winners = [n for n, s in self.score.items() if s == best]
        if len(winners) == 1 and best:
            self.say("quiz_winner", {"name": winners[0]})
        else:
            self.say("quiz_tie")
        self.say("bye", {})


class Demo(Session):
    """Every topic shown with one worked example – or one topic at every
    level, from the easiest to the hardest. Nobody is asked anything: it is
    for seeing that it all looks and sounds right, and for showing it off.

    Each example is its own turn, so the skill can pause between them, and
    "stop" ends it. Nothing is written to any learner's progress.
    """

    def __init__(self, teacher: Teacher, engine_ids: Optional[List[str]] = None, seed: Optional[int] = None):
        super().__init__(teacher, seed)
        self.engine_ids = list(engine_ids or teacher.engines)
        self.single = engine_ids is not None and len(self.engine_ids) == 1
        self.listening = False

    def _topic(self, eid):
        return self.r.line("topic_" + eid) if self.r.has("topic_" + eid) else eid

    def _example(self, engine: Engine, level: Level):
        p = self.problem(engine, level.id)
        self.say("q_" + p.question, p.data)
        self.steps(p)
        self.answer(p)

    def _grade(self, level: Level) -> str:
        key = "grade_" + level.grade
        return self.r.line(key) if self.r.has(key) else level.grade

    def _run(self):
        if self.single:
            engine = self.t.engines[self.engine_ids[0]]
            self.board.clear(self._topic(engine.id))
            self.say("demo_one_topic", {"topic": self._topic(engine.id), "count": len(engine.levels)})
            if self.r.has("intro_" + engine.id):
                self.say("intro_" + engine.id)
            for n, level in enumerate(engine.levels, 1):
                yield
                self.board.clear(self._topic(engine.id))
                self.say("demo_level", {"n": n, "total": len(engine.levels), "grade": self._grade(level)})
                self._example(engine, level)
        else:
            self.board.clear("Demo")
            self.say("demo_intro", {"count": len(self.engine_ids)})
            for n, eid in enumerate(self.engine_ids, 1):
                yield
                engine = self.t.engines[eid]
                level = engine.levels[len(engine.levels) // 2]     # one from the middle of the topic
                self.board.clear(self._topic(eid))
                self.say("demo_topic", {"n": n, "total": len(self.engine_ids), "topic": self._topic(eid),
                                        "grade": self._grade(level)})
                self._example(engine, level)
        yield
        self.board.clear("Demo")
        self.say("demo_done")


# ---- a talk: nobody is right or wrong ---------------------------------------
class TalkReader(AnswerReader):
    """Hears a choice in a talk. The child's own words come first – "nej" can
    be a choice ("no, it's nobody's fault"), not a no – and the longest phrase
    wins, so "ikke nogens skyld" is nobody's, not someone's. Only "stop" and
    "I need a break" come before the choices. A choice is heard by the
    teacher's ``opt_<choice>.voc`` (or the choice's own word), or as "the
    first one" / "the second one"."""

    def read(self, utterance: str, problem=None):
        choices = list(getattr(problem, "choices", None) or [])
        if problem is None or not choices:
            return super().read(utterance, problem)
        if self.command(utterance) == "stop":
            return "command", "stop"
        text = f" {_words(utterance)} "
        found = []
        for c in choices:
            n = self.said(utterance, f"opt_{c}")
            if not n and isinstance(c, str) and f" {_words(c)} " in text:
                n = len(_words(c))
            found.append((n, c))
        found.sort(key=lambda x: -x[0])
        pause = self.said(utterance, "pause", core=True)
        if pause and pause >= found[0][0]:
            return "command", "pause"       # "I need a break" – not "a little break where you move"
        if found[0][0] and (len(found) == 1 or found[0][0] != found[1][0]):
            return "answer", found[0][1]
        nth = [i for i, name in enumerate(("choice_first", "choice_second", "choice_third"))
               if self.said(utterance, name, core=True)]
        if len(nth) == 1 and nth[0] < len(choices):
            return "answer", choices[nth[0]]
        if self.parse_answer:
            value = self.parse_answer(utterance, problem, self.lang)
            if value in choices:
                return "answer", value
        kind, value = super().read(utterance, problem)
        if kind == "command" or (kind == "answer" and value in choices):
            return kind, value               # "nej" when "no" is a choice: the choice
        return "nothing", None


class Talk(Session):
    """A talk about a topic, where nobody is right or wrong – the rights
    teacher's "what would you do?", the brain teacher's "what do you think?".

    1. the topic's lines: ``talk_<topic>_1``, ``_2`` … (each may show its source)
    2. its questions in a shuffled order: the child chooses, the teacher says
       ``chose_right`` / ``chose_other`` / ``chose_unsure`` kindly, then the
       explanation (``step_<key>``)
    3. the closing lines: ``close_<topic>_1`` …, and the sources once

    Nothing the child says or chooses is kept, and there are no levels. When
    the talk went all the way through, ``covered(learner, topic)`` is called,
    and the teacher decides what – if anything – is kept. A talk stopped half
    way, paused, or ended by the safety layer is never counted. Calm mode, the
    plan and "how many are left" work as in a lesson.

    ``questions``: the problems to ask (default: every question of the topic,
    once each – see ``all_questions``). ``sources``: ``key -> [{"name", "title", "url", "checked"}]`` for
    lines that say where they come from."""

    def __init__(self, teacher: Teacher, learner: dict, engine_id: str,
                 covered: Optional[Callable[[dict, str], None]] = None,
                 questions: Optional[List[Problem]] = None,
                 sources: Optional[Callable[[str], Optional[List[dict]]]] = None,
                 seed: Optional[int] = None, fill: Optional[dict] = None):
        r = teacher.reader
        reader = TalkReader(r.lang, r.parse_answer, getattr(r, "locale_roots", []))
        super().__init__(replace(teacher, reader=reader), seed)
        self.learner = learner
        self.engine = teacher.engines[engine_id]
        self.covered = covered
        self.sources = sources
        self.used: List[dict] = []
        self.finished_talk = False
        self.fill = dict(fill or {})     # fields every text can use: {"emergency": Said.number("112")}
        if questions is None:
            questions = self.all_questions()
        self.questions = list(questions)
        self.rng.shuffle(self.questions)

    def all_questions(self) -> List[Problem]:
        """Every question of the topic, once each: when the engine has
        ``problem(item, rng)`` and its levels list the items (``questions``,
        ``situations`` – one list param), one problem per item; otherwise one
        problem from each level."""
        make_one = getattr(self.engine, "problem", None)
        out, seen = [], set()
        for lvl in self.engine.levels:
            lists = [v for v in (lvl.params or {}).values() if isinstance(v, (list, tuple))]
            if callable(make_one) and len(lists) == 1:
                for item in lists[0]:
                    if item not in seen:
                        seen.add(item)
                        out.append(make_one(item, self.rng))
            else:
                out.append(self.engine.generate(lvl.id, self.rng.randrange(2 ** 31)))
        return out

    def _topic(self):
        key = "topic_" + self.engine.id
        return self.r.line(key) if self.r.has(key) else self.engine.id

    def say_text(self, key: str, data=None):
        found = self.sources(key) if self.sources else None
        for x in found or []:
            if x not in self.used:
                self.used.append(x)
        self.say_sourced(key, {**self.fill, **(data or {})}, found)

    def question(self, p: Problem):
        return self.r.pair("q_" + p.question, {**self.fill, **(p.data or {})})

    def numbered(self, prefix: str):
        """``prefix_1``, ``prefix_2`` … as long as they exist."""
        n = 1
        while self.r.has(f"{prefix}_{n}"):
            self.say_text(f"{prefix}_{n}")
            n += 1

    def _run(self):
        eid, topic = self.engine.id, self._topic()
        self.set_calm(self.learner.get("calm"))
        self.board.clear(topic)
        self.say("talk_start", {"topic": topic, "name": self.learner.get("name", "")})
        if self.questions:
            self.plan([("talk", {"topic": topic}), ("questions", {"count": len(self.questions)})])
        else:
            self.plan([("talk", {"topic": topic})])
        self.numbered(f"talk_{eid}")
        self.plan_at(1)
        if self.questions:
            self.say("questions_intro", {"count": len(self.questions)})
        for n, p in enumerate(self.questions):
            left = len(self.questions) - n
            if n and self.calm:
                self.say("calm_last" if left == 1 else "calm_two_left" if left == 2 else "calm_left", {"left": left})
            elif n:
                self.say("next_question")
            yield from self.question_talk(p)
        self.numbered(f"close_{eid}")
        if self.used:
            names = []
            for x in self.used:
                if x.get("name") and x["name"] not in names:
                    names.append(x["name"])
            self.say("talk_sources", {"sources": self.r.join(names)})
        if self.board.plan:
            self.plan_at(len(self.board.plan["steps"]) - 1)
        self.finished_talk = True

    def question_talk(self, p: Problem):
        """One small question: the child chooses, the teacher explains – kindly, whatever was chosen."""
        self.last_problem, self.display = p, p.display
        self.board.clear(self.title(p) or self._topic(), p.drawing)
        line, hinted = self.question(p), False
        while True:
            kind, value = yield from self.ask(line, p)
            if kind == "command" and value == "hint" and p.hints and not hinted:
                self.say(p.hints[0].key, p.hints[0].data)
                self.moment("hint")
                line, hinted = self.r.pair("ask_again"), True
                continue
            break
        if kind == "answer" and value == p.answer:
            self.say("chose_right")
        elif kind == "answer" and value in (p.choices or []):
            self.say("chose_other")
        else:                                   # "I don't know", or not understood
            self.say("chose_unsure")
        for s in p.steps:
            self.say_text("step_" + s.key, s.data)

    def _finish(self, stopped=False):
        if self.done:
            return
        self.done = True
        if self.finished_talk and not stopped and self.covered:
            self.covered(self.learner, self.engine.id)
        self.say("talk_bye", {"name": self.learner.get("name", "")})
