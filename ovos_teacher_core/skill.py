"""TeacherSkill: the OpenVoiceOS skill every teacher is built on.

A teacher subclasses it and gives its engines, its curriculum folder and how
its values are said and its answers heard::

    class MathTeacherSkill(TeacherSkill):
        teacher_id = "math"

        def make_engines(self):
            return [AdditionFacts(), TimesTables()]

        def say_value(self, value, field, lang): ...       # 47 -> "syvogfyrre"
        def parse_answer(self, utterance, problem, lang): ...

The teacher's own ``locale/<lang>/`` holds its intents – ``lesson.intent``
(with an optional ``{topic}``), and if it likes ``quick.intent``,
``quiz.intent``, ``homework.intent`` and ``progress.intent`` – a
``topic_<engine>.voc`` and ``topic_<engine>.dialog`` per engine, and the
subject's dialogs. Switching learner ("it's Sofie's turn") and the shared
dialogs come from teacher-core's own ``locale/``.
"""
import re
from os.path import join
from typing import List, Optional

from ovos_number_parser import extract_number
import queue

from ovos_bus_client.message import Message

try:
    from ovos_workshop.skills.converse import ConversationalSkill
except ImportError:                                  # older ovos-workshop
    from ovos_workshop.skills.ovos import OVOSSkill as ConversationalSkill

from . import board as _board
from . import curriculum
from . import report
from .engine import Engine, NUMBER
from .grades import GRADE_IDS, grade_for_age, grade_from_school_year, in_band
from .lesson import Demo, Homework, Lesson, Quiz, Teacher
from .progress import Progress
from .speech import CORE_LOCALE, AnswerReader, Renderer, find_file, lang_dir

TEACHER_INTENTS = ("lesson", "explain", "quick", "quiz", "homework", "progress", "demo")
CORE_INTENTS = ("switch_learner",)


def default_parse(utterance: str, problem, lang: str):
    """Numbers for number problems (digits or words), the words otherwise."""
    if problem is None or problem.kind == NUMBER:
        text = (utterance or "").lower().replace("−", "-")
        m = re.search(r"-?\d+(?:[.,]\d+)?", text)
        if m:
            value = float(m.group().replace(",", "."))
            if value > 0 and re.search(r"\bminus\s*$", text[:m.start()]):
                value = -value
            return int(value) if value.is_integer() else value
        try:
            value = extract_number(text, lang=lang)
        except Exception:
            value = False
        if value is False or value is None:
            return None
        return int(value) if float(value).is_integer() else value
    return (utterance or "").strip() or None


