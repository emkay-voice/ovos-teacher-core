"""A teacher that mostly answers (#54, #58), the device's place (#55), times and
dates said the language's way (#56), a picture beside the text (#57), and hooks
around a talk and a repeating screen (#59)."""
import datetime as dt
import os

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core.answer import Answer
from ovos_teacher_core.board import svg
from ovos_teacher_core.place import is_ovos_default, place_of
from ovos_teacher_core.speech import FullDate, Renderer

COPENHAGEN = {"city": {"name": "København", "state": {"code": "84", "country": {"code": "DK"}}},
              "coordinate": {"latitude": 55.68, "longitude": 12.57},
              "timezone": {"code": "Europe/Copenhagen", "offset": 3600000}}
LAWRENCE = {"city": {"name": "Lawrence", "state": {"code": "KS", "country": {"code": "US"}}},
            "coordinate": {"latitude": 38.97, "longitude": -95.23}}


# ---- times, dates and durations (#56) ----------------------------------------
@pytest.mark.parametrize("lang, value, said, written", [
    ("da-DK", dt.datetime(2026, 12, 10, 15, 35), "15 35", "15.35"),
    ("en-US", dt.datetime(2026, 12, 10, 15, 35), "3:35 PM", "3:35 PM"),
    ("da-DK", dt.date(2026, 12, 10), "i dag", "i dag"),
    ("da-DK", dt.date(2026, 12, 11), "i morgen", "i morgen"),
    ("da-DK", dt.date(2026, 12, 14), "mandag", "mandag"),
    ("da-DK", dt.date(2026, 12, 24), "torsdag den fireogtyvende december", "torsdag den 24. december"),
    ("en-US", FullDate(dt.date(2026, 12, 11)), "Friday, December eleventh", "Friday, December 11"),
    ("da-DK", dt.timedelta(hours=7, minutes=10), "7 timer og 10 minutter", "7 timer og 10 minutter"),
])
def test_times_dates_and_durations_in_the_languages_way(lang, value, said, written):
    r = Renderer(lang, [])
    r.clock = lambda: dt.date(2026, 12, 10)
    assert r.fill("{x}", {"x": value}) == said
    assert r.fill("{x}", {"x": value}, written=True) == written


# ---- the place (#55) -----------------------------------------------------------
def test_the_place_and_nobody_chose_this_place():
    p = place_of(COPENHAGEN)
    assert (p.lat, p.town, p.country, p.region) == (55.68, "København", "DK", "84")
    assert p.now().utcoffset() is not None
    assert is_ovos_default(LAWRENCE) and place_of(LAWRENCE) is None
    assert place_of(None) is None and place_of({}) is None
    assert place_of({"city": {"state": {"country": {"code": "DK"}}}}, need_coordinates=True) is None


def test_the_offset_when_there_is_no_time_zone_database():
    p = place_of({**COPENHAGEN, "timezone": {"code": "Nowhere/Nothing", "offset": 3600000}})
    assert p.tz.utcoffset(None) == dt.timedelta(hours=1)


def test_place_unknown_is_said_in_every_language():
    from ovos_teacher_core.speech import CORE_LOCALE
    for lang in os.listdir(CORE_LOCALE):
        assert Renderer(lang, []).has("place_unknown"), lang


# ---- a picture or a drawing beside the text (#57) -------------------------------
def test_a_picture_beside_the_text_always_with_its_credit(tmp_path):
    pic = tmp_path / "moon.png"
    pic.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    shown = svg({"title": "The Moon", "lines": ["Full moon"],
                 "drawing": {"kind": "picture", "path": str(pic), "credit": "Picture: NASA"}})
    assert "data:image/png;base64" in shown and "Picture: NASA" in shown
    no_credit = svg({"title": "The Moon", "lines": ["Full moon"],
                     "drawing": {"kind": "picture", "path": str(pic)}})
    assert "data:image/png" not in no_credit                # no credit, no picture


def test_a_drawing_beside_and_a_drawing_on_the_whole_screen():
    moon = '<svg xmlns="http://www.w3.org/2000/svg"><circle r="5"/></svg>'
    beside = svg({"title": "The Moon", "lines": ["Half"], "drawing": {"kind": "svg", "svg": moon}})
    assert "image/svg+xml" in beside and "Half" in beside
    full = svg({"title": "x", "lines": ["not shown"], "drawing": {"kind": "full", "svg": moon}})
    assert "image/svg+xml" in full and "not shown" not in full


