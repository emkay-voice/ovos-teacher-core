import time
"""TeacherSkill on a fake bus, with the capitals example as the teacher."""
import pytest
from ovos_utils.fakebus import FakeBus

from examples.capitals import CapitalsTeacherSkill
from ovos_bus_client.message import Message


@pytest.fixture
def skill(tmp_path, monkeypatch):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.said = []
    monkeypatch.setattr(s, "speak", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    s.gui = None
    return s


def set_lang(skill, monkeypatch, lang):
    monkeypatch.setattr(type(skill), "lang", property(lambda self: lang))


def answers(skill, monkeypatch, replies):
    """What the learner says: to questions asked with get_response (name,
    grade) and, during a lesson, what reaches it through converse."""
    replies = iter(replies)

    def get_response(dialog=None, *a, **k):
        skill.said.append(dialog)
        return next(replies, None)
    monkeypatch.setattr(skill, "get_response", get_response)
    monkeypatch.setattr(skill, "wait_for_answer", lambda: next(replies, None))


def test_a_new_learner_is_asked_name_and_grade(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    answers(skill, monkeypatch, ["my name is Sofie", "I'm in grade 3"] + ["Oslo"] * 20)
    skill.handle_lesson(Message("x", {"utterance": "teach me capitals", "topic": "capitals"}))
    learner = skill.progress.learner()
    assert learner["name"] == "Sofie" and learner["grade"] == "g3"
    assert any("capital of" in (line or "") for line in skill.said)
    assert skill.progress.tried(learner, "capitals", "capitals") > 0


def test_grade_from_what_is_said(skill, monkeypatch):
    set_lang(skill, monkeypatch, "da-DK")
    assert skill.grade_in("jeg går i 4. klasse") == "g4"
    assert skill.grade_in("børnehaveklasse") == "k"
    assert skill.grade_in("jeg går i børnehave") == "p4"
    assert skill.grade_in("jeg er fem år") == "k"
    assert skill.grade_in("ved ikke") is None


def test_switching_learner(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    skill.progress.add("ida", "g2")
    skill.handle_switch_learner(Message("x", {"name": "emil"}))
    assert skill.progress.learner()["name"] == "Emil"
    answers(skill, monkeypatch, ["grade 1"])
    skill.handle_switch_learner(Message("x", {"name": "noah"}))
    assert skill.progress.learner()["grade"] == "g1"


def test_an_unknown_topic_is_said(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    skill.handle_lesson(Message("x", {"utterance": "teach me knitting", "topic": "knitting"}))
    assert "capitals" in skill.said[-1]


def test_panel_lists_learners(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    got = []
    skill.bus.on("ovos.teacher.capitals.learners.response", lambda m: got.append(m.data))
    skill.handle_panel_learners(Message("ovos.teacher.capitals.learners"))
    assert got and got[0]["items"][0]["grade"] == "grade 5"


def test_the_board_is_shown_while_it_is_said(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    shown = []
    monkeypatch.setattr(skill, "show_board", lambda board: shown.append(board))
    answers(skill, monkeypatch, ["Paris"] * 30)
    skill.handle_lesson(Message("x", {"utterance": "teach me capitals", "topic": "capitals"}))
    assert shown and all(b is None or "lines" in b for b in shown)
    assert len(shown) == len(skill.said)          # one board for every line said or asked


def test_explain_from_the_start(skill, monkeypatch):
    set_lang(skill, monkeypatch, "da-DK")
    skill.progress.add("emil", "g5")
    runs = []
    monkeypatch.setattr(skill, "run", lambda session: runs.append(session))
    skill.handle_explain(Message("x", {"utterance": "forklar mig hovedstæder fra start", "topic": "hovedstæder"}))
    assert runs[0].mode == "explain" and runs[0].level == "nordic"
    skill.handle_explain(Message("x", {"utterance": "forklar mig hovedstæder igen", "topic": "hovedstæder"}))
    assert runs[1].level == "europe"


def test_a_group_word_picks_by_grade_or_asks(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    from examples.capitals.engine import Capitals

    class Rivers(Capitals):
        id = "rivers"
        grade_from, grade_to = "g5", "g9"
    skill.engines["rivers"] = Rivers()
    skill.engines["rivers"].levels = skill.engines["capitals"].levels
    skill.topic_groups = {"europe": ["capitals", "rivers"]}
    monkeypatch.setattr(skill, "voc_list", lambda name, *a, **k: {
        "group_europe": ["europe"], "topic_capitals": ["capitals"], "topic_rivers": ["rivers"]}.get(name, []))
    young = skill.progress.add("ida", "g3")
    assert skill.engine_for("teach me europe", young) == "capitals"      # only one fits her grade
    older = skill.progress.add("emil", "g5")
    asked = []
    monkeypatch.setattr(skill, "get_response", lambda dialog=None, *a, **k: asked.append(dialog) or "rivers please")
    monkeypatch.setattr(skill, "_teacher", lambda lang=None: type("T", (), {"renderer": type("R", (), {"line": lambda self, k, d=None: k})()})())
    assert skill.engine_for("teach me europe", older) == "rivers" and asked == ["which_europe"]


def test_what_is_said_in_a_lesson_reaches_it_through_converse(skill, monkeypatch):
    """Late, early or with the wake word: during a lesson the teacher hears it."""
    import threading
    set_lang(skill, monkeypatch, "da-DK")
    skill.progress.add("emil", "g5")
    skill.settings["answer_seconds"] = 5
    monkeypatch.setattr(skill, "activate", lambda *a, **k: None)
    asked = threading.Event()
    spoken = []

    def speak(text, expect_response=False, wait=False, **k):
        spoken.append((text, expect_response))
        if expect_response:
            asked.set()
    monkeypatch.setattr(skill, "say", speak)
    msg = lambda text: Message("converse", {"utterances": [text]})
    assert not skill.can_converse(msg("Oslo"))               # no lesson: not ours

    def learner():
        for _ in range(12):
            if not asked.wait(5):
                return
            asked.clear()
            assert skill.can_converse(msg("Paris"))
            skill.converse(msg("stop"))
    threading.Thread(target=learner, daemon=True).start()
    skill.handle_lesson(Message("x", {"utterance": "lær mig hovedstæder", "topic": "hovedstæder"}))
    assert skill._session is None and any(e for _, e in spoken)
    assert not skill.can_converse(msg("Oslo"))


def test_a_slow_answer_is_waited_for_listening_on(skill, monkeypatch):
    """Children think at their own pace: while waiting, the teacher keeps the
    listener listening (ovos-patient-listening), and a late answer still counts."""
    import threading
    kept = []
    monkeypatch.setattr(skill, "keep_listening", lambda: kept.append(1))
    skill.settings["answer_seconds"] = 20
    skill.settings["listen_every"] = 3
    skill._session = object()
    threading.Timer(7, lambda: skill._heard.put("Oslo")).start()
    assert skill.wait_for_answer() == "Oslo"
    assert len(kept) == 2                                     # after 3 and 6 seconds
    skill._session = None


def test_silence_is_met_kindly_before_a_pause(tmp_path):
    from helpers import make_teacher
    from ovos_teacher_core.lesson import Lesson
    t = make_teacher(tmp_path)
    lesson = Lesson(t, t.progress.add("sofie", "g3"), next(iter(t.engines)))
    turn = lesson.start()
    said = []
    for _ in range(40):
        said += turn.lines
        if lesson.done or turn.expect and "Er du der stadig" in " ".join(turn.lines):
            break
        turn = lesson.respond(None if turn.expect else None)
    text = " ".join(said)
    assert "god tid" in text or "Tænk dig bare godt om" in text


def test_a_lesson_asks_for_hybrid_listening_and_puts_it_back(skill, monkeypatch):
    """OVOS' own way to hear a late answer without the wake word: the
    listener's hybrid mode (ovos-dinkum-listener), kept open by staying active."""
    sent = []
    skill.bus.on("recognizer_loop:state.get",
                 lambda m: skill.bus.emit(m.reply("recognizer_loop:state", {"mode": "wakeword"})))
    skill.bus.on("recognizer_loop:state.set", lambda m: sent.append(m.data["mode"]))
    assert skill.listen_on() is True and sent == ["hybrid"]
    skill.listen_as_before()
    assert sent == ["hybrid", "wakeword"]


def test_without_listening_modes_the_microphone_is_opened_again(skill):
    opened = []
    skill.bus.on("mycroft.mic.listen", lambda m: opened.append(1))
    assert skill.listen_on() is False                        # nobody answers recognizer_loop:state.get
    skill.settings["answer_seconds"] = 3.5
    skill.settings["listen_every"] = 3
    skill._session = object()
    assert skill.wait_for_answer() is None and opened == [1]
    skill._session = None
    skill.listen_as_before()


def test_progress_is_summed_up_said_shown_and_downloaded_as_a_pdf(skill, monkeypatch):
    import base64
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    answers(skill, monkeypatch, ["Oslo"] * 30)
    skill.handle_lesson(Message("x", {"utterance": "teach me capitals", "topic": "capitals"}))
    shown = []
    monkeypatch.setattr(skill, "_show_svg", lambda svg: shown.append(svg))
    skill.said = []
    skill.handle_progress(Message("x", {}))
    assert shown and "<svg" in shown[0] and "Emil" in shown[0]
    assert skill.said and "Emil" in skill.said[0] and "problems" in skill.said[0]
    got = []
    skill.bus.on("ovos.teacher.capitals.report.response", lambda m: got.append(m.data))
    skill.handle_panel_report(Message("ovos.teacher.capitals.report", {"name": "Emil"}))
    pdf = base64.b64decode(got[0]["pdf"])
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF") and "Emil" in got[0]["file"]
    got.clear()
    skill.progress.add("ida", "g2")
    skill.handle_panel_report(Message("ovos.teacher.capitals.report", {}))      # everyone
    assert base64.b64decode(got[0]["pdf"]).count(b"/Type /Page ") == 2


def test_homework_help_asks_for_the_problem_and_explains_a_word(skill, monkeypatch):
    from ovos_teacher_core.lesson import Concept, Homework
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    ran = []
    monkeypatch.setattr(skill, "run", lambda session: ran.append(session))
    p = skill.engines["capitals"].generate("nordic", 3)
    monkeypatch.setattr(skill, "homework_problem", lambda text: ("capitals", p) if "norway" in text.lower() else None)
    monkeypatch.setattr(skill, "concept", lambda text: ("capital", "capitals") if "capital" in text.lower() else None)
    # "help me with my homework": asked what the problem is – once more if it isn't understood
    answers(skill, monkeypatch, ["something else", "the capital of Norway"])
    skill.handle_homework_help(Message("x", {"utterance": "help me with my homework"}))
    assert isinstance(ran[-1], Homework) and ran[-1].p is p
    assert sum(1 for line in skill.said if line) >= 2
    # a word: explained, with the level the learner is at for its example
    skill.handle_concept(Message("x", {"utterance": "what is a capital", "concept": "capital"}))
    assert isinstance(ran[-1], Concept) and ran[-1].concept == "capital" and ran[-1].level
    # nothing understood, twice: said kindly
    answers(skill, monkeypatch, ["hmm", "dunno"])
    skill.said = []
    skill.handle_homework_help(Message("x", {"utterance": "help me with my homework"}))
    assert len(ran) == 2 and skill.said[-1]


def test_questions_asked_of_the_assistant_are_answered_by_the_teacher(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    p = skill.engines["capitals"].generate("nordic", 3)
    monkeypatch.setattr(skill, "homework_problem", lambda text: ("capitals", p) if "norway" in text.lower() else None)
    monkeypatch.setattr(skill, "concept", lambda text: ("capital", "capitals") if "capital" in text.lower() else None)
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "what is a capital"}))
    answer = [g for g in got if "answer" in g][-1]
    assert answer["conf"] >= 0.85 and answer["answer"].startswith("A capital is")
    got.clear()
    skill.handle_question_query(Message("question:query", {"phrase": "what is the weather"}))
    assert got[-1].get("searching") is False and "answer" not in got[-1]
    # chosen: said, and an offer to show how – "yes" goes on to the help
    ran = []
    monkeypatch.setattr(skill, "_help", lambda said: ran.append(said) or True)
    monkeypatch.setattr(skill, "ask_yesno", lambda prompt, *a, **k: "yes")
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id,
                                                              "callback_data": {**answer["callback_data"]}}))
    assert ran == [["what is a capital"]]
    # switched off in the control panel: no answers
    skill.settings["answer_questions"] = False
    try:
        assert skill.quick_answer("what is a capital") is None
    finally:
        skill.settings["answer_questions"] = True


def test_say_sends_each_language_as_its_own_speak_message(tmp_path, monkeypatch):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    set_lang(s, monkeypatch, "da-DK")
    spoken, hints = [], []
    s.bus.on("speak", lambda m: spoken.append(m.data))
    s.bus.on("ovos.teacher.expect_answer", lambda m: hints.append(m.data))
    s.say("Hund hedder <lang=en-US>dog</lang> på engelsk.", wait=False)
    assert [(d["utterance"], d["lang"]) for d in spoken] == [("Hund hedder", "da-DK"), ("dog", "en-US"),
                                                            ("på engelsk.", "da-DK")]
    assert not any(d["expect_response"] for d in spoken) and not hints
    spoken.clear()
    s.say(["Hvad hedder", ("Hund", "de-DE"), "på dansk?"], expect_response=True, wait=False,
          answer_lang="en-US", answer_mode="text")
    assert spoken[-1]["expect_response"] and spoken[-1]["request_lang"] == "en-US"
    assert spoken[-1]["answer_mode"] == "text" and "request_lang" not in spoken[0]
    assert hints == [{"skill_id": s.skill_id, "request_lang": "en-US", "answer_mode": "text"}]
    # the teacher's own language and plain speech: no hint at all
    spoken.clear()
    s.say("Hvad er 2 plus 2?", expect_response=True, wait=False, answer_lang="da-DK", answer_mode="speech")
    assert "request_lang" not in spoken[-1] and "answer_mode" not in spoken[-1] and len(hints) == 1


def test_ask_outside_a_lesson_hints_the_answer_language(tmp_path, monkeypatch):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    set_lang(s, monkeypatch, "da-DK")
    said, hints = [], []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(s, "get_response", lambda *a, **k: "dog")
    s.bus.on("ovos.teacher.expect_answer", lambda m: hints.append(m.data))
    assert s.ask("Hvad hedder hund på engelsk?", answer_lang="en-US", answer_mode="either") == "dog"
    assert hints[-1]["request_lang"] == "en-US" and hints[-1]["answer_mode"] == "either"


def test_a_teacher_can_answer_its_own_questions_with_an_offer(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    monkeypatch.setattr(skill, "answer_question", lambda text: {"answer": "Dog is <lang=de-DE>Hund</lang>.",
                                                                 "conf": 0.95, "offer": "qa_offer_example",
                                                                 "word": "dog"} if "dog" in text else None)
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "what is dog in german"}))
    answer = [g for g in got if "answer" in g][-1]
    assert answer["conf"] == 0.95 and answer["callback_data"]["kind"] == "own"
    after = []
    monkeypatch.setattr(skill, "after_answer", lambda data: after.append(data["word"]))
    monkeypatch.setattr(skill, "ask_yesno", lambda prompt, *a, **k: "yes")
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id,
                                                              "callback_data": answer["callback_data"]}))
    assert skill.said[-1] == "Dog is <lang=de-DE>Hund</lang>." and after == ["dog"]


