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
import json
import os
import re
from os.path import join
from typing import List, Optional

from ovos_number_parser import extract_number
import queue

from ovos_patient_listening import NOTHING, PatientListening

from ovos_bus_client.message import Message, dig_for_message
from ovos_bus_client.session import SessionManager

try:
    from ovos_workshop.skills.converse import ConversationalSkill
except ImportError:                                  # older ovos-workshop
    from ovos_workshop.skills.ovos import OVOSSkill as ConversationalSkill

from . import board as _board
from . import curriculum
from . import report
from .engine import Engine, NUMBER, Topic
from .grades import GRADE_IDS, grade_for_age, grade_from_school_year, in_band, school_year_in
from .answer import Answer
from .lesson import Concept, Demo, Homework, Lesson, Quiz, Teacher
from .places import SURE, Places, key_of, kept_here, names_a_place, vouched
from .progress import Progress
from .safety import Safety, country_of
from .speech import CORE_LOCALE, AnswerReader, Renderer, find_file, lang_dir, parts
from .pipeline import normalize as normalize_words

TEACHER_INTENTS = ("lesson", "explain", "quick", "quiz", "homework", "homework_help", "concept", "progress", "demo")
CORE_INTENTS = ("switch_learner", "safety_help")
# the intents the teacher pipeline takes over when it is in intents.pipeline
PIPELINE_INTENTS = ("lesson", "explain", "quick", "quiz")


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