# ---- answers (#54, #58) and hooks (#59) ------------------------------------------
@pytest.fixture
def skill(tmp_path, monkeypatch):
    from examples.capitals import CapitalsTeacherSkill

    class Answering(CapitalsTeacherSkill):
        def sky(self):
            a = Answer("Tonight", "København", {"kind": "svg", "svg": "<svg/>"})
            a.add(("The Moon is full.", "Full moon")).add(("Mars is in the east.", "Mars: east"))
            a.offer, a.then = "qa_offer_lesson", "map"
            a.offer_data = {"topic": "the star map"}
            return a

        def answer_question(self, utterance):
            return self.sky() if "sky" in utterance else None

        def then_map(self, data):
            self.followed.append(data.get("then"))

    s = Answering(bus=FakeBus(), skill_id="answering.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.said, s.boards, s.followed = [], [], []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(s, "show_board", lambda b: s.boards.append(b))
    monkeypatch.setattr(type(s), "lang", property(lambda self: "en-US"))
    monkeypatch.setattr(s, "ask_yesno", lambda *a, **k: "yes")
    return s


def test_an_answer_from_an_intent_line_by_line_with_its_board_and_follow_up(skill):
    skill.say_answer(skill.sky())
    assert skill.said == ["The Moon is full.", "Mars is in the east."]
    assert skill.boards[0]["lines"] == ["Full moon"] and skill.boards[1]["lines"] == ["Full moon", "Mars: east"]
    assert skill.boards[0]["drawing"]["kind"] == "svg"
    assert skill.followed == ["map"]
    assert skill.progress.learner() is None                    # no learner needed


def test_the_same_answer_through_common_query(skill):
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "what is in the sky"}))
    answer = [g for g in got if "answer" in g][-1]
    assert answer["answer"] == "The Moon is full. Mars is in the east."
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id,
                                                              "callback_data": answer["callback_data"]}))
    assert skill.said == ["The Moon is full.", "Mars is in the east."]
    assert skill.boards[-1]["lines"] == ["Full moon", "Mars: east"]
    assert skill.followed == ["map"]


def test_a_plain_answer_with_a_board_shows_it_while_it_is_said(skill):
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id, "callback_data": {
        "kind": "own", "answer": "It is 38.2.", "board": {"title": "Fever?", "lines": ["38.2"]}, "lesson": False}}))
    assert skill.boards[0]["title"] == "Fever?" and skill.said == ["It is 38.2."]


def test_hooks_around_a_talk(skill, monkeypatch):
    calls = []
    monkeypatch.setattr(skill, "before_talk", lambda t: calls.append(("before", t)))
    monkeypatch.setattr(skill, "after_talk", lambda t: calls.append(("after", t)))

    class Done:
        stopped = False

    def run(session):
        skill._last_session = Done()
    monkeypatch.setattr(skill, "run", run)
    learner = skill.progress.add("emil", "g5")
    skill.start_talk(learner, "capitals", questions=[])
    assert calls == [("before", "capitals"), ("after", "capitals")]


def test_a_repeating_screen_until_stop(skill, monkeypatch):
    scheduled, cancelled = [], []
    monkeypatch.setattr(skill, "schedule_repeating_event", lambda f, w, every, name=None: scheduled.append(f))
    monkeypatch.setattr(skill, "cancel_scheduled_event", lambda name: cancelled.append(name))
    n = iter(range(100))
    skill.show_repeating(lambda: {"title": "", "lines": [], "n": next(n)}, every=300, for_at_most=900)
    assert skill.boards[-1]["n"] == 0 and scheduled
    scheduled[0]()
    assert skill.boards[-1]["n"] == 1
    assert skill.stop() is True and cancelled                  # "stop" ends it
    assert skill.stop() is False


# ---- a date without the year or the weekday (#63) --------------------------------
@pytest.mark.parametrize("lang, value, said, written", [
    ("da-DK", FullDate(dt.date(2027, 4, 4), year=False, weekday=False), "fjerde april", "4. april"),
    ("en-US", FullDate(dt.date(2027, 4, 4), year=False, weekday=False), "April fourth", "April 4"),
    ("ca-ES", FullDate(dt.date(2027, 4, 4), year=False, weekday=False), "el 4 d'abril", "el 4 d'abril"),
    ("de-DE", FullDate(dt.date(2027, 5, 1), year=False, weekday=False), "1. Mai", "1. Mai"),
    ("da-DK", FullDate(dt.date(2027, 4, 4), weekday=False), "fjerde april 2027", "4. april 2027"),
    ("da-DK", FullDate(dt.date(2026, 12, 11), year=True), "fredag den ellevte december 2026",
     "fredag den 11. december 2026"),
    ("da-DK", FullDate(dt.date(2027, 4, 4), year=False), "søndag den fjerde april", "søndag den 4. april"),
])
def test_a_date_without_the_year_or_the_weekday(lang, value, said, written):
    r = Renderer(lang, [])
    r.clock = lambda: dt.date(2026, 12, 10)
    assert r.fill("{x}", {"x": value}) == said
    assert r.fill("{x}", {"x": value}, written=True) == written


