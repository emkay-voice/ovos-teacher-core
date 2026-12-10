"""Explaining at three levels (#48) and a teacher's own commands in a session (#47)."""
import json
import os

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core import explain
from ovos_teacher_core.testing import check_concepts

TEXTS = {
    "concept_voltage_simple": ["Voltage is how hard the water is pushed. A higher tank pushes harder."],
    "concept_voltage_normal": ["Voltage is the push that drives a current. It is measured in volts."],
    "concept_voltage_technical": ["Voltage is the difference in electric potential, measured in volts."],
    "concept_title_voltage": ["Voltage"],
}


def test_the_level_follows_the_grade_and_moves_one_at_a_time():
    assert explain.start_level("g2") == "simple"
    assert explain.start_level("g6") == "normal"
    assert explain.start_level("g10") == "technical" and explain.start_level("a") == "technical"
    assert explain.start_level(None) == "normal"
    assert explain.move("normal", -1) == "simple" and explain.move("simple", -1) is None
    assert explain.move("normal", 1) == "technical" and explain.move("technical", 1) is None


def test_check_concepts_wants_all_three_levels(tmp_path):
    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    texts = dict(TEXTS)
    del texts["concept_voltage_technical"]
    (d / "teacher.json").write_text(json.dumps(texts))
    assert check_concepts(str(tmp_path / "locale"), ["en-US"]) == ["en-US: concept_voltage_technical is missing"]


@pytest.fixture
def skill(tmp_path, monkeypatch):
    from examples.capitals import CapitalsTeacherSkill

    class Explaining(CapitalsTeacherSkill):
        explain_levels = True
        concept_for_engine = {"capitals": "voltage"}

    s = Explaining(bus=FakeBus(), skill_id="explaining.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.said = []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(type(s), "lang", property(lambda self: "en-US"))
    s.gui = None
    # the concept's texts, as the teacher's own
    r = s._teacher().renderer
    monkeypatch.setattr(type(r), "has", lambda self, k, _o=type(r).has: k in TEXTS or _o(self, k))
    orig = type(r).variants
    monkeypatch.setattr(type(r), "variants", lambda self, k: TEXTS.get(k) or orig(self, k))
    return s


def test_simpler_and_more_technical_on_their_own(skill):
    skill.progress.add("emil", "g6")
    skill.remember_explained("voltage", "normal")
    skill.handle_explain_simpler(Message("x", {"utterance": "explain it simpler"}))
    assert any("how hard the water is pushed" in line for line in skill.said)
    skill.said.clear()
    skill.handle_explain_simpler(Message("x", {"utterance": "explain it simpler"}))
    assert "the simplest explanation I have" in skill.said[-1]
    skill.handle_explain_technical(Message("x", {"utterance": "more technical"}))
    assert any("normal" not in line and "drives a current" in line for line in skill.said)


def test_simpler_in_the_middle_of_a_lesson_then_back_to_the_question(skill):
    """#47: the teacher's own command is used up, and the question is asked again."""
    skill.progress.add("emil", "g6")

    class Running:
        engine = skill.engines["capitals"]

        def stop(self):
            pass
    skill._session = Running()
    skill._asking = ("What is the capital of Norway?", None, None, None)
    heard = []
    skill._heard.put = heard.append
    assert skill.converse(Message("x", {"utterances": ["explain it simpler"]})) is True
    assert heard == []                                       # not given to the lesson
    assert any("how hard the water is pushed" in line for line in skill.said)
    assert skill.said[-2].startswith("So") or "back" in skill.said[-2].lower()
    assert skill.said[-1] == "What is the capital of Norway?"
    skill.converse(Message("x", {"utterances": ["Oslo"]}))
    assert heard == ["Oslo"]                                 # anything else goes to the lesson


def test_cores_own_commands_win(skill):
    class Running:
        engine = skill.engines["capitals"]

        def stop(self):
            pass
    skill._session = Running()
    asked = []
    skill.session_command = lambda u: asked.append(u) or True
    heard = []
    skill._heard.put = heard.append
    skill.converse(Message("x", {"utterances": ["stop"]}))
    assert heard == ["stop"] and asked == []


def test_a_teacher_without_explain_levels_has_no_session_command(tmp_path):
    from examples.capitals import CapitalsTeacherSkill
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="plain.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    assert s.session_command("explain it simpler") is False