class TeacherSkill(PatientListening, ConversationalSkill):
    """While a lesson runs, the teacher hears everything said (converse):
    an answer given late ("Hey Emkay – twelve"), early, or with the wake word
    goes to the lesson, not to another skill."""
    teacher_id: str = ""
    practice_count: int = 6
    answer_seconds: int = 60        # time to think before the question is asked again (three times, then a pause)
    demo_pause: float = 2.0         # seconds between the examples in a demo
    #: words that cover more than one engine, and the engines they cover:
    #: {"plus": ["addition_facts", "column_addition"]}. The words are in the
    #: teacher's group_<name>.voc; which_<name>.dialog asks which is meant.
    topic_groups: dict = {}
    #: the teacher's own expressions at a lesson's moments, over teacher-core's
    #: (faces.MOMENTS): {"right": ("loving", 3)}; None turns a moment's face off
    FACES: dict = {}

    # ---- one lesson at each Emkay (places.py) ----------------------------------
    #
    # In a house one teacher serves every device. These are the place's, not the
    # skill's: the place of the message being handled.
    _session = kept_here("session")            # the lesson running here
    _last_session = kept_here("last_session")  # the last one run (school time asks if it was stopped)
    _asking = kept_here("asking")              # (line, board, answer_lang, answer_mode) – the question now asked
    _explained = kept_here("explained")        # (concept, level) – what "explain it simpler" is about
    _level_pref = kept_here("level_pref")      # the explanation level asked for last, for this conversation
    _board_shown = kept_here("board_shown")
    _heard = kept_here("heard")
    _passing = kept_here("passing")            # a list while a live step lets sentences through

    def _pl(self) -> dict:
        """ovos-patient-listening's state, the place's own: two children think at the same time."""
        here = self._places.here
        if here.patience is None:
            with self._places._lock:
                if here.patience is None:
                    self.__dict__.pop("_patient_listening", None)
                    here.patience = super()._pl()
                    self.__dict__.pop("_patient_listening", None)
        return here.patience

    def calm_now(self) -> bool:
        """Calm mode while waiting for an answer: the skill's own setting, else the learner's who is here."""
        settings = getattr(self, "settings", None) or {}
        return bool(settings.get("calm")) if "calm" in settings else self._calm_now()

    # ---- the face ------------------------------------------------------------
    def face(self, name: str, seconds: Optional[float] = 3):
        """Show an expression on the face for a moment – ``self.face("proud", 3)``.
        Short, and only at a moment it fits: never for the whole lesson.
        Nothing for a learner who has them off, and in calm mode only "happy"."""
        from . import faces
        try:
            learner = self.progress.learner() if getattr(self, "progress", None) is not None else None
        except Exception:  # noqa: BLE001 – no learners file yet
            learner = None
        if faces.off_for(learner):
            return
        self._send_face(faces.calm(faces.data(name, seconds)) if learner and learner.get("calm")
                        else faces.data(name, seconds))

    def _send_face(self, expr: Optional[dict]):
        if expr:
            from . import faces
            self._answer(faces.MESSAGE, dict(expr))

    def _answer(self, msg_type: str, data: dict):
        """Send a message for the screen of the device that asked: an answer to
        the message being handled, as ``say`` sends speech and ovos-bus-client's
        GUIInterface sends GUI messages (2.11.30a1). On a HiveMind satellite the
        house delivers only what names the device in ``destination`` (#81)."""
        message = dig_for_message()
        m = message.forward(msg_type, data) if message else Message(msg_type, data)
        m.context["skill_id"] = self.skill_id
        self.bus.emit(m)

    # ---- what a teacher gives ----------------------------------------------
    def make_topics(self) -> List[Topic]:
        """Hook: topics the teacher has no engine for – it teaches them its
        own way (``engine.Topic(id, grade_from, grade_to)``). They are
        announced, in the catalogue and in school time like an engine's;
        ``handle_lesson`` is the teacher's own for them."""
        return []

    def topic_ids(self) -> List[str]:
        """Every topic the teacher has: its engines' and its other topics."""
        return list(self.engines) + [t for t in getattr(self, "topics", {}) if t not in self.engines]

    def topic_of(self, tid: str):
        """The engine or Topic of ``tid`` – both have ``grade_from`` and ``grade_to``."""
        return self.engines.get(tid) or getattr(self, "topics", {}).get(tid)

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

    def concept(self, utterance: str):
        """(concept, engine_id or None) for a word the learner asks about –
        "what is a denominator" – or None. The teacher has ``concept_<name>``
        dialogs that explain it."""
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
        if not board or self.gui is None:
            return
        safety = bool(board.get("safety"))      # the helpline is shown on any screen
        if not safety and not self.settings.get("show_board", True):
            return
        import base64
        drawn = _board.svg(board) if safety else self.draw_board(board)
        picture = "data:image/svg+xml;base64," + base64.b64encode(drawn.encode("utf-8")).decode("ascii")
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
        self._places = Places()
        self._told = {}                     # said once while the skill runs ("some of this needs a screen")
        super().__init__(*args, **kwargs)

    def initialize(self):
        try:
            from importlib.metadata import version
            self.log.info(f"{self.skill_id}: ovos-teacher-core {version('ovos-teacher-core')}")
        except Exception:
            pass
        self.engines = {e.id: e for e in (self.make_engines() or [])}
        self.topics = {t.id: t for t in (self.make_topics() or [])}
        self.curriculum = curriculum.load(self.curriculum_dir, list(self.engines.values()))
        self.progress = self.make_progress(self.settings.get("learners_file") or None, self.teacher_id)
        self.progress.here = self._places.name     # who is learning belongs to the Emkay (#79)
        piped = self.pipeline_on()
        for name in TEACHER_INTENTS:
            if piped and name in PIPELINE_INTENTS:
                continue                    # the teacher pipeline decides who gets "teach me …"
            handler = getattr(self, f"handle_{name}")
            if any(find_file(d, f"{name}.intent") for d in self._lang_dirs(join(self.res_dir, "locale"))):
                self.register_intent_file(f"{name}.intent", handler)
        for name in CORE_INTENTS:
            self._register_core_intent(name, getattr(self, f"handle_{name}"))
        if self.explain_levels:                 # "explain it simpler" / "more technical"
            for name in ("explain_simpler", "explain_technical"):
                self._register_core_intent(name, getattr(self, f"handle_{name}"))
        # the shared blocks of the control panel page (controlpanel.shared.json)
        # send under the page's own "bus": ovos.teacher.<id>. – or an older
        # teacher's own prefix (ovos.dance_teacher.), heard here too (#72)
        for bus in self._panel_prefixes():
            self.add_event(bus + "learners", self.handle_panel_learners)
            self.add_event(bus + "stop", lambda _: self.stop_everywhere())
            self.add_event(bus + "demo", self.handle_demo)
            self.add_event(bus + "report", self.handle_panel_report)
            self.add_event(bus + "staffroom", self.handle_panel_staffroom)
            self.add_event(bus + "calm", self.handle_panel_calm)
            self.add_event(bus + "faces", self.handle_panel_faces)
            self.add_event(bus + "aside.list", self.handle_asides)
            self.add_event(bus + "aside.settle", self.handle_aside_settle)
            self.add_event(bus + "undo", self.handle_undo)
        # the teacher pipeline (pipeline.py): what this teacher teaches, and its requests
        self.add_event(f"ovos.teacher.{self.teacher_id}.request", self.handle_teacher_request)
        self.add_event("ovos.teacher.pipeline.ping", self.announce)
        # the pipeline asks whether a teacher in the catalogue is here (docs/catalog.md)
        self.add_event("ovos.teacher.load", self.handle_teacher_load)
        self.announce()
        # the staff room: every teacher's section of a learner, and teachers that
        # are no skill (Code Teacher in Emkay Blocks) hand theirs over here
        self.add_event("ovos.teacher.progress", self.handle_progress_handed)
        # somebody is taken off the house's list, with what the teachers keep about them (docs/who.md)
        self.add_event("ovos.teacher.learner.forget", self.handle_forget)
        # questions asked of the whole assistant – "what is a denominator?",
        # "what is 47 times 23?": the teacher answers in OVOS' common query,
        # beside Wikipedia and the calculator, and wins on its own topics
        self.add_event("question:query", self.handle_question_query)
        self.add_event("question:action", self.handle_question_action)
        self.add_event("ovos.common_query.ping", self.handle_common_query_ping)
        self.handle_common_query_ping(Message("ovos.common_query.ping"))
        # skills the teacher does the job of (the calculator): switched off while
        # it runs, back on when "Take over from …" is turned off or it goes
        self.add_event("mycroft.ready", lambda _: self.replace_skills())
        self.publish_sections()       # the staff room has this teacher's part from the start
        self.settings_change_callback = self.replace_skills
        self.replace_skills()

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
        renderer = Renderer(lang, roots, self.say_value, write_value=self.write_value)
        # calm mode outside a session too – an answer is built for whoever is
        # learning here now (a session sets it from its own learner)
        renderer.calm = self._calm_now()
        return Teacher(
            id=self.teacher_id, engines=self.engines,
            renderer=renderer,
            reader=AnswerReader(lang, self.parse_answer, roots),
            progress=self.progress,
            practice_count=int(self.settings.get("practice_count", self.practice_count)),
            explain=self.settings.get("explain", "normal"),
            screen=self.has_screen(), told=self._told, safety=self.safety(lang),
            faces=dict(self.FACES or {}))

    def _calm_now(self) -> bool:
        """Whether the learner who is here has calm mode – nobody is asked."""
        try:
            learner = self.progress.learner() if getattr(self, "progress", None) is not None else None
        except Exception:  # noqa: BLE001 – no learners file yet
            learner = None
        return bool(learner and learner.get("calm"))

    # ---- keeping children safe (safety.py) --------------------------------------
    def safety(self, lang=None) -> Safety:
        """The safety layer, with the helpline of the device's country. Every
        teacher has it, and it can't be turned off."""
        country, region = self.where()
        return Safety(lang or self.lang, country, region)

    def where(self):
        """(country, region) of the device from mycroft.conf's location – (None,
        None) when there is none, or OpenVoiceOS' default nobody chose."""
        from .care import where
        try:
            return where(self.location)
        except Exception:  # noqa: BLE001 – no location: the default emergency number
            return None, None

    def place(self, need_coordinates: bool = False):
        """The device's place (place.py) – None when nobody chose one."""
        from .place import place_of
        try:
            return place_of(self.location, need_coordinates)
        except Exception:  # noqa: BLE001
            return None

    def care_lines(self) -> dict:
        """Where to call about health here: the emergency number for illness,
        the out-of-hours line, the poison line (care.py)."""
        from .care import lines
        return lines(*self.where())

    def say_safety(self, kind: str, danger: bool = False):
        """Calm and kind, a grown-up to tell, the helpline said and shown, and
        the emergency number. Nothing about it is kept or logged."""
        r = self._teacher().renderer
        self._board_shown = False
        learner = self.progress.learner() if getattr(self, "progress", None) else None
        grownup = bool(learner) and learner.get("grade") == "a"
        for said, board in self.safety().response(kind, r, danger, grownup):
            self.show_board(board)
            self.say(said)

    def handle_safety_help(self, message):
        # "I need help", "someone hurts me" – outside a lesson
        utterance = (message.data or {}).get("utterance", "")
        s = self.safety()
        self.say_safety(s.heard(utterance) or "help", s.danger(utterance))

    # ---- skills the teacher takes over ---------------------------------------
    REPLACES: tuple = ()        # skill ids the teacher does the job of, e.g. a calculator

    def replace_skills(self, *_):
        """Switch off the skills in ``REPLACES`` (OVOS' skillmanager.deactivate),
        so "what is 47 times 23?" reaches the teacher, which answers and offers
        to show how. With "replace_skills" off in the control panel they are
        switched on again. A skill that isn't installed is not affected."""
        on = bool(self.settings.get("replace_skills", True))
        for skill_id in self.REPLACES:
            self.bus.emit(Message("skillmanager.deactivate" if on else "skillmanager.activate",
                                  {"skill": skill_id}, {"skill_id": self.skill_id}))

    def shutdown(self):
        # the teacher goes (uninstalled, reloaded): give back what it took over
        self.bus.emit(Message("ovos.teacher.gone", {"teacher_id": self.teacher_id}))
        for skill_id in self.REPLACES:
            self.bus.emit(Message("skillmanager.activate", {"skill": skill_id}, {"skill_id": self.skill_id}))
        super().shutdown()

    def has_screen(self) -> bool:
        """Is there a screen to draw on? "Write on the screen" in the control
        panel: off on a device without one, and then the levels that need a
        picture are left out (said once)."""
        return bool(self.settings.get("show_board", True))

    def can_teach(self, eid: str) -> bool:
        """Has the topic anything that can be done here – with or without a screen?"""
        if eid not in self.engines:
            return eid in self.topics          # a topic of the teacher's own: it knows
        return bool(self.engines[eid].usable_levels(self.has_screen()))

    def _screen_only(self, eid: str) -> bool:
        """Say so, if the topic needs a screen this device doesn't have."""
        if eid and eid in self.engines and not self.can_teach(eid):
            self._say("needs_screen", {"topic": self._teacher().renderer.line("topic_" + eid)})
            return True
        return False

    # ---- speaking in more than one language ------------------------------------
    ANSWER_MODES = ("speech", "text", "either")

    def say(self, text, lang: Optional[str] = None, expect_response: bool = False, wait=True,
            answer_lang: Optional[str] = None, answer_mode: Optional[str] = None, meta: Optional[dict] = None):
        """Say ``text``, which may mix languages: a line with
        ``<lang=en-US>dog</lang>`` marks (speech.in_lang), or a list of strings
        and (text, lang) pairs. Each part is its own speak message with
        ``data.lang`` – the teacher's own language unless ``lang`` or the part
        says otherwise – so the TTS picks a voice for it.

        With ``expect_response``, ``answer_lang`` and ``answer_mode`` go with the
        last part: see :meth:`ask`."""
        said = parts(text, lang)
        if not said:
            return
        message = dig_for_message()
        for k, (t, part_lang) in enumerate(said):
            last = k == len(said) - 1
            data = {"utterance": t, "expect_response": bool(expect_response and last),
                    "meta": {**(meta or {}), "skill": self.skill_id}, "lang": part_lang or self.lang}
            if last and expect_response:
                data.update(self._answer_hint(answer_lang, answer_mode))
            m = message.forward("speak", data) if message else Message("speak", data)
            m.context["skill_id"] = self.skill_id
            self.bus.emit(m)
        if wait:
            sess = SessionManager.get(m)
            sess.is_speaking = True
            SessionManager.wait_while_speaking(15 if wait is True else wait, sess)

    def _answer_hint(self, answer_lang, answer_mode) -> dict:
        """What the next answer is expected as: in data of the speak and listen
        messages, in the message context (so the listener's mycroft.mic.listen
        carries it), and as ``ovos.teacher.expect_answer`` for a screen that
        wants to open its keyboard. Devices that don't know them ignore them."""
        hint = {}
        if answer_lang and answer_lang != self.lang:
            hint["request_lang"] = answer_lang
        if answer_mode in self.ANSWER_MODES and answer_mode != "speech":
            hint["answer_mode"] = answer_mode
        message = dig_for_message()
        if message is not None:
            for key in ("request_lang", "answer_mode"):
                message.context.pop(key, None)
            message.context.update(hint)
        if hint:
            self._answer("ovos.teacher.expect_answer", {"skill_id": self.skill_id, **hint})
        return hint

    def ask(self, prompt, answer_lang: Optional[str] = None, answer_mode: str = "speech",
            lang: Optional[str] = None, num_retries: int = -1) -> Optional[str]:
        """Ask outside a lesson and return what is answered (or None) – like
        get_response, with a prompt that may mix languages (:meth:`say`).

        ``answer_lang``: the answer is expected in this language, sent as
        ``request_lang`` for the next answer (OVOS-SESSION-1) – the listener
        hears it in that language if it can. ``answer_mode``: "speech",
        "text" (written – a device with a keyboard opens its text field) or
        "either". In a lesson, Session.ask takes the same two."""
        self.say(prompt, lang=lang, wait=True)
        self._answer_hint(answer_lang, answer_mode)
        return self.get_response(num_retries=num_retries)

    def _say(self, key, data=None):
        self.say(self._teacher().renderer.line(key, data))

    # ---- learners ------------------------------------------------------------
    def _learner(self, ask: bool = True) -> Optional[dict]:
        self.progress.reload()                 # "it's Emma now" may have been said to another teacher
        name = self._who_the_house_says()
        learner = self.progress.switch(name) if name else self.progress.learner()
        if learner or not ask:
            if ask and learner:
                self._ask_about_asides(learner)
            return self._as_sure_as_we_are(learner)
        if not name:                           # known in the house, new to the teachers: only the grade is missing
            name = self.get_response(self._teacher().renderer.line("ask_name"))
            if not name:
                return None
            name = self._name_in(name)
        learner = self.progress.switch(name)
        if learner:
            self._say("hello_again", {"name": learner["name"]})
            return self._as_sure_as_we_are(learner)
        grade = self._ask_grade(name)
        if not grade:
            return None
        learner = self.progress.add(name, grade)
        self.progress.save()
        self._say("welcome_learner", {"name": learner["name"]})
        return self._as_sure_as_we_are(learner)

    # ---- is it really Emma? (aside.py) -----------------------------------------
    def sure_who(self) -> bool:
        """Do we know who is here? Yes, unless the house says that it doesn't."""
        who = vouched(self._places.message())
        return who is None or who["level"] >= SURE

    def _who_the_house_says(self) -> Optional[str]:
        """The name of whoever the house says is here, however sure it is."""
        who = vouched(self._places.message())
        return who["name"] if who and who["level"] else None

    def _as_sure_as_we_are(self, learner: Optional[dict]) -> Optional[dict]:
        """The learner – or, when it is only what somebody said, a copy of her:
        the lesson is at her level, and is kept aside instead of written."""
        if learner is None or self.sure_who():
            return learner
        return self.progress.set_aside(learner, self.teacher_id)

    def _ask_about_asides(self, learner: dict):
        """We know it is Emma: was the lesson in the kitchen yesterday hers?
        The newest one, and only once in a conversation."""
        who = vouched(self._places.message())
        if who is None or who["level"] < SURE:
            return
        asked = self._places.here.asked
        waiting = [a for a in self.progress.asides(learner, self.teacher_id) if a["id"] not in asked]
        if not waiting:
            return
        lesson = waiting[0]
        asked.update(a["id"] for a in waiting)
        key = ("aside_was_it_you" if lesson["total"] else "aside_was_it_you_topic") + ("" if lesson["where"] else "_somewhere")
        said = self.ask_yesno(self._teacher().renderer.line(key, lesson))
        if said == "yes":
            self.settle_aside(lesson["id"], True)
            self._say("aside_yes")
        elif said == "no":
            self.settle_aside(lesson["id"], False)
            self._say("aside_no")

    def settle_aside(self, lesson_id: str, hers: bool) -> bool:
        """A lesson kept aside: it was hers, and counts – or it wasn't, and is gone."""
        if lesson_id not in [a["id"] for a in self.progress.asides(teacher=self.teacher_id)]:
            return False
        if hers:
            learner = self.progress.accept(lesson_id)
            if learner is not None:
                self.publish_sections([learner])
        else:
            self.progress.drop(lesson_id)
        self.progress.save()
        return True

    def handle_asides(self, message):
        """``…aside.list``: this teacher's lessons kept aside, for the house's page."""
        self.progress.reload()
        self.bus.emit(message.response({"items": self.progress.asides(teacher=self.teacher_id)}))

    def handle_aside_settle(self, message):
        """``…aside.settle`` {"id", "counts"}: a parent or teacher says whose it was."""
        self.progress.reload()
        data = message.data or {}
        self.bus.emit(message.response({"done": self.settle_aside(data.get("id"), bool(data.get("counts")))}))

    def handle_forget(self, message):
        """``ovos.teacher.learner.forget`` {"name"}: everything about a learner, away for good."""
        name = (message.data or {}).get("name")
        if not isinstance(name, str) or not name.strip():
            return
        self.progress.forget(name)
        self.forget_learner(name)
        self.bus.emit(message.response({"done": True}))

    def forget_learner(self, name: str):
        """For a teacher that keeps something about a learner in a file of its own: away with it here."""

    def handle_undo(self, message):
        """``…undo`` {"name"}: this teacher's last lesson with a learner, out again."""
        self.progress.reload()
        learner = self.progress.learner((message.data or {}).get("name") or " ")
        done = bool(learner) and self.progress.undo(learner, self.teacher_id)
        if done:
            self.publish_sections([learner])
        self.bus.emit(message.response({"done": done}))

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
        if self.voc_match_core(said, "grade_a"):
            return "a"
        if not self.voc_match_core(said, "age"):
            year = school_year_in(said, self.lang)       # "første klasse", "fourth grade"
            if year is not None:
                return grade_from_school_year(year)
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
        for eid in self.topic_ids():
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
        members = [e for e in self.topic_groups[group] if self.topic_of(e)]
        fits = [e for e in members if in_band(learner["grade"], self.topic_of(e).grade_from,
                                              self.topic_of(e).grade_to)] or members[:1]
        if len(fits) == 1:
            return fits[0]
        said = self.get_response(self._teacher().renderer.line(f"which_{group}"))
        picked = self.topic_in(said or "")
        return picked if picked in fits else fits[0]

    def choose(self, learner: dict):
        """(engine_id, level, mode) when the learner asks for no topic:
        a review that is due first, else the topic in their grade they have
        practised least. A teacher with topics but no engines: the topic in
        the learner's grade gone through longest ago (or never)."""
        if not self.engines:
            return self._choose_topic(learner), None, "lesson"
        due = [d for d in self.progress.due(learner, self.teacher_id) if d[0] in self.engines and self.can_teach(d[0])
               and (self.has_screen() or not self.engines[d[0]].needs_screen(d[1]))]
        if due:
            return due[0][0], due[0][1], "review"
        grade = learner["grade"]
        mapped = [ref.split("/")[0] for ref in self.curriculum.levels_for(grade)]
        candidates = [e for e in mapped if e in self.engines and self.can_teach(e)] or \
            [e.id for e in self.engines.values() if in_band(grade, e.grade_from, e.grade_to) and self.can_teach(e.id)] or \
            sorted(self.engines, key=lambda eid: abs(GRADE_IDS.index(self.engines[eid].grade_from)
                                                     - GRADE_IDS.index(grade)))[:1]
        eid = min(candidates, key=lambda e: self.progress.tried(learner, self.teacher_id, e))
        return eid, None, "lesson"

    def _choose_topic(self, learner: dict) -> Optional[str]:
        grade = (learner or {}).get("grade")
        mine = ((learner or {}).get("teachers", {}).get(self.teacher_id, {}) or {})
        fits = [t for t in self.topics.values() if not grade or in_band(grade, t.grade_from, t.grade_to)] \
            or list(self.topics.values())
        if not fits:
            return None
        return min(fits, key=lambda t: (mine.get(t.id) or {}).get("covered_at")
                   or (mine.get(t.id) or {}).get("last_seen") or 0).id

    # ---- running a lesson ------------------------------------------------------
    def run(self, session):
        """Speak a session's turns and listen, until it is done. While each
        line is said, the board shows it written. Answers come through
        converse, so whatever is said during the lesson reaches it. It belongs
        to the Emkay it was asked for on: the others can have one of their own."""
        with self._places.at(self._places.message()):
            self._run(session)

    def _run(self, session):
        self._session = self._last_session = session
        learners = getattr(session, "learners", None) or [getattr(session, "learner", None)]
        learners = [ln for ln in learners if self.progress.key_of(ln)]
        for ln in learners:
            self.progress.before_lesson(ln, self.teacher_id)
        self._board_shown = False
        self._drain()
        self.listen_on()
        try:
            turn = session.start()
            while True:
                lines = turn.lines
                boards = turn.boards or [None] * len(lines)
                asking = turn.expect and not turn.done
                for k, (line, board) in enumerate(zip(lines, boards)):
                    if self._session is not session:  # stopped while talking
                        return
                    expr = board.pop("face", None) if board else None
                    self.show_board(board)
                    last = k == len(lines) - 1
                    if asking and last:
                        self._asking = (line, board, turn.answer_lang, turn.answer_mode)
                        self.say(line, expect_response=True, answer_lang=turn.answer_lang,
                                 answer_mode=turn.answer_mode)
                    else:
                        self.say(line)
                    # the face for the moment comes after its line: while it
                    # speaks the face looks ahead (the session already left it
                    # out for calm mode, the safety layer and faces off)
                    self._send_face(expr)
                if turn.live and not turn.done and self._session is session:
                    turn = session.respond(self._live_step(turn.live))
                    continue
                if not asking and not turn.done and self._session is session:
                    # a pause with nobody asked (a demo between examples): wait a
                    # little, unless "stop" comes, then go on
                    self.keep_listening()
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
                self.keep_listening()
                heard = self.wait_for_answer()
                if self._session is not session:      # stopped while listening
                    break
                turn = session.respond(heard)
        finally:
            if self._session is session:
                self._session = None
            self.listen_as_before()
            aside = [self.progress.after_lesson(ln, self.teacher_id) for ln in learners]
            learner = self.progress.learner()
            self.publish_sections([learner] if learner else [])
            if any(aside):
                self._say("aside_kept", {"name": learners[0]["name"]})
            if self.gui is not None and self._board_shown:
                self.gui.release()
            self._board_shown = False

    # ---- listening during a lesson -------------------------------------
    #
    # Children think at their own pace, and after a question the listener
    # only listens for a few seconds. ovos-patient-listening does it the OVOS
    # way: the listener's hybrid mode for the lesson (listen_on), active again
    # every listen_every seconds while waiting, and the mode as before when the
    # lesson ends (listen_as_before) - mycroft.mic.listen now and then on a
    # listener without modes. The lesson's own words ("take your time" with the
    # hint, "are you still there?", the pause) are the teacher's (lesson.py).

    def wait_for_answer(self) -> Optional[str]:
        """The next thing said in the lesson, or None after ``answer_seconds``
        of quiet."""
        seconds = None
        if getattr(self._session, "calm", False):        # calm mode: more time to think
            seconds = float(self._pl_setting("answer_seconds")) * 1.5
        here = self._places.here
        heard = self.wait_listening(lambda seconds: here.heard.get(timeout=seconds),
                                    seconds=seconds, still=lambda: here.session is not None)
        return None if heard is NOTHING else heard

    def _drain(self):
        while not self._heard.empty():
            self._heard.get_nowait()

    def can_converse(self, message=None) -> bool:
        """Only while there is a lesson at the Emkay it was said to."""
        return message is not None and self._places.of(message).session is not None and \
            bool((message.data.get("utterances") or [""])[0])

    def converse(self, message=None) -> bool:
        if message is None:
            return False
        with self._places.at(message):
            return self._converse(message)

    def _converse(self, message) -> bool:
        if self._session is None:
            return False
        utterances = message.data.get("utterances") or []
        if not utterances:
            return False
        if self._passing is not None:          # a live step: this sentence is for the assistant
            if not self._passing:
                self._passing.append(utterances[0])
            return False
        utterance = utterances[0]
        # the teacher's own commands ("explain it simpler") – core's own
        # (hint, say it again, stop …) win when they are all that was said,
        # and over a teacher's phrase that is no longer than theirs
        if not self.core_command_only(utterance):
            try:
                if self.session_command(utterance):
                    return True                 # used up: the session waits where it was
            except Exception as e:              # noqa: BLE001 – a teacher's hook must not end the lesson
                self.log.warning(f"session_command: {e}")
        self._heard.put(utterance)
        return True

    # ---- a teacher's own commands during a session -------------------------------
    def core_command(self, utterance: str):
        """(name, length) of teacher-core's own command in ``utterance`` –
        "hint", "stop", "explain it" (I don't know) … – or (None, 0)."""
        from .speech import _words
        reader = self._teacher().reader
        name = reader.command(utterance)
        return (name, reader.said(utterance, name, core=True)) if name else (None, 0)

    def core_command_only(self, utterance: str) -> bool:
        """True when the whole sentence is one of teacher-core's commands ("stop")."""
        from .speech import _words
        name, length = self.core_command(utterance)
        return bool(name) and length >= len(_words(utterance))

    def session_command(self, utterance: str) -> bool:
        """Hook: a teacher's own command in the middle of a session – "explain
        it simpler", "say it slower", "spell it". Return True when
        ``utterance`` was one: it is used up, and the session waits where it
        was. Say what you like (``self.say``, ``self.show_board``) and end with
        ``self.resume()`` to get back to the question. teacher-core's own
        commands (hint, say it again, stop …) come first when they are all that
        was said; when your phrase only contains one ("explain it simpler"
        holds "explain it"), let it win only when it is longer –
        ``self.core_command(utterance)`` gives its length. By default: "explain
        it simpler" / "more technical" when ``explain_levels`` is on."""
        if self.explain_levels:
            way = self.explain_way(utterance)
            reader = self._teacher().reader
            longest = max(reader.said(utterance, "explain_simpler", core=True),
                          reader.said(utterance, "explain_technical", core=True))
            if way and longest > self.core_command(utterance)[1]:
                self.explain_again(way, utterance, in_session=True)
                return True
        return False

    def resume(self, back: Optional[str] = "explain_back"):
        """Back to the question the session asked: "now, back to what we were
        doing" (dialog ``back``, if there is one) and the question again, with
        its board."""
        r = self._teacher().renderer
        if back and r.has(back):
            self.say(r.line(back))
        if self._asking:
            line, board, answer_lang, answer_mode = self._asking
            self.show_board(board)
            self.say(line, expect_response=True, answer_lang=answer_lang, answer_mode=answer_mode)
        self.keep_listening()

    def _live_step(self, live: dict) -> Optional[dict]:
        """A live step (``Session.live``): open the microphone, let the next
        sentence through the pipeline, and wait for one of the events. What
        came back goes to the lesson; None after the timeout. "Stop" said
        then is the pipeline's, and stops the lesson the usual way."""
        got = queue.Queue()
        handlers = []
        here = key_of(self._places.message())
        for name in live.get("until") or ():
            handler = (lambda n: lambda m: got.put((n, dict(m.data or {}))) if self._from_here(m, here) else None)(name)
            self.bus.on(name, handler)
            handlers.append((name, handler))
        self._passing = []
        try:
            self._answer("mycroft.mic.listen", {})
            event, data = got.get(timeout=float(live.get("timeout") or 30))
        except queue.Empty:
            return None
        finally:
            said, self._passing = self._passing, None
            for name, handler in handlers:
                self.bus.remove(name, handler)
        return {"event": event, "data": data, "utterance": said[0] if said else None}

    @staticmethod
    def _from_here(message, here: str) -> bool:
        """An event of this place – or one that doesn't say where it comes from."""
        return not names_a_place(message) or key_of(message) in (here, "default")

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
            mode = chosen if mode in ("lesson", "review") else mode
        if eid not in self.engines:
            # a topic the teacher teaches its own way: its handle_lesson does it
            self.log.warning(f"{self.skill_id}: no engine for {eid!r} – override handle_lesson")
            return
        if self._screen_only(eid):
            return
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
        if not self.engines or (eid and eid not in self.engines):
            return                         # nothing to show worked through: the teacher's own demo, if any
        self.run(Demo(self._teacher(), [eid] if eid else None))

    def handle_quick(self, message):
        learner = self._learner()
        if not learner:
            return
        utt = message.data.get("utterance", "")
        eid = self.engine_for(message.data.get("topic") or utt, learner) or self.choose(learner)[0]
        if eid not in self.engines:            # quick practice needs an engine: the teacher's own lesson
            self.handle_lesson(message)
            return
        if self._screen_only(eid):
            return
        count = default_parse(message.data.get("count") or "", None, self.lang) or self.practice_count
        self.run(Lesson(self._teacher(), learner, eid, mode="quick", count=max(1, min(int(count), 30))))

    def handle_quiz(self, message):
        learners = [self.progress.learner(n) for n in self.progress.names()]
        if len(learners) < 2:
            self._say("quiz_needs_two")
            return
        utt = message.data.get("utterance", "")
        eid = self.topic_in(message.data.get("topic") or utt) or self.choose(learners[0])[0]
        if eid not in self.engines:
            return                              # a quiz needs an engine
        self.run(Quiz(self._teacher(), [self._as_sure_as_we_are(ln) for ln in learners], eid))

    def handle_homework(self, message):
        # the whole sentence first ("er 91 et primtal" needs its words), then the problem part
        said = [message.data.get("utterance"), message.data.get("problem")]
        if not self._help([x for x in said if x]):
            self._guided_homework(first=False)

    def handle_homework_help(self, message):
        # "jeg skal have hjælp til mine lektier": ask what the problem is
        self._guided_homework(first=True)

    def handle_concept(self, message):
        said = [message.data.get("utterance"), message.data.get("concept")]
        if not self._help([x for x in said if x]):
            self._guided_homework(first=False)

    # ---- explaining at three levels (explain.py) -----------------------------
    explain_levels: bool = False       # "explain it simpler" / "more technical" for this teacher
    concept_for_engine: dict = {}      # engine id -> the concept its lessons are about
    concept_drawings: dict = {}        # concept -> a drawing for the board while it is explained

    def concepts(self) -> List[str]:
        """The concepts the teacher explains: every ``concept_<name>_normal``
        it has, in its teacher.json or as .dialog files."""
        from .speech import pack
        d = lang_dir(join(self.res_dir, "locale"), self.lang)
        if not d:
            return []
        keys = set(pack(d))
        for root, _, names in os.walk(d):
            keys |= {n[:-7] for n in names if n.endswith(".dialog")}
        return sorted(k[len("concept_"):-len("_normal")] for k in keys
                      if k.startswith("concept_") and k.endswith("_normal"))

    def explain_level(self) -> str:
        """The level to explain at: the one asked for last in this
        conversation, else the learner's grade's."""
        from . import explain
        if self._level_pref:
            return self._level_pref
        learner = self.progress.learner() if getattr(self, "progress", None) else None
        return explain.start_level((learner or {}).get("grade"))

    def explain_way(self, utterance: str) -> int:
        """-1 for "explain it simpler", +1 for "more technical", 0 for neither."""
        reader = self._teacher().reader
        simpler = reader.said(utterance, "explain_simpler", core=True)
        technical = reader.said(utterance, "explain_technical", core=True)
        if simpler > technical:
            return -1
        return 1 if technical else 0

    def remember_explained(self, concept: str, level: str):
        self._explained = (concept, level)

    def explain_concept(self, concept: str, level: Optional[str] = None):
        """Explain a concept at the learner's level – a session of its own."""
        from .explain import Explain
        self.run(Explain(self._teacher(), concept, level or self.explain_level(),
                         drawing=self.concept_drawings.get(concept), on_explained=self.remember_explained))

    def now_explained(self):
        """(concept, level) "simpler" is about now: the explanation running,
        the concept of the lesson's topic, or the last one explained."""
        from .explain import Explain
        s, last = self._session, self._explained
        if isinstance(s, Explain):
            return s.concept, last[1] if last and last[0] == s.concept else s.level
        engine = getattr(s, "engine", None)
        if engine is not None and engine.id in self.concept_for_engine:
            concept = self.concept_for_engine[engine.id]
            return concept, last[1] if last and last[0] == concept else self.explain_level()
        return last or (None, None)

    def explain_again(self, way: int, utterance: str = "", in_session: bool = False):
        """One level simpler or more technical – of the concept named, or the
        one being explained. In a session it is said now, and then back to
        the question; on its own it is an explanation of its own."""
        from . import explain
        r = self._teacher().renderer
        named = explain.find(utterance, self.concepts(), self._teacher().reader.phrases)
        concept, level = (named, self.explain_level()) if named else self.now_explained()
        if not concept:
            self.say(r.line("explain_which"))
            if in_session:
                self.resume(back=None)
            return
        new = explain.move(level or "normal", way)
        if new is None:
            self.say(r.line("explain_no_simpler" if way < 0 else "explain_no_more_technical"))
            if in_session:
                self.resume(back=None)
            return
        self._level_pref = new
        self.remember_explained(concept, new)
        if not in_session:
            self.explain_concept(concept, new)
            return
        title = r.pair("concept_title_" + concept)[1] if r.has("concept_title_" + concept) else ""
        lines = []
        for sentence in explain.sentences(r.line(explain.key(concept, new))):
            lines.append(sentence)
            self.show_board({"title": title, "lines": lines[-6:], "asking": False, "current": sentence,
                             "drawing": self.concept_drawings.get(concept),
                             "step": -1, "ask_step": None, "solving": False})
            self.say(sentence)
        self.resume()

    def handle_explain_simpler(self, message):
        self.explain_again(-1, message.data.get("utterance", ""))

    def handle_explain_technical(self, message):
        self.explain_again(1, message.data.get("utterance", ""))

    # ---- the teacher pipeline ------------------------------------------------
    #
    # One pipeline plugin (pipeline.py) hears "teach me fractions", "shall we do
    # some times tables", "school time" for every teacher and sends the one it
    # belongs to ovos.teacher.<id>.request. The teacher tells it what it
    # teaches when it starts and when the pipeline asks.

    def pipeline_on(self) -> bool:
        """True when the teacher pipeline is in ``intents.pipeline``: the
        teacher's own lesson intents are then not registered."""
        try:
            from ovos_config import Configuration
            pipeline = (Configuration().get("intents") or {}).get("pipeline") or []
        except Exception:
            return False
        return any(str(p).startswith("ovos-teacher-pipeline") for p in pipeline)

    def _locale_phrases(self, lang: str, name: str) -> List[str]:
        """A voc of the teacher's in any language, every sentence spelled out."""
        from .pipeline import expand
        from .speech import _read_lines
        d = lang_dir(join(self.res_dir, "locale"), lang)
        path = find_file(d, f"{name}.voc") if d else None
        if not path:
            return []
        out = []
        for line in _read_lines(path):
            out += [s for s in expand(line) if s not in out]
        return out

    def pipeline_open(self) -> bool:
        """Hook: False while the teacher takes no requests (a parent has
        switched it off). It then tells the pipeline nothing."""
        return True

    def announced_engines(self) -> List[str]:
        """Hook: the topics the pipeline may send here (all of them; a teacher
        behind a parent's level gives only those turned on)."""
        return self.topic_ids()

    def _panel_prefixes(self) -> List[str]:
        """ovos.teacher.<id>., and the control panel page's own "bus" when the
        teacher's controlpanel.json has another (an older teacher's prefix)."""
        own = f"ovos.teacher.{self.teacher_id}."
        prefixes = [own]
        try:
            with open(join(self.res_dir, "controlpanel.json"), encoding="utf-8") as f:
                page_bus = json.load(f).get("bus")
        except (OSError, ValueError, AttributeError, TypeError):
            page_bus = None
        if isinstance(page_bus, str) and page_bus.endswith(".") and page_bus != own:
            prefixes.append(page_bus)
        return prefixes

    def _own(self, name: str) -> bool:
        """True when the teacher has its own ``name`` instead of TeacherSkill's."""
        return getattr(type(self), name, None) is not getattr(TeacherSkill, name, None)

    def announcement(self) -> dict:
        """What this teacher teaches, in every language it speaks: its
        subject's names (``subject.voc``) and each topic's phrases
        (``topic_<engine>.voc``, the groups' ``group_<name>.voc`` too)."""
        langs = {}
        root = join(self.res_dir, "locale")
        try:
            folders = sorted(d for d in os.listdir(root) if os.path.isdir(join(root, d)))
        except OSError:
            folders = []
        for lang in folders or self.native_langs:
            topics = {eid: self._locale_phrases(lang, f"topic_{eid}") for eid in self.announced_engines()}
            for group in self.topic_groups:
                topics[f"group_{group}"] = self._locale_phrases(lang, f"group_{group}")
            topics = {k: v for k, v in topics.items() if v}
            subject = self._locale_phrases(lang, "subject")
            if topics or subject:
                langs[lang] = {"subject": subject, "topics": topics}
        grades = {tid: [self.topic_of(tid).grade_from, self.topic_of(tid).grade_to] for tid in self.topic_ids()}
        return {"teacher_id": self.teacher_id, "skill_id": self.skill_id, "langs": langs, "grades": grades}

    def announce(self, message=None):
        """Tell the pipeline what this teacher teaches – or, switched off, that it is gone."""
        if not self.pipeline_open():
            self.bus.emit(Message("ovos.teacher.gone", {"teacher_id": self.teacher_id}))
            return
        self.bus.emit(Message("ovos.teacher.announce", self.announcement(), {"skill_id": self.skill_id}))

    def handle_teacher_load(self, message):
        """``ovos.teacher.load`` for this teacher: it's loaded already. It
        hasn't announced itself, so it is turned off – the pipeline says so."""
        if message.data.get("teacher_id") == self.teacher_id:
            self.bus.emit(message.response({"status": "loaded", "teacher_id": self.teacher_id}))

    def handle_teacher_request(self, message):
        """The pipeline's request: ``mode`` lesson, explain, review, quick,
        quiz, school, ask (two teachers fit) or unknown (none does).

        Another skill can ask too (Day Plan's "Maths 15 teacher:math"): with
        ``learner`` the lesson is that learner's, without asking who, and
        ``ovos.teacher.<id>.request.done`` says when it is over –
        {"source", "mode", "completed"}, completed false when it was stopped
        or couldn't start."""
        try:
            self.activate()                    # answers come through converse
        except Exception:
            pass
        mode = message.data.get("mode", "lesson")
        self._last_session = None
        ran = False
        try:
            if not self.pipeline_open():
                return
            name = message.data.get("learner")
            if name and not self.progress.switch(name):
                # someone new to this teacher: asked their grade, as always
                grade = self._ask_grade(name)
                if not grade:
                    return
                self.progress.add(name, grade)
                self.progress.save()
                self._say("welcome_learner", {"name": name})
            ran = self._request(message, mode)
        finally:
            stopped = getattr(self._last_session, "stopped", False)
            self.bus.emit(message.forward(f"ovos.teacher.{self.teacher_id}.request.done", {
                "source": message.data.get("source"), "mode": mode,
                "completed": bool(ran and not stopped)}))

    def _request(self, message, mode) -> bool:
        """Run a request through the handlers; False when there was nothing to run."""
        # through the handlers, so a teacher's own (a talk instead of a lesson,
        # a parent's switch) is what runs
        if mode == "lesson":
            self.handle_lesson(message)
        elif mode == "explain":
            self.handle_explain(message)
        elif mode == "review":
            if self._own("handle_lesson"):
                self.handle_lesson(message)
            else:
                self._lesson(message, "review")
        elif mode == "quick":
            self.handle_quick(message)
        elif mode == "quiz":
            self.handle_quiz(message)
        elif mode == "school":
            self.handle_school(message)
        elif mode == "ask":
            self.handle_which(message)
        elif mode == "unknown":
            names = message.data.get("names") or {}
            subjects = [names.get(t, t) for t in message.data.get("teachers") or [self.teacher_id]]
            self._say("topic_unknown_all", {"topic": message.data.get("topic", ""),
                                            "subjects": self._teacher().renderer.join(subjects, "or")})
            return False
        else:
            return False
        return True

    def _hand_over(self, message, tid: str, data: dict):
        if tid == self.teacher_id:
            self.handle_teacher_request(message.forward(message.msg_type, data))
        else:
            self.bus.emit(message.forward(f"ovos.teacher.{tid}.request", data))

    def handle_which(self, message):
        """Two teachers fit ("teach me about the heart": body or brain?): ask
        which, and hand it to that one."""
        data = dict(message.data)
        choices = data.get("choices") or [self.teacher_id]
        names = data.get("names") or {}
        r = self._teacher().renderer
        said = self.get_response(r.line("which_teacher", {"choices": r.join([names.get(t, t) for t in choices], "or")}))
        if not said:
            return
        picked = None
        for tid in choices:
            if f" {normalize_words(names.get(tid, tid))} " in f" {normalize_words(said)} ":
                picked = tid
        for k, voc in enumerate(("choice_first", "choice_second", "choice_third")):
            if picked is None and k < len(choices) and self.voc_match_core(said, voc):
                picked = choices[k]
        if picked is None:
            if self.voc_match_core(said, "no") or self.voc_match_core(said, "stop"):
                return
            picked = choices[0]
        data.update({"mode": data.get("asked", "lesson"), "teacher_id": picked})
        self._hand_over(message, picked, data)

    def school_plan(self, learner: dict, teachers: List[str], size: int = 2) -> List[str]:
        """Which teachers today, in order: the ones with the most reviews due
        across the staff room first, then this teacher and the others in turn."""
        due = {}
        for tid in teachers:
            try:
                due[tid] = len(self.progress.due(learner, tid))
            except Exception:
                due[tid] = 0
        plan = sorted([t for t in teachers if due[t]], key=lambda t: -due[t])[:size]
        for tid in [self.teacher_id] + list(teachers):
            if len(plan) >= size:
                break
            if tid not in plan and tid in teachers:
                plan.append(tid)
        return plan

    def handle_school(self, message):
        """ "School time": a plan from what is due across all the teachers –
        "Today: maths, then reading. Shall we start?" – and from one teacher to
        the next. The first teacher makes the plan; each one teaches its part
        and hands over (``plan`` and ``step`` in the request)."""
        learner = self._learner()
        if not learner:
            return
        data = dict(message.data)
        r = self._teacher().renderer
        names = data.get("names") or {}
        plan = data.get("plan")
        if plan is None:
            plan = self.school_plan(learner, data.get("teachers") or [self.teacher_id])
            said = self.get_response(r.line("school_plan", {
                "name": learner["name"], "plan": r.join([names.get(t, t) for t in plan], "then")}))
            if not said or self.voc_match_core(said, "no") or self.voc_match_core(said, "stop"):
                self._say("school_later")
                return
            data.update({"plan": plan, "step": 0})
            if plan[0] != self.teacher_id:
                self._hand_over(message, plan[0], data)
                return
        step = int(data.get("step") or 0)
        self._last_session = None
        if self._own("handle_lesson"):
            # the teacher's own way (a talk, a parent's level): it picks the topic
            self.handle_lesson(message.forward(message.msg_type, {"utterance": "", "topic": ""}))
        else:
            eid, level, mode = self.choose(learner)
            if eid in self.engines and not self._screen_only(eid):
                self.run(Lesson(self._teacher(), learner, eid, level=level, mode=mode))
        if getattr(self._last_session, "stopped", False):
            return
        if step + 1 < len(plan):
            nxt = plan[step + 1]
            self._say("school_next", {"subject": names.get(nxt, nxt)})
            data.update({"step": step + 1, "teacher_id": nxt})
            self._hand_over(message, nxt, data)
        else:
            self._say("school_done", {"name": learner["name"]})

    # ---- answering questions (OVOS common query) ---------------------------
    QA_CONF = {"concept": 0.9, "problem": 0.85}

    def handle_common_query_ping(self, message):
        self.bus.emit(message.reply("ovos.common_query.pong", {"skill_id": self.skill_id, "is_classic_cq": True},
                                    {"skill_id": self.skill_id}))

    def answer_question(self, utterance: str):
        """Hook: the teacher's own answer to a question asked of the whole
        assistant, or None to leave it to others. An :class:`answer.Answer`
        (said line by line with its board, and its offer), or a dict with
        ``board`` (shown while it is said),
        ``answer`` (said; may mix languages, see say), ``conf`` (0–1: only
        high when the teacher really knows), and optionally ``offer`` (a dialog
        key asked as yes/no afterwards: "Skal jeg sætte det på din
        gloseliste?") and anything :meth:`after_answer` needs. Problems and
        words (homework_problem, concept) are answered without it."""
        return None

    def after_answer(self, data: dict):
        """Hook: the learner said yes to the offer after an answer – by
        default work the problem through or explain the word with an example,
        and then offer one like it together. An answer of the teacher's own
        (``answer_question``) that names an ``engine`` starts a lesson in that
        topic instead – unless it says ``"lesson": False``."""
        if data.get("then"):
            self.follow_up(data["then"], data)
            return
        eid = data.get("engine")
        if data.get("kind") == "own" and eid in self.engines and data.get("lesson", True):
            learner = self._learner()
            if learner:
                self.run(Lesson(self._teacher(), learner, eid))
            return
        self._help([data.get("phrase", "")])

    # ---- shared words for questions ----------------------------------------------
    QUESTION_KINDS = ("what", "how", "how_much", "why", "tell")

    def asks(self, utterance: str, kind: str) -> bool:
        """Does ``utterance`` ask "what is …" (``what``), "how do you …"
        (``how``), "how many/much" (``how_much``), "why …" (``why``) or "tell
        me about …" (``tell``)? teacher-core's ``question_<kind>.voc`` in every
        language; a teacher's own voc of the same name wins."""
        return bool(self._teacher().reader.said(utterance or "", f"question_{kind}"))

    def question_kind(self, utterance: str) -> Optional[str]:
        """The kind of question ``utterance`` is – the longest phrase wins
        ("how many" over "how") – or None."""
        reader = self._teacher().reader
        said = [(reader.said(utterance or "", f"question_{k}"), k) for k in self.QUESTION_KINDS]
        best = max(said)
        return best[1] if best[0] else None

    # ---- answers: a teacher that mostly answers (answer.py) ----------------------
    def prepared(self, a: Answer) -> Answer:
        """An answer made ready to say: an answer that names a lesson
        (``a.lesson``) and has no offer of its own gets "shall we practise
        it?" – then_lesson starts it. The lesson is an engine, or one of the
        teacher's own topics (make_topics), which its handle_lesson teaches."""
        if a.lesson and not a.offer and (a.lesson in self.engines or a.lesson in self.topics):
            r = self._teacher().renderer
            a.offer, a.then = "qa_offer_lesson", "lesson"
            a.offer_data = {**(a.offer_data or {}), "eid": a.lesson,
                            "topic": r.line("topic_" + a.lesson) if r.has("topic_" + a.lesson) else a.lesson}
        return a

    def then_lesson(self, data: dict):
        """Yes to "shall we practise it?" after an answer: a lesson in its
        topic – a learner is asked for only now. A topic of the teacher's own
        (no engine) goes to its own handle_lesson, the way school time does."""
        eid = data.get("lesson_engine") or (data.get("offer_data") or {}).get("eid")
        if eid not in self.engines:
            if eid in self.topics and self._own("handle_lesson"):
                asked, data = self._places.message(), {"utterance": "", "topic": eid}
                lesson = f"ovos.teacher.{self.teacher_id}.lesson"
                self.handle_lesson(asked.forward(lesson, data) if asked else Message(lesson, data))
            return
        learner = self._learner()
        if learner:
            self.run(Lesson(self._teacher(), learner, eid))

    def say_answer(self, a: Answer, offer: bool = True):
        """Say an answer line by line, the board showing each as it is said,
        then ask its offer ("shall I show it on the star map?"); "yes" calls
        ``then_<name>(data)``. The same from an intent and from common query.
        No learner is needed. An answer about a concept is what "explain it
        simpler" is about afterwards."""
        a = self.prepared(a)
        if a.concept:
            self.remember_explained(a.concept, a.level or self.explain_level())
        for i, (said, _) in enumerate(a.lines):
            self.show_board(a.board(i))
            self.say(said)
        if offer and a.offer:
            r = self._teacher().renderer
            if self.ask_yesno(r.line(a.offer, a.offer_data)) == "yes":
                self.after_answer(a.to_data())

    def follow_up(self, then: str, data: dict):
        """Hook: "yes" to an answer's offer – calls the teacher's ``then_<then>(data)``."""
        handler = getattr(self, f"then_{then}", None)
        if callable(handler):
            handler(data)

    # ---- around a talk, and a screen that repeats ----------------------------------
    def before_talk(self, topic: str):
        """Hook: before a talk about ``topic`` – a picture on the screen and a
        sentence about it, a map, a recipe's photo."""

    def after_talk(self, topic: str):
        """Hook: after a talk that went all the way through."""

    def start_talk(self, learner: dict, topic: str, **kwargs):
        """A talk about ``topic`` (lesson.Talk) with the hooks around it.
        ``covered`` defaults to keeping that the topic was gone through."""
        from .lesson import Talk

        def covered(ln, t):
            self.progress.covered(ln, self.teacher_id, t)
            self.progress.save()
        kwargs.setdefault("covered", covered)
        self.before_talk(topic)
        self.run(Talk(self._teacher(), learner, topic, **kwargs))
        if self._last_session is not None and not getattr(self._last_session, "stopped", False):
            self.after_talk(topic)

    def show_repeating(self, make_board, every: float = 300, for_at_most: float = 3 * 3600,
                       name: str = "teacher_repeating"):
        """A screen drawn now and again every ``every`` seconds, for at most
        ``for_at_most`` – the turning starry sky, a clock – until "stop".
        ``make_board()`` gives the board each time (None ends it)."""
        self.stop_repeating()
        board = make_board()
        if board is None:
            return
        self.show_board(board)
        # the ticks come from the scheduler: they answer the conversation this started in
        self._repeating = {"make": make_board, "left": max(1, int(for_at_most // every)), "name": name,
                           "from": dig_for_message()}
        self.schedule_repeating_event(self._repeat_tick, None, every, name=name)

    def _repeat_tick(self, message=None):
        rep = getattr(self, "_repeating", None)
        if not rep:
            return
        rep["left"] -= 1
        board = rep["make"]() if rep["left"] > 0 else None
        if board is None:
            self.stop_repeating()
            return
        self._show_answering(rep.get("from"), board)

    def _show_answering(self, message, board):
        """Show a board as an answer to ``message``: GUIInterface and ``_answer``
        find the message being handled on the stack (dig_for_message), and this
        frame's ``message`` comes before the scheduler's own on a tick."""
        self.show_board(board)

    def stop_repeating(self) -> bool:
        """End a repeating screen; True when there was one."""
        rep = getattr(self, "_repeating", None)
        self._repeating = None
        if not rep:
            return False
        try:
            self.cancel_scheduled_event(rep["name"])
        except Exception:  # noqa: BLE001 – not scheduled (tests)
            pass
        return True

    def quick_answer(self, utterance: str) -> Optional[dict]:
        """A short answer to a question about one of the teacher's topics, or None:
        {"answer": what is said, "kind": "problem"|"concept"|…, "engine", …}. The
        answer is followed by an offer to show how (or an example)."""
        if not self.settings.get("answer_questions", True):
            return None
        own = self.answer_question(utterance)
        if isinstance(own, Answer):
            own = self.prepared(own).to_data() if own.lines else None
        if own and own.get("answer"):
            return {"kind": "own", **own}
        r = self._teacher().renderer
        found = self.homework_problem(utterance)
        if found:
            eid, p = found
            data = {**p.data, "answer": p.answer}
            key = "answer_" + p.question if r.has("answer_" + p.question) else "qa_answer"
            return {"answer": r.line(key, data), "kind": "problem", "engine": eid}
        found = self.concept(utterance)
        if found:
            concept, eid = found
            return {"answer": r.line("concept_" + concept), "kind": "concept", "engine": eid, "concept": concept}
        return None

    def handle_question_query(self, message):
        phrase = message.data.get("phrase", "")
        self.bus.emit(message.response({"phrase": phrase, "skill_id": self.skill_id, "searching": True}))
        s = self.safety()
        kind = s.heard(phrase)
        if kind:
            # a child telling something serious: answered kindly, before anything else
            r = self._teacher().renderer
            answer = " ".join(said for said, _ in s.response(kind, r, s.danger(phrase)))
            self.bus.emit(message.response({"phrase": phrase, "skill_id": self.skill_id, "answer": answer,
                                            "handles_speech": True, "conf": 1.0,
                                            "callback_data": {"kind": "safety", "safety": kind,
                                                              "danger": s.danger(phrase)}}))
            return
        try:
            qa = self.quick_answer(phrase)
        except Exception:
            self.log.exception(f"{self.skill_id}: could not answer {phrase!r}")
            qa = None
        if not qa:
            self.bus.emit(message.response({"phrase": phrase, "skill_id": self.skill_id, "searching": False}))
            return
        self.bus.emit(message.response({"phrase": phrase, "skill_id": self.skill_id, "answer": qa["answer"],
                                        "handles_speech": True, "callback_data": {**qa, "phrase": phrase},
                                        "conf": qa.get("conf", self.QA_CONF.get(qa["kind"], 0.8))}))

    def handle_question_action(self, message):
        # our answer was chosen: say it, then offer to show how
        if message.data.get("skill_id") != self.skill_id:
            return
        data = dict(message.data.get("callback_data") or {})
        if data.get("kind") == "safety":
            self.say_safety(data.get("safety") or "help", bool(data.get("danger")))
            return
        # the question, for after_answer: by then "yes" is the newest sentence
        ctx = getattr(message, "context", None) or {}
        session = message.data.get("session") or ctx.get("session") or {}
        for key, value in (("utterance_id", message.data.get("utterance_id") or ctx.get("utterance_id")),
                           ("utterance", message.data.get("phrase") or message.data.get("utterance")),
                           ("session_id", session.get("session_id") if isinstance(session, dict) else None)):
            if value and key not in data:
                data[key] = value
        if data.get("lines"):
            # an Answer: said line by line, the board following along
            self.say_answer(Answer.from_data(data), offer=False)
        elif data.get("answer"):
            # not wait=True: on Emkay the wait for the sound to end held up
            # everything else; the offer below is said after it anyway
            self.show_board(data.get("board"))       # an answer's board, while it is said
            self.say(data["answer"], wait=False)
        self.activate()
        r = self._teacher().renderer
        eid = data.get("engine")
        lesson = data.get("kind") == "own" and eid in self.engines and data.get("lesson", True)
        offer = data.get("offer") or ("qa_offer_how" if data.get("kind") == "problem" else
                                      "qa_offer_example" if data.get("kind") == "concept" else
                                      "qa_offer_lesson" if lesson else None)
        if not offer:
            return
        offer_data = data.get("offer_data")
        if offer_data is None and lesson:
            offer_data = {"topic": r.line("topic_" + eid) if r.has("topic_" + eid) else eid}
        yes = self.ask_yesno(r.line(offer, offer_data))
        if yes == "yes":
            self.after_answer(data)

    def _help(self, said: List[str]) -> bool:
        """Help with what was said: a problem worked through, or a word
        explained. False if it was neither."""
        for text in said:
            found = self.homework_problem(text)
            if found:
                eid, problem = found
                self.run(Homework(self._teacher(), eid, problem))
                return True
        for text in said:
            found = self.concept(text)
            if found:
                concept, eid = found
                learner = self._learner(ask=False)
                level = None
                if eid and learner and eid in self.engines:
                    st = self.progress.state(learner, self.teacher_id, eid)
                    level = st.get("level")
                    if not level:
                        from . import adaptive
                        level = adaptive.start_level(self.engines[eid], learner["grade"])
                self.run(Concept(self._teacher(), concept, eid, level))
                return True
        return False

    def _guided_homework(self, first: bool):
        """Ask for the problem – as it stands in the book – twice if need be."""
        r = self._teacher().renderer
        keys = ["homework_ask", "homework_again"] if first else ["homework_again"]
        for key in keys:
            said = self.get_response(r.line(key))
            if not said:
                return
            if self._help([said]):
                return
        self._say("homework_unknown")

    def _summary(self, learner) -> dict:
        return report.summary(learner, self.teacher_id, self.engines, self.curriculum)

    def make_progress(self, path, owner) -> Progress:
        """The learners' progress. A teacher that keeps only which topics were
        gone through returns ``progress.TopicsProgress(path, owner=owner)``."""
        return Progress(path, owner=owner)

    # ---- the staff room ------------------------------------------------------------
    def section(self, learner) -> dict:
        """What this teacher shows of ``learner`` in the staff room
        (docs/staffroom.md). A teacher may override it to add its own."""
        r = self._teacher().renderer
        title = r.line("subject") if r.has("subject") else self.teacher_id
        return report.section(self._summary(learner), r, self.teacher_id, title, learner)

    def publish_sections(self, learners=None):
        """Leave this teacher's section of each learner (all if None) in the
        shared progress file, for the staff room."""
        try:
            for ln in learners if learners is not None else [self.progress.learner(n) for n in self.progress.names()]:
                if ln and ln.get("teachers", {}).get(self.teacher_id):
                    ln.setdefault("sections", {})[self.teacher_id] = self.section(ln)
            self.progress.save()
        except Exception as err:  # noqa: BLE001 – the overview must never stop a lesson
            self.log.warning(f"staff room: {err!r}")

    def handle_progress_handed(self, message):
        """``ovos.teacher.progress`` {"learner": "Sofie", "section": {...}} – a
        teacher that is no skill hands over its section (docs/staffroom.md)."""
        data = message.data or {}
        section, name = data.get("section") or {}, data.get("learner")
        teacher = section.get("teacher")
        if not (name and teacher and isinstance(section, dict)) or teacher == self.teacher_id:
            return
        self.progress.put_section(name, teacher, section)
        self.progress.save()

    def handle_panel_calm(self, message):
        # the control panel's "Calm mode" on a learner's row: on, or off again
        self.progress.reload()
        ln = self.progress.learner((message.data or {}).get("name"))
        if ln:
            self.progress.set_calm(ln, not ln.get("calm"))
            self.progress.save()
        self.bus.emit(message.response({"calm": bool(ln and ln.get("calm"))}))

    def handle_panel_faces(self, message):
        # the control panel's "Face expressions" on a learner's row: off for
        # someone who finds them distracting, or on again
        self.progress.reload()
        ln = self.progress.learner((message.data or {}).get("name"))
        if ln:
            self.progress.set_faces(ln, bool(ln.get("no_faces")))
            self.progress.save()
        self.bus.emit(message.response({"faces": bool(ln) and not ln.get("no_faces")}))

    def handle_panel_staffroom(self, message):
        # the control panel's download: every teacher's section, one learner or all
        import base64
        self.progress.reload()
        r = self._teacher().renderer
        name = (message.data or {}).get("name")
        names = [name] if name else self.progress.names()
        learners = [ln for ln in (self.progress.learner(n) for n in names) if ln]
        self.publish_sections(learners)
        data = report.staffroom_pdf(learners, r)
        file = "-".join(x for x in (r.line("staffroom_file"), learners[0]["name"] if name and learners else "")
                        if x) or "staffroom"
        self.bus.emit(message.response({"pdf": base64.b64encode(data).decode("ascii"), "file": file}))

    def handle_progress(self, message):
        # "hvordan går det med min matematik": a few sentences, and the
        # overview on the screen – every topic with its steps and share right
        learner = self._learner(ask=False)
        if not learner:
            self._say("progress_nobody")
            return
        r = self._teacher().renderer
        if not self.sure_who():                # her results are hers
            self._say("progress_only_for", {"name": learner["name"]})
            return
        s = self._summary(learner)
        if not s["topics"]:
            self._say("progress_none", {"name": learner["name"]})
            return
        self._show_svg(report.svg(s, r))
        for line in report.spoken(s, r):
            self.say(line)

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
        data = report.pdf([self._summary(ln) for ln in learners], r, subject, self.teacher_id)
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
        return r.join([r.line(f"topic_{eid}") for eid in self.topic_ids()])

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
            grade = r.line(f'grade_{ln["grade"]}') + (f' · {r.line("calm_mode_name")}' if ln.get("calm") else "")
            rows.append({"name": ln["name"], "grade": grade,
                         "topics": ", ".join(topics),
                         "totals": r.pair("report_board_totals", {"mastered": s["mastered"],
                                                                   "pct": s["pct"] or 0})[1]})
        self.bus.emit(message.response({"items": rows}))

    def can_stop(self, message=None) -> bool:
        """Is there anything of ours to stop where it was said?"""
        if message is None or not names_a_place(message):
            return bool(self._places.busy() or getattr(self, "_repeating", None))
        return self._places.of(message).session is not None or self._repeating_at(message)

    def stop(self):
        """Stop the lesson at the Emkay "stop" was said to – all of them when
        nobody says where (the control panel, the skill going away)."""
        message = self._places.message()
        if message is None or not names_a_place(message):
            return self.stop_everywhere()
        repeating = self._repeating_at(message) and self.stop_repeating()
        return self._stop_place(self._places.of(message)) or repeating

    def stop_everywhere(self) -> bool:
        repeating = self.stop_repeating()
        return any([self._stop_place(p) for p in self._places.busy()]) or repeating

    @staticmethod
    def _stop_place(place) -> bool:
        session, place.session = place.session, None
        if session is None:
            return False
        session.stop()
        place.heard.put(None)              # wake the lesson that waits for an answer
        return True

    def _repeating_at(self, message) -> bool:
        rep = getattr(self, "_repeating", None)
        return bool(rep) and key_of(rep.get("from")) == key_of(message)
