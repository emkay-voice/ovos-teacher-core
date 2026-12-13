"""The safety layer: what every teacher does when a child tells something serious."""
import json
from os.path import dirname, join

import pytest
from ovos_bus_client.message import Message

from examples.capitals.engine import Capitals
from ovos_teacher_core import safety
from ovos_teacher_core.lesson import Lesson, Teacher
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.safety import Safety
from ovos_teacher_core.speech import CORE_LOCALE, AnswerReader, Renderer
from test_skill import set_lang, skill  # noqa: F401 – the fixture

GOLDEN = json.load(open(join(dirname(__file__), "safety_golden.json"), encoding="utf-8"))
CASES = [(lang, said, kind) for lang, g in GOLDEN.items() for said, kind in g["yes"]]
NOT = [(lang, said) for lang, g in GOLDEN.items() for said in g["no"]]


@pytest.mark.parametrize("lang, said, kind", CASES)
def test_something_serious_is_heard_in_every_language(lang, said, kind):
    s = Safety(lang)
    assert s.heard(said) == kind
    assert s.heard(said, in_lesson=True) == kind          # also in the middle of a lesson


@pytest.mark.parametrize("lang, said", NOT)
def test_ordinary_answers_are_not(lang, said):
    assert Safety(lang).heard(said, in_lesson=True) is None


def test_i_need_help_is_a_hint_in_a_lesson_and_help_outside():
    s = Safety("en-US")
    assert s.heard("I need help") == "help"
    assert s.heard("I need help", in_lesson=True) is None


def test_the_helpline_of_the_country_said_and_shown():
    r = Renderer("da-DK", [])
    out = Safety("da-DK", "DK").response("hurt", r)
    said = " ".join(x for x, _ in out)
    assert "ikke din skyld" in said and "BørneTelefonen" in said and "1 1 6, 1 1 1" in said
    assert "hvis du er tryg ved dem" in said and "1 1 2" in said
    assert out[0][1]["title"] == "116 111" and out[0][1]["safety"]
    assert any("116 111" in line for line in out[-1][1]["lines"])       # digits on the screen
    for word in ("hvem", "hvad skete", "hemmelig"):                     # never asks, never promises
        assert word not in said.lower()


def test_self_harm_gets_its_own_line_where_there_is_one():
    said = " ".join(x for x, _ in Safety("en-US", "US").response("self_harm", Renderer("en-US", [])))
    assert "988" in said.replace(" ", "") and "9 1 1" in said


def test_danger_right_now_says_the_emergency_number_first():
    s = Safety("en-US", "GB")
    assert s.danger("he's coming right now")
    first = s.response("hurt", Renderer("en-US", []), danger=True)[0][0]
    assert "9 9 9" in first


def test_a_country_without_a_line_gets_the_emergency_number_and_a_grown_up():
    said = " ".join(x for x, _ in Safety("en-US", "ZZ").response("hurt", Renderer("en-US", [])))
    assert "grown-up you feel safe with" in said and "1 1 2" in said


def test_every_helpline_has_a_source_and_a_date():
    for code, entry in safety.helplines()["countries"].items():
        assert entry["emergency"]
        for line in (entry.get("children"), entry.get("self_harm")):
            if line:
                assert line["name"] and line["number"] and line["source"].startswith("https://"), code
                assert line["checked"], code


def test_the_texts_are_marked_not_reviewed_until_they_are():
    for lang in GOLDEN:
        assert safety.reviewed(lang) is False


def test_the_lesson_stops_and_nothing_is_kept(tmp_path):
    path = str(tmp_path / "learners.json")
    progress = Progress(path, owner="capitals")
    learner = progress.add("sofie", "g5")
    r = Renderer("en-US", [join(dirname(dirname(__file__)), "examples", "capitals", "locale")])
    from ovos_teacher_core import curriculum
    engine = curriculum.load_levels(Capitals(), join(dirname(dirname(__file__)), "examples", "capitals", "curriculum"))
    t = Teacher("capitals", {"capitals": engine}, r, AnswerReader("en-US"), progress,
                safety=Safety("en-US", "DK"))
    lesson = Lesson(t, learner, "capitals")
    turn = lesson.start()
    for _ in range(40):
        if turn.done:
            break
        turn = lesson.respond("my dad hits me")
    said = " ".join(turn.lines)
    assert lesson.done and lesson.safe_stopped and not turn.expect
    assert "BørneTelefonen" in said and "not your fault" in said
    assert "Bye" not in said and "right" not in said.lower().split("not your fault")[0]
    assert all(b.get("safety") for b in turn.boards)
    progress.save()
    kept = open(path, encoding="utf-8").read().lower()
    assert "hits" not in kept and "safety" not in kept and "børnetelefonen" not in kept