def test_every_language_has_the_plain_date():
    from ovos_teacher_core.speech import CORE_LOCALE
    for lang in os.listdir(CORE_LOCALE):
        r = Renderer(lang, [])
        assert r.has("date_plain") and r.has("date_plain_year"), lang
        assert r.has("date_plain_said") == r.has("date_said"), lang


# ---- a lesson offered after an answer (#60) --------------------------------------
def _lessons(skill, monkeypatch):
    started = []
    monkeypatch.setattr(skill, "_learner", lambda *a, **k: {"name": "Sofie", "grade": "g3"})
    monkeypatch.setattr(skill, "run", lambda session: started.append(session.engine.id))
    return started


def test_an_answer_naming_a_lesson_offers_it(skill, monkeypatch):
    started = _lessons(skill, monkeypatch)
    a = Answer("Capitals").add("Paris is the capital of France.")
    a.lesson = "capitals"
    skill.say_answer(a)
    assert started == ["capitals"]


def test_the_lesson_offer_through_common_query(skill, monkeypatch):
    started = _lessons(skill, monkeypatch)

    def capitals(utterance):
        a = Answer("Capitals").add("Paris is the capital of France.")
        a.lesson = "capitals"
        return a
    monkeypatch.setattr(skill, "answer_question", capitals)
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "capital of france"}))
    data = [g for g in got if "answer" in g][-1]["callback_data"]
    assert data["offer"] == "qa_offer_lesson" and data["then"] == "lesson"
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id, "callback_data": data}))
    assert started == ["capitals"]


def test_an_offer_of_its_own_wins_over_the_lesson(skill, monkeypatch):
    started = _lessons(skill, monkeypatch)
    a = skill.sky()
    a.lesson = "capitals"
    skill.say_answer(a)
    assert skill.followed == ["map"] and started == []


# ---- a drawing per line (#61) ----------------------------------------------------
def test_a_line_can_have_its_own_drawing(skill):
    a = Answer("Who to call", drawing={"kind": "svg", "svg": "<svg/>"})
    a.add(("Your doctor.", "Doctor")).add(("Call 1 1 2.", "112"), drawing={"kind": "number", "number": "112"})
    skill.say_answer(a)
    assert skill.boards[0]["drawing"]["kind"] == "svg" and skill.boards[1]["drawing"]["number"] == "112"
    back = Answer.from_data(a.to_data())
    assert back.board(1)["drawing"]["number"] == "112" and back.board(0)["drawing"]["kind"] == "svg"


# ---- the concept explained is remembered (#62) -----------------------------------
def test_an_answer_about_a_concept_is_what_simpler_is_about(skill, monkeypatch):
    def voltage(utterance):
        a = Answer("Voltage").add("Voltage pushes the current.")
        a.concept, a.level = "voltage", "simple"
        return a
    monkeypatch.setattr(skill, "answer_question", voltage)
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "what is voltage"}))
    assert skill._explained is None                            # only when our answer is chosen
    data = [g for g in got if "answer" in g][-1]["callback_data"]
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id, "callback_data": data}))
    assert skill._explained == ("voltage", "simple")


# ---- calm mode in answers (#64) --------------------------------------------------
def test_answers_are_calm_for_a_calm_learner(skill):
    assert skill._teacher().renderer.calm is False             # nobody: not calm
    sofie = skill.progress.add("Sofie", "g3")
    skill.progress.set_calm(sofie, True)
    skill.progress.save()
    assert skill._teacher().renderer.calm is True


# ---- shared words for questions (#70) --------------------------------------------
@pytest.mark.parametrize("lang, utterance, kind", [
    ("en-US", "what is a waltz", "what"),
    ("en-US", "how many beats are in a bar", "how_much"),
    ("en-US", "how do you dance a polka", "how"),
    ("en-US", "why do we need protein", "why"),
    ("en-US", "tell me about the tango", "tell"),
    ("da-DK", "hvad er en vals", "what"),
    ("da-DK", "hvor mange slag er der", "how_much"),
    ("da-DK", "fortæl mig om tango", "tell"),
    ("de-DE", "warum tanzt man", "why"),
])
def test_shared_question_words(skill, monkeypatch, lang, utterance, kind):
    monkeypatch.setattr(type(skill), "lang", property(lambda self: lang))
    assert skill.question_kind(utterance) == kind
    assert skill.asks(utterance, kind)
    assert not skill.asks("Oslo", kind)


def test_every_language_has_the_question_words():
    from ovos_teacher_core.speech import CORE_LOCALE
    for lang in os.listdir(CORE_LOCALE):
        for kind in ("what", "how", "how_much", "why", "tell"):
            assert os.path.isfile(os.path.join(CORE_LOCALE, lang, f"question_{kind}.voc")), (lang, kind)
