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