class TeacherSkill(ConversationalSkill):
    """While a lesson runs, the teacher hears everything said (converse):
    an answer given late ("Hey Emkay – twelve"), early, or with the wake word
    goes to the lesson, not to another skill."""
    teacher_id: str = ""
    practice_count: int = 6
    answer_seconds: int = 60        # time to think before the question is asked again (three times, then a pause)
    listen_every: int = 6           # while waiting: active again this often (within hybrid's 10 s)
    demo_pause: float = 2.0         # seconds between the examples in a demo
    #: words that cover more than one engine, and the engines they cover:
    #: {"plus": ["addition_facts", "column_addition"]}. The words are in the
    #: teacher's group_<name>.voc; which_<name>.dialog asks which is meant.
    topic_groups: dict = {}

    # ---- what a teacher gives ----------------------------------------------
    def make_engines(self) -> List[Engine]:
        raise NotImplementedError

    @property
    def curriculum_dir(self) -> str:
        return join(self.root_dir, "curriculum")

    def say_value(self, value, field: str, lang: str) -> Optional[str]:
        """How a value is said. None: as it is written."""
        return None

    def parse_answer(self, utterance: str, problem, lang: str):
        return default_parse(utterance, problem, lang)

    def homework_problem(self, utterance: str):
        """(engine_id, Problem) for a problem the learner says, or None."""
        return None

    def write_value(self, value, field: str, lang: str) -> Optional[str]:
        """How a value is written on the board. None: as teacher-core writes it."""
        return None

    def draw_board(self, board: dict) -> str:
        """The board as an SVG picture. A teacher may draw it its own way –
        the maths teacher sets sums out in columns, as they are written."""
        return _board.svg(board)

    def show_board(self, board: Optional[dict]):
        """Show the board – the problem and the working – while a line is said."""
        if not board or self.gui is None or not self.settings.get("show_board", True):
            return
        import base64
        picture = "data:image/svg+xml;base64," + \
            base64.b64encode(self.draw_board(board).encode("utf-8")).decode("ascii")
        if not self._board_shown:
            # the page first, then the picture: a value set before the page
            # is shown can be lost, and the first line would go by blank
            self.gui["title"] = ""
            self.gui["caption"] = ""
            self.gui["fill"] = "PreserveAspectFit"
            self.gui["background_color"] = _board.BACKGROUND
            self.gui["image"] = picture
            self.gui.show_page("SYSTEM_ImageFrame", override_idle=True)
            self._board_shown = True
        self.gui["image"] = picture

    # ---- setup -------------------------------------------------------------
    def __init__(self, *args, **kwargs):
        # before OVOSSkill's own setup: OVOS may ask can_converse early
        self._session = None
        self._board_shown = False
        self._heard = queue.Queue()
        super().__init__(*args, **kwargs)

    def initialize(self):
        try:
            from importlib.metadata import version
            self.log.info(f"{self.skill_id}: ovos-teacher-core {version('ovos-teacher-core')}")
        except Exception:
            pass
        self.engines = {e.id: e for e in self.make_engines()}
        self.curriculum = curriculum.load(self.curriculum_dir, list(self.engines.values()))
        self.progress = Progress(self.settings.get("learners_file") or None)
        for name in TEACHER_INTENTS:
            handler = getattr(self, f"handle_{name}")
            if any(find_file(d, f"{name}.intent") for d in self._lang_dirs(join(self.res_dir, "locale"))):
                self.register_intent_file(f"{name}.intent", handler)
        for name in CORE_INTENTS:
            self._register_core_intent(name, getattr(self, f"handle_{name}"))
        bus = f"ovos.teacher.{self.teacher_id}."
        self.add_event(bus + "learners", self.handle_panel_learners)
        self.add_event(bus + "stop", lambda _: self.stop())
        self.add_event(bus + "demo", self.handle_demo)
        self.add_event(bus + "report", self.handle_panel_report)

    def _lang_dirs(self, root):
        return [d for d in (lang_dir(root, lang) for lang in self.native_langs) if d]

    def _register_core_intent(self, name, handler):
        """An intent from teacher-core's own locale, under this skill's name."""
        intent = f"{self.skill_id}:{name}.intent"
        for lang in self.native_langs:
            d = lang_dir(CORE_LOCALE, lang)
            path = find_file(d, f"{name}.intent") if d else None
            if path:
                self.intent_service.register_padatious_intent(intent, path, lang)
        self.add_event(intent, handler, is_intent=True)

    def _teacher(self, lang=None) -> Teacher:
        lang = lang or self.lang
        roots = [join(self.res_dir, "locale")]
        return Teacher(
            id=self.teacher_id, engines=self.engines,
            renderer=Renderer(lang, roots, self.say_value, write_value=self.write_value),
            reader=AnswerReader(lang, self.parse_answer, roots),
            progress=self.progress,
            practice_count=int(self.settings.get("practice_count", self.practice_count)),
            explain=self.settings.get("explain", "normal"))

    def _say(self, key, data=None):
        self.speak(self._teacher().renderer.line(key, data), wait=True)

    # ---- learners ------------------------------------------------------------
    def _learner(self, ask: bool = True) -> Optional[dict]:
        learner = self.progress.learner()
        if learner or not ask:
            return learner
        r = self._teacher().renderer
        name = self.get_response(r.line("ask_name"))
        if not name:
            return None
        name = self._name_in(name)
        learner = self.progress.switch(name)
        if learner:
            self._say("hello_again", {"name": learner["name"]})
            return learner
        grade = self._ask_grade(name)
        if not grade:
            return None
        learner = self.progress.add(name, grade)
        self.progress.save()
        self._say("welcome_learner", {"name": learner["name"]})
        return learner

    def _name_in(self, said: str) -> str:
        """"Jeg hedder Sofie" -> "Sofie": the last word, as names are said last."""
        words = re.findall(r"[^\W\d_]+", said)
        return words[-1] if words else said.strip()

    def _ask_grade(self, name) -> Optional[str]:
        r = self._teacher().renderer
        for _ in range(2):
            said = self.get_response(r.line("ask_grade", {"name": name}))
            grade = self.grade_in(said or "")
            if grade:
                return grade
        return None

    def grade_in(self, said: str) -> Optional[str]:
        """The grade in "3. klasse", "jeg er fem år", "børnehave"."""
        if not said:
            return None
        if self.voc_match_core(said, "grade_preschool"):
            return "p4"
        if self.voc_match_core(said, "grade_k"):
            return "k"
        n = default_parse(said, None, self.lang)
        if n is None:
            return None
        n = int(n)
        if self.voc_match_core(said, "age"):
            return grade_for_age(n)
        return grade_from_school_year(n)

    def voc_match_core(self, utterance: str, name: str) -> bool:
        d = lang_dir(CORE_LOCALE, self.lang)
        path = find_file(d, f"{name}.voc") if d else None
        if not path:
            return False
        with open(path, encoding="utf-8") as f:
            phrases = [ln.strip().lower() for ln in f if ln.strip() and not ln.startswith("#")]
        text = f" {utterance.lower()} "
        return any(f" {p} " in text or (p.endswith(".") and p in text) for p in phrases)

    # ---- choosing what to teach ----------------------------------------------
    def topic_in(self, utterance: str) -> Optional[str]:
        """The engine a learner asks for, from the teacher's topic_<id>.voc.
        The longest matching phrase wins ("column addition" over "addition")."""
        best, best_len = None, 0
        for eid in self.engines:
            for phrase in self.voc_list(f"topic_{eid}") or []:
                if re.search(rf"\b{re.escape(phrase.lower())}\b", utterance.lower()) and len(phrase) > best_len:
                    best, best_len = eid, len(phrase)
        return best

    def group_in(self, utterance: str) -> Optional[str]:
        """A topic group named in the utterance ("plus" covers adding in your
        head and in columns)."""
        for group in self.topic_groups:
            for phrase in self.voc_list(f"group_{group}") or []:
                if re.search(rf"\b{re.escape(phrase.lower())}\b", utterance.lower()):
                    return group
        return None

    def engine_for(self, utterance: str, learner: dict) -> Optional[str]:
        """The engine meant: named outright, or picked from a group – by the
        learner's grade when only one fits, else by asking which."""
        eid = self.topic_in(utterance)
        if eid:
            return eid
        group = self.group_in(utterance)
        if not group:
            return None
        members = [e for e in self.topic_groups[group] if e in self.engines]
        fits = [e for e in members if in_band(learner["grade"], self.engines[e].grade_from,
                                              self.engines[e].grade_to)] or members[:1]
        if len(fits) == 1:
            return fits[0]
        said = self.get_response(self._teacher().renderer.line(f"which_{group}"))
        picked = self.topic_in(said or "")
        return picked if picked in fits else fits[0]

    def choose(self, learner: dict):
        """(engine_id, level, mode) when the learner asks for no topic:
        a review that is due first, else the topic in their grade they have
        practised least."""
        due = [d for d in self.progress.due(learner, self.teacher_id) if d[0] in self.engines]
        if due:
            return due[0][0], due[0][1], "review"
        grade = learner["grade"]
        mapped = [ref.split("/")[0] for ref in self.curriculum.levels_for(grade)]
        candidates = [e for e in mapped if e in self.engines] or \
            [e.id for e in self.engines.values() if in_band(grade, e.grade_from, e.grade_to)] or \
            sorted(self.engines, key=lambda eid: abs(GRADE_IDS.index(self.engines[eid].grade_from)
                                                     - GRADE_IDS.index(grade)))[:1]
        eid = min(candidates, key=lambda e: self.progress.tried(learner, self.teacher_id, e))
        return eid, None, "lesson"

    # ---- running a lesson ------------------------------------------------------
    def run(self, session):
        """Speak a session's turns and listen, until it is done. While each
        line is said, the board shows it written. Answers come through
        converse, so whatever is said during the lesson reaches it."""
        self._session = session
        self._board_shown = False
        self._drain()
        self._listens_on = self._listen_on()
        try:
            turn = session.start()
            while True:
                lines = turn.lines
                boards = turn.boards or [None] * len(lines)
                asking = turn.expect and not turn.done
                for k, (line, board) in enumerate(zip(lines, boards)):
                    if self._session is not session:  # stopped while talking
                        return
                    self.show_board(board)
                    last = k == len(lines) - 1
                    self.speak(line, expect_response=asking and last, wait=True)
                if not asking and not turn.done and self._session is session:
                    # a pause with nobody asked (a demo between examples): wait a
                    # little, unless "stop" comes, then go on
                    self._keep_active()
                    try:
                        heard = self._heard.get(timeout=float(self.settings.get("demo_pause", self.demo_pause)))
                        if heard is None or self.voc_match_core(heard, "stop"):
                            session.stop()
                            break
                    except queue.Empty:
                        pass                        # anything else said just skips the pause
                    if self._session is not session:
                        break
                    turn = session.respond(None)
                    continue
                if not asking:
                    break
                self._keep_active()
                heard = self.wait_for_answer()
                if self._session is not session:      # stopped while listening
                    break
                turn = session.respond(heard)
        finally:
            if self._session is session:
                self._session = None
            self._listen_as_before()
            if self.gui is not None and self._board_shown:
                self.gui.release()
            self._board_shown = False

    # ---- listening during a lesson -------------------------------------
    #
    # Children think at their own pace, and after a question the listener
    # only listens for a few seconds. OVOS' own answer is the listener's
    # hybrid mode (ovos-dinkum-listener, and Emkay's listener the same): after
    # a question it listens on without the wake word for 10 s, and a skill
    # becoming active (activate(): a skill in a conversation) starts the 10 s
    # again. So for the lesson the teacher asks for hybrid listening
    # (recognizer_loop:state.set), stays active while it waits, and puts the
    # mode back afterwards. A listener without the modes (no answer to
    # recognizer_loop:state.get) gets mycroft.mic.listen now and then instead.

    def _listen_on(self) -> bool:
        """Hybrid listening for the lesson, if the listener has it. True when
        it listens on without the wake word."""
        self._mode_before = None
        try:
            reply = self.bus.wait_for_response(Message("recognizer_loop:state.get"),
                                               "recognizer_loop:state", timeout=1)
        except Exception:
            reply = None
        mode = (reply.data or {}).get("mode") if reply is not None else None
        if mode is None:
            return False
        if mode in ("hybrid", "continuous"):
            return True                       # it already listens on
        if mode == "sleeping":
            return False
        self.bus.emit(Message("recognizer_loop:state.set", {"mode": "hybrid"}))
        self._mode_before = mode
        return True

    def _listen_as_before(self):
        """Put the listening mode back as it was before the lesson."""
        before, self._mode_before = getattr(self, "_mode_before", None), None
        if before:
            try:
                self.bus.emit(Message("recognizer_loop:state.set", {"mode": before}))
            except Exception:
                pass

    def wait_for_answer(self) -> Optional[str]:
        """The next thing said in the lesson, or None after a long silence.

        Children think at their own pace: the teacher waits ``answer_seconds``.
        Every ``listen_every`` seconds (within the hybrid mode's 10) it makes
        itself active again, which keeps the listener listening without the
        wake word – or, where the listener has no hybrid mode, opens the
        microphone again."""
        total = float(self.settings.get("answer_seconds", self.answer_seconds))
        every = max(3.0, float(self.settings.get("listen_every", self.listen_every)))
        waited = 0.0
        while waited < total:
            chunk = min(every, total - waited)
            try:
                return self._heard.get(timeout=chunk)
            except queue.Empty:
                waited += chunk
            if waited < total and self._session is not None:
                if getattr(self, "_listens_on", False):
                    self._keep_active()           # hybrid: the 10 s start again
                else:
                    self._listen_again()
        return None

    def _listen_again(self):
        """Open the microphone again, without a word, so a late answer is heard
        (for a listener without the hybrid mode)."""
        try:
            self._keep_active()
            self.bus.emit(Message("mycroft.mic.listen"))
        except Exception:
            pass

    def _drain(self):
        while not self._heard.empty():
            self._heard.get_nowait()

    def _keep_active(self):
        """Everything said goes to the teacher first while a lesson runs."""
        try:
            self.activate()
        except Exception:
            pass

    def can_converse(self, message=None) -> bool:
        return self._session is not None and bool((message.data.get("utterances") or [""])[0]
                                                  if message is not None else False)

    def converse(self, message=None) -> bool:
        if self._session is None or message is None:
            return False
        utterances = message.data.get("utterances") or []
        if not utterances:
            return False
        self._heard.put(utterances[0])
        return True

    def handle_lesson(self, message):
        self._lesson(message, "lesson")

    def handle_explain(self, message):
        """ "Explain column addition to me again": shown and done together,
        whatever the learner's level; "from the start" begins at the first level."""
        self._lesson(message, "explain")

    def _lesson(self, message, mode):
        learner = self._learner()
        if not learner:
            return
        topic = message.data.get("topic") or ""
        utterance = message.data.get("utterance", "")
        eid = self.engine_for(topic, learner) if topic else None
        eid = eid or self.engine_for(utterance, learner)
        if topic and not eid:
            self._say("topic_unknown", {"topics": self._topics()})
            return
        level = None
        if not eid:
            eid, level, chosen = self.choose(learner)
            mode = chosen if mode == "lesson" else mode
        if mode == "explain" and self.voc_match_core(utterance, "from_start"):
            level = self.engines[eid].levels[0].id
        self.run(Lesson(self._teacher(), learner, eid, level=level, mode=mode))

    def handle_demo(self, message):
        """ "Show me all the maths examples": every topic with one worked example.
        "Show me examples of percentages": that topic at every level. Nobody
        is asked anything and no progress is saved – for testing, and for
        showing the teacher off."""
        utterance = message.data.get("utterance", "")
        topic = message.data.get("topic") or ""
        learner = self._learner(ask=False) or {"name": "", "grade": "g3"}
        eid = (self.engine_for(topic, learner) if topic else None) or self.engine_for(utterance, learner)
        if topic and not eid:
            self._say("topic_unknown", {"topics": self._topics()})
            return
        self.run(Demo(self._teacher(), [eid] if eid else None))

    def handle_quick(self, message):
        learner = self._learner()
        if not learner:
            return
        utt = message.data.get("utterance", "")
        eid = self.engine_for(message.data.get("topic") or utt, learner) or self.choose(learner)[0]
        count = default_parse(message.data.get("count") or "", None, self.lang) or self.practice_count
        self.run(Lesson(self._teacher(), learner, eid, mode="quick", count=max(1, min(int(count), 30))))

    def handle_quiz(self, message):
        learners = [self.progress.learner(n) for n in self.progress.names()]
        if len(learners) < 2:
            self._say("quiz_needs_two")
            return
        utt = message.data.get("utterance", "")
        eid = self.topic_in(message.data.get("topic") or utt) or self.choose(learners[0])[0]
        self.run(Quiz(self._teacher(), learners, eid))

    def handle_homework(self, message):
        found = self.homework_problem(message.data.get("problem") or message.data.get("utterance", ""))
        if not found:
            self._say("homework_unknown")
            return
        eid, problem = found
        self.run(Homework(self._teacher(), eid, problem))

    def _summary(self, learner) -> dict:
        return report.summary(learner, self.teacher_id, self.engines, self.curriculum)

    def handle_progress(self, message):
        # "hvordan går det med min matematik": a few sentences, and the
        # overview on the screen – every topic with its steps and share right
        learner = self._learner(ask=False)
        if not learner:
            self._say("progress_nobody")
            return
        r = self._teacher().renderer
        s = self._summary(learner)
        if not s["topics"]:
            self._say("progress_none", {"name": learner["name"]})
            return
        self._show_svg(report.svg(s, r))
        for line in report.spoken(s, r):
            self.speak(line, wait=True)

    def _show_svg(self, svg: str):
        if self.gui is None or not self.settings.get("show_board", True):
            return
        import base64
        self.gui["title"] = ""
        self.gui["caption"] = ""
        self.gui["fill"] = "PreserveAspectFit"
        self.gui["background_color"] = _board.BACKGROUND
        self.gui["image"] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
        self.gui.show_page("SYSTEM_ImageFrame", override_idle=True)

    def handle_panel_report(self, message):
        # the control panel's download: one learner (the row's name), or all
        import base64
        r = self._teacher().renderer
        name = (message.data or {}).get("name")
        names = [name] if name else self.progress.names()
        learners = [ln for ln in (self.progress.learner(n) for n in names) if ln]
        subject = r.line("subject") if r.has("subject") else ""
        data = report.pdf([self._summary(ln) for ln in learners], r, subject)
        file = "-".join(x for x in (subject, learners[0]["name"] if name and learners else "") if x) or "report"
        self.bus.emit(message.response({"pdf": base64.b64encode(data).decode("ascii"), "file": file}))

    def handle_switch_learner(self, message):
        name = self._name_in(message.data.get("name") or "")
        if not name:
            return
        learner = self.progress.switch(name)
        if learner:
            self.progress.save()
            self._say("hello_again", {"name": learner["name"]})
            return
        grade = self._ask_grade(name)
        if grade:
            learner = self.progress.add(name, grade)
            self.progress.save()
            self._say("welcome_learner", {"name": learner["name"]})

    def _topics(self) -> str:
        r = self._teacher().renderer
        return r.join([r.line(f"topic_{eid}") for eid in self.engines])

    # ---- the control panel -------------------------------------------------------
    def handle_panel_learners(self, message):
        r = self._teacher().renderer
        rows = []
        for name in self.progress.names():
            ln = self.progress.learner(name)
            topics = []
            for eid, st in ln.get("teachers", {}).get(self.teacher_id, {}).items():
                if eid in self.engines and st.get("level"):
                    e = self.engines[eid]
                    topics.append(f'{r.line(f"topic_{eid}")} {e.level_index(st["level"]) + 1}/{len(e.levels)}')
            s = self._summary(ln)
            rows.append({"name": ln["name"], "grade": r.line(f'grade_{ln["grade"]}'),
                         "topics": ", ".join(topics),
                         "totals": r.pair("report_board_totals", {"mastered": s["mastered"],
                                                                   "pct": s["pct"] or 0})[1]})
        self.bus.emit(message.response({"items": rows}))

    def stop(self):
        session, self._session = self._session, None
        if session is not None:
            session.stop()
            self._heard.put(None)          # wake the lesson that waits for an answer
            return True
        return False