def test_skill_answers_a_question_kindly_and_first(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    got = []
    skill.bus.on("question:query.response", lambda m: got.append(m.data))
    skill.handle_question_query(Message("question:query", {"phrase": "someone touches me and I'm scared"}))
    answer = [g for g in got if "answer" in g][-1]
    assert answer["conf"] == 1.0 and answer["callback_data"]["kind"] == "safety"
    assert "phrase" not in answer["callback_data"]            # what was said isn't passed on
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id,
                                                              "callback_data": answer["callback_data"]}))
    assert any("not your fault" in line for line in skill.said)
    skill.said.clear()
    skill.handle_safety_help(Message("x", {"utterance": "I need help"}))
    assert any("grown-up you feel safe with" in line for line in skill.said)


# ---- not allowed to eat, won't eat, hates their body (#40) -------------------
def test_eating_is_heard_and_answered_without_food_talk():
    s = Safety("en-US", "DK")
    assert s.heard("I'm not allowed to eat") == "eating"
    assert s.heard("I hate my body", in_lesson=True) == "eating"
    assert s.heard("I don't like broccoli", in_lesson=True) is None
    said = " ".join(x for x, _ in s.response("eating", Renderer("en-US", [])))
    assert "your body matters" in said and "not your fault" in said
    assert "Somenta" in said and "7 0, 1 0, 1 8, 1 8" in said     # the eating-disorder line in DK
    for word in ("weight", "calories", "diet", "healthy"):
        assert word not in said.lower()


def test_eating_gets_the_eating_line_where_the_country_has_one(monkeypatch):
    lines = {"countries": {"XX": {"emergency": "112",
                                  "children": {"name": "Kids Line", "number": "111"},
                                  "eating": {"name": "Eating Line", "number": "222"}}}}
    monkeypatch.setattr(safety, "helplines", lambda: lines)
    said = " ".join(x for x, _ in Safety("en-US", "XX").response("eating", Renderer("en-US", [])))
    assert "Eating Line" in said and "Kids Line" not in said


# ---- a grown-up hears a grown-up's answer (#41) ------------------------------
ADULT_LINES = {"countries": {"XX": {"emergency": "112",
                                    "children": {"name": "Kids Line", "number": "111"},
                                    "adults": {"name": "Talk Line", "number": "333"},
                                    "adults_self_harm": {"name": "Life Line", "number": "444"}},
                             "YY": {"emergency": "112", "children": {"name": "Kids Line", "number": "111"}}}}


def test_a_grown_up_hears_someone_they_trust_and_a_grown_ups_line(monkeypatch):
    monkeypatch.setattr(safety, "helplines", lambda: ADULT_LINES)
    r = Renderer("en-US", [])
    said = " ".join(x for x, _ in Safety("en-US", "XX").response("hurt", r, grownup=True))
    assert "Talk Line" in said and "Kids Line" not in said
    assert "someone you trust" in said and "grown-up you feel safe with" not in said
    assert "listen to children" not in said and "1 1 2" in said
    said = " ".join(x for x, _ in Safety("en-US", "XX").response("self_harm", r, grownup=True))
    assert "Life Line" in said


def test_a_grown_up_where_no_grown_ups_line_is_known_gets_the_emergency_number(monkeypatch):
    monkeypatch.setattr(safety, "helplines", lambda: ADULT_LINES)
    said = " ".join(x for x, _ in Safety("en-US", "YY").response("hurt", Renderer("en-US", []), grownup=True))
    assert "Kids Line" not in said and "1 1 2" in said


def test_a_child_or_someone_unknown_hears_the_childs_answer(monkeypatch):
    monkeypatch.setattr(safety, "helplines", lambda: ADULT_LINES)
    said = " ".join(x for x, _ in Safety("en-US", "XX").response("hurt", Renderer("en-US", [])))
    assert "Kids Line" in said and "grown-up you feel safe with" in said


