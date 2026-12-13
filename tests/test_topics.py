"""A teacher with topics but no engines (#68) – the dance teacher's way."""
import os
import warnings

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core import catalog
from ovos_teacher_core.engine import Topic


@pytest.fixture
def dance(tmp_path, monkeypatch):
    from examples.capitals import CapitalsTeacherSkill

    from conftest import EXAMPLE

    class Dance(CapitalsTeacherSkill):
        teacher_id = "dance"

        def make_engines(self):
            return []

        def make_topics(self):
            return [Topic("capitals", "g1", "a"), Topic("waltz", "g3", "a")]

        def handle_lesson(self, message):
            self.lessons.append(message.data.get("topic"))

    s = Dance(bus=FakeBus(), skill_id="dance.test")
    s.lessons = []
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.res_dir = EXAMPLE                    # the capitals example's locale
    s.initialize()
    s.said = []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(type(s), "lang", property(lambda self: "en-US"))
    s.gui = None
    return s


def test_topics_are_announced_with_their_grades(dance, monkeypatch):
    a = dance.announcement()
    assert "capitals" in a["langs"]["en-US"]["topics"]
    assert a["grades"] == {"capitals": ["g1", "a"], "waltz": ["g3", "a"]}
    monkeypatch.setattr(dance, "voc_list", lambda name, lang=None: {"topic_waltz": ["waltz"]}.get(name, []))
    assert dance.topic_in("teach me the waltz") == "waltz"


def test_nothing_that_needs_an_engine_breaks(dance):
    learner = dance.progress.add("ida", "g2")
    assert dance.can_teach("capitals") and not dance.can_teach("tango")
    assert dance.choose(learner) == ("capitals", None, "lesson")     # the one in her grade
    dance.handle_progress(Message("x", {}))
    dance.handle_demo(Message("x", {"utterance": "show me all the examples"}))
    dance.handle_quick(Message("x", {"utterance": "practise capitals", "topic": "capitals"}))
    assert dance.lessons == ["capitals"]                              # quick practice: its own lesson
    dance.handle_quiz(Message("x", {"utterance": "quiz"}))
    dance.handle_teacher_request(Message("x", {"mode": "school", "plan": ["dance"], "step": 0}))
    assert dance.lessons[-1] == ""                                    # school time: its own lesson



def test_an_answer_about_a_topic_offers_its_own_lesson(dance):
    """#71: "shall we practise it?" for a topic with no engine, and "yes" goes
    to the teacher's own handle_lesson with the topic, like school time."""
    from ovos_teacher_core.answer import Answer
    a = Answer()
    a.lesson = "waltz"
    a = dance.prepared(a)
    assert a.offer == "qa_offer_lesson" and a.then == "lesson"
    assert a.offer_data["eid"] == "waltz"
    dance.then_lesson({"offer_data": a.offer_data})
    assert dance.lessons == ["waltz"]
    dance.then_lesson({"offer_data": {"eid": "tango"}})                 # not one of its topics: nothing
    assert dance.lessons == ["waltz"]

def test_the_catalogue_finds_a_teacher_id_set_through_a_constant(tmp_path):
    d = tmp_path / "ovos-skill-dance-teacher"
    os.makedirs(d / "locale" / "en-US")
    (d / "learning.py").write_text('TEACHER_ID = "dance"\n')
    (d / "__init__.py").write_text("from . import learning\n\nclass DanceTeacherSkill:\n"
                                   "    teacher_id = learning.TEACHER_ID\n")
    (d / "locale" / "en-US" / "subject.voc").write_text("dance\ndancing\n")
    assert catalog.teacher_id_of(str(d)) == "dance"
    assert catalog.read_teacher(str(d))["teacher_id"] == "dance"


def test_a_folder_that_looks_like_a_teacher_without_a_teacher_id_warns(tmp_path):
    d = tmp_path / "ovos-skill-x-teacher"
    os.makedirs(d / "locale" / "en-US")
    (d / "__init__.py").write_text("class X:\n    pass\n")
    (d / "locale" / "en-US" / "subject.voc").write_text("x\n")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert catalog.read_teacher(str(d)) is None
    assert any("teacher_id" in str(x.message) for x in w)