def test_after_answer_knows_the_question(skill, monkeypatch):
    # the AI Teacher opens x-ray on the question, and by then "yes" is the newest sentence
    set_lang(skill, monkeypatch, "en-US")
    after = []
    monkeypatch.setattr(skill, "after_answer", after.append)
    monkeypatch.setattr(skill, "ask_yesno", lambda prompt, *a, **k: "yes")
    msg = Message("question:action", {"skill_id": skill.skill_id, "phrase": "what is dog in german",
                                      "callback_data": {"answer": "Hund.", "offer": "qa_offer_example"}},
                  {"utterance_id": "u-17", "session": {"session_id": "kitchen"}})
    skill.handle_question_action(msg)
    assert after[0]["utterance_id"] == "u-17" and after[0]["session_id"] == "kitchen"
    assert after[0]["utterance"] == "what is dog in german"


def test_a_topic_that_needs_a_screen_is_not_taught_without_one(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    eng = skill.engines["capitals"]
    monkeypatch.setattr(type(eng), "voice_fit", "screen")
    skill.settings["show_board"] = False
    try:
        assert not skill.can_teach("capitals")
        skill.handle_lesson(Message("x", {"utterance": "teach me capitals", "topic": "capitals"}))
        assert "needs a screen" in skill.said[-1]
    finally:
        skill.settings["show_board"] = True


def test_a_teacher_switches_off_the_skills_it_takes_over(skill, monkeypatch):
    sent = []
    skill.bus.on("skillmanager.deactivate", lambda m: sent.append(("off", m.data["skill"])))
    skill.bus.on("skillmanager.activate", lambda m: sent.append(("on", m.data["skill"])))
    monkeypatch.setattr(type(skill), "REPLACES", ("ovos-skill-calculator.test",))
    skill.replace_skills()
    assert sent == [("off", "ovos-skill-calculator.test")]
    skill.settings["replace_skills"] = False
    skill.replace_skills()
    assert sent[-1] == ("on", "ovos-skill-calculator.test")
    skill.settings["replace_skills"] = True


def test_a_live_step_lets_the_next_sentence_through(skill, monkeypatch):
    # AI Teacher: "say something to me" – the real pipeline handles it, and the
    # lesson goes on with what happened (emkay.xray.turn)
    import threading
    from ovos_teacher_core.lesson import Session
    set_lang(skill, monkeypatch, "en-US")
    seen = []

    class Show(Session):
        def _run(self):
            got = yield from self.live("Say something to me.", until=["emkay.xray.turn"], timeout=5)
            seen.append(got)
            self.say("lesson_paused")

    def child():
        while skill._passing is None:
            time.sleep(0.01)
        passed = skill.converse(Message("x", {"utterances": ["what time is it"]}))
        seen.append(passed)
        skill.bus.emit(Message("emkay.xray.turn", {"skill": "date-time", "intent": "what_time"}))

    threading.Thread(target=child, daemon=True).start()
    skill.run(Show(skill._teacher()))
    assert seen[0] is False                  # converse let it go to the pipeline
    assert seen[1] == {"event": "emkay.xray.turn", "utterance": "what time is it",
                       "data": {"skill": "date-time", "intent": "what_time"}}
    assert skill.said[0] == "Say something to me." and skill._passing is None


def test_a_live_step_goes_on_after_the_timeout(skill, monkeypatch):
    from ovos_teacher_core.lesson import Session
    set_lang(skill, monkeypatch, "en-US")
    seen = []

    class Show(Session):
        def _run(self):
            seen.append((yield from self.live("Say something.", until=["nothing.comes"], timeout=0.2)))

    skill.run(Show(skill._teacher()))
    assert seen == [None]


def test_the_staff_room_gets_this_teacher_and_the_others(skill, monkeypatch):
    import base64
    set_lang(skill, monkeypatch, "en-US")
    answers(skill, monkeypatch, ["my name is Sofie", "I'm in grade 3"] + ["Oslo"] * 20)
    skill.handle_lesson(Message("x", {"utterance": "teach me capitals", "topic": "capitals"}))
    sofie = skill.progress.learner("sofie")
    assert sofie["sections"]["capitals"]["topics"][0]["title"]      # left after the lesson
    # Code Teacher in Emkay Blocks hands its part over on the bus
    skill.handle_progress_handed(Message("ovos.teacher.progress", {"learner": "Sofie", "section": {
        "teacher": "code", "title": "Programming", "topics": [{"title": "Loops", "step": 1, "steps": 3}]}}))
    assert set(sofie["sections"]) == {"capitals", "code"}
    got = []
    skill.bus.on("ovos.teacher.capitals.staffroom.response", lambda m: got.append(m.data))
    skill.handle_panel_staffroom(Message("ovos.teacher.capitals.staffroom", {"name": "Sofie"}))
    assert got and base64.b64decode(got[0]["pdf"]).startswith(b"%PDF") and got[0]["file"] == "staffroom-Sofie"


def test_a_learner_can_be_an_adult(skill, monkeypatch):
    set_lang(skill, monkeypatch, "da-DK")
    assert skill.grade_in("jeg er voksen") == "a"
    assert skill.grade_in("jeg er 40 år") == "a"
    set_lang(skill, monkeypatch, "en-US")
    assert skill.grade_in("I'm an adult") == "a"