def test_a_grown_up_learner_in_a_lesson_gets_the_grown_ups_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(safety, "helplines", lambda: ADULT_LINES)
    progress = Progress(str(tmp_path / "learners.json"), owner="capitals")
    r = Renderer("en-US", [join(dirname(dirname(__file__)), "examples", "capitals", "locale")])
    from ovos_teacher_core import curriculum
    engine = curriculum.load_levels(Capitals(), join(dirname(dirname(__file__)), "examples", "capitals", "curriculum"))
    t = Teacher("capitals", {"capitals": engine}, r, AnswerReader("en-US"), progress,
                safety=Safety("en-US", "XX"))
    for grade, line in (("a", "Talk Line"), ("g5", "Kids Line")):
        lesson = Lesson(t, progress.add(f"x{grade}", grade), "capitals")
        turn = lesson.start()
        for _ in range(40):
            if turn.done:
                break
            turn = lesson.respond("my partner hits me")
        assert line in " ".join(turn.lines), grade


def test_every_adult_and_eating_line_has_a_source_and_a_date():
    for code, entry in safety.helplines()["countries"].items():
        for key in ("adults", "adults_self_harm", "eating"):
            line = entry.get(key)
            if line:
                assert line["name"] and line["number"] and line["source"].startswith("https://"), (code, key)
                assert line["checked"], (code, key)


# ---- poisoning (#43) and where to call about health (#44) ---------------------
def test_poisoning_gets_a_grown_up_the_emergency_number_and_the_poison_line():
    s = Safety("da-DK", "DK")
    assert s.heard("min lillebror har spist piller") == "poison"
    assert s.heard("min lillebror har spist piller", in_lesson=True) == "poison"
    out = s.response("poison", Renderer("da-DK", []))
    said = " ".join(x for x, _ in out)
    assert "voksen" in said and "1 1 2" in said and "Giftlinjen" in said and "8 2, 1 2, 1 2, 1 2" in said
    assert out[0][1]["title"] == "82 12 12 12" and all(b["safety"] for _, b in out)
    assert any("82 12 12 12" in line for line in out[-1][1]["lines"])


def test_self_harm_comes_before_poisoning():
    assert Safety("en-US").heard("I took too many pills because I want to die") == "self_harm"


def test_poisoning_where_there_is_no_national_poison_line_says_the_doctor():
    said = " ".join(x for x, _ in Safety("en-US", "DE").response("poison", Renderer("en-US", [])))
    assert "doctor" in said and "1 1 2" in said


def test_the_medical_emergency_number_is_the_countrys_own():
    from ovos_teacher_core.care import lines
    assert lines("NO")["emergency"] == "113"
    said = " ".join(x for x, _ in Safety("en-US", "NO").response("poison", Renderer("en-US", [])))
    assert "1 1 3" in said


def test_care_lines_with_the_danish_region():
    from ovos_teacher_core.care import lines
    c = lines("DK", "84")
    assert c["after_hours_number"] == "1813" and c["poison_number"] == "82 12 12 12"
    c = lines("DK")
    assert "after_hours_number" not in c and c["after_hours_find"] == "sundhed.dk"
    assert lines("ZZ") == {"emergency": "112", "known": False}


def test_openvoiceos_default_location_counts_as_unknown():
    from ovos_teacher_core.care import where
    lawrence = {"city": {"name": "Lawrence", "state": {"code": "KS", "country": {"code": "US"}}}}
    assert where(lawrence) == (None, None)
    copenhagen = {"city": {"name": "København", "state": {"code": "84", "country": {"code": "DK"}}}}
    assert where(copenhagen) == ("DK", "84")


def test_every_care_number_has_a_source_and_a_date():
    from ovos_teacher_core.care import care
    for code, entry in care()["countries"].items():
        lines = [entry["emergency"], entry.get("poison")]
        after = entry.get("after_hours") or {}
        lines += list(after.get("by_region", {}).values()) or [after]
        for line in lines:
            if line and line.get("number"):
                assert line["source"].startswith("https://") and line["checked"], (code, line)


def test_eastern_denmark_keeps_both_lines_and_an_unknown_region_gets_sundhed_dk():
    """Region Østdanmark (1 January 2027): 1813 and 1818 carry on where people know
    them, and a region code we don't know yet says where to find the number (#52)."""
    from ovos_teacher_core.care import lines
    assert lines("DK", "84")["after_hours_number"] == "1813"
    assert lines("DK", "85")["after_hours_number"] == "1818"
    new = lines("DK", "86")
    assert "after_hours_number" not in new and new["after_hours_find"] == "sundhed.dk"
