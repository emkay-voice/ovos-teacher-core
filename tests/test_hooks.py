"""Working after a right answer, a hint that knows the answer, topics-only
progress, and grades said as ordinals."""
import json
import os
from os.path import dirname, join

import pytest

from examples.capitals.engine import Capitals
from ovos_teacher_core import curriculum, report
from ovos_teacher_core.engine import CHOICE, Engine, Level, Problem, Step
from ovos_teacher_core.grades import school_year_in
from ovos_teacher_core.lesson import Lesson, Quiz, Session, Teacher
from ovos_teacher_core.progress import Progress, TopicsProgress
from ovos_teacher_core.speech import AnswerReader, Renderer
from test_skill import set_lang, skill  # noqa: F401 – the fixture

EXAMPLE = join(dirname(dirname(__file__)), "examples", "capitals")


class Festivals(Engine):
    id = "festivals"
    levels = [Level("l1", "g3", {})]
    explain_after_right = True

    def make(self, params, rng):
        return Problem("which", {}, "christmas", kind=CHOICE, choices=["christmas", "easter", "eid", "diwali"],
                       steps=[Step("common", {}), Step("different", {})],
                       hints=[Step("hint_not_it"), Step("hint_not_it")])


@pytest.fixture
def words(tmp_path):
    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    for name, text in {"q_which.dialog": "Which festival has a tree?",
                       "step_common.dialog": "Many festivals have lights.",
                       "step_different.dialog": "Christmas has a tree.",
                       "topic_festivals.dialog": "festivals"}.items():
        (d / name).write_text(text + "\n")
    return str(tmp_path / "locale")


def session(words, tmp_path, progress=None, engine=None):
    engine = engine or Festivals()
    progress = progress or Progress(str(tmp_path / "l.json"), owner="religion")
    t = Teacher("religion", {engine.id: engine}, Renderer("en-US", [words]),
                AnswerReader("en-US", lambda u, p, l: u.strip().lower(), [words]), progress, practice_count=2)
    return t, progress


def play(s, answer):
    turns = [s.start()]
    for _ in range(60):
        if turns[-1].done:
            break
        turns.append(s.respond(answer(s)))
    return [line for t in turns for line in t.lines]


def test_the_working_is_said_after_a_right_answer_when_asked_for(words, tmp_path):
    t, progress = session(words, tmp_path)
    ln = progress.add("ida", "g3")
    said = play(Lesson(t, ln, "festivals", mode="quick", count=1), lambda s: "christmas")
    i = max(i for i, x in enumerate(said) if "christmas" in x.lower() and "tree" not in x)
    assert "Many festivals have lights." in said[i:] and "Christmas has a tree." in said[i:]
    # and in the quiz
    said = play(Quiz(t, [ln], "festivals", rounds=1), lambda s: "christmas")
    assert "Many festivals have lights." in said


def test_nothing_changes_for_teachers_that_dont_ask(words, tmp_path):
    e = Festivals()
    e.explain_after_right = False
    t, progress = session(words, tmp_path, engine=e)
    said = play(Lesson(t, progress.add("ida", "g3"), "festivals", mode="quick", count=1), lambda s: "christmas")
    assert "Many festivals have lights." not in said


def test_a_hint_never_takes_away_the_choice_just_said(words, tmp_path):
    t, _ = session(words, tmp_path)
    s = Session(t, seed=3)
    p = Festivals().generate("l1", 1)
    for seed in range(30):
        s.rng.seed(seed)
        taken = set()
        first = s.hint_for(Festivals(), p, 0, given="easter", taken=taken)
        second = s.hint_for(Festivals(), p, 1, given="eid", taken=taken)
        assert first.data["not_it"] in ("eid", "diwali")
        assert second.data["not_it"] not in ("eid", "christmas", first.data["not_it"])
    assert Renderer("en-US", []).line("hint_not_it", {"not_it": "Easter"}) == "It isn't Easter."


def test_an_engine_can_make_its_own_hint(words, tmp_path):
    class Own(Festivals):
        max_hints = 2

        def hint(self, problem, given, n):
            return Step("hint_not_it", {"not_it": f"not {given} {n}"})
    t, _ = session(words, tmp_path, engine=Own())
    step = Session(t).hint_for(Own(), Own().generate("l1", 1), 1, given="eid")
    assert step.data["not_it"] == "not eid 1"


def test_topics_only_keeps_nothing_but_that_it_was_gone_through(words, tmp_path):
    progress = TopicsProgress(str(tmp_path / "l.json"), owner="religion")
    t, _ = session(words, tmp_path, progress=progress)
    ln = progress.add("ida", "g3")
    ls = Lesson(t, ln, "festivals", count=2)
    play(ls, lambda s: "easter")                  # wrong on purpose: never kept
    progress.save()
    kept = json.load(open(progress.path))["learners"]["ida"]["teachers"]["religion"]
    assert list(kept) == ["festivals"] and list(kept["festivals"]) == ["covered_at"]
    assert progress.tried(ln, "religion", "festivals") > 0       # the levels moved, in memory
    sec = report.section(report.summary(ln, "religion", t.engines), t.renderer, "religion", "Religion", ln)
    assert sec["covered"] == ["festivals"] and sec["topics"] == [] and sec["mistakes"] == []


def test_a_teacher_makes_its_own_progress(skill):
    assert type(skill.progress) is Progress
    assert skill.make_progress(skill.progress.path, "x").owner == "x"


@pytest.mark.parametrize("lang, said, year", [
    ("da-DK", "første klasse", 1), ("da-DK", "jeg går i anden klasse", 2), ("da-DK", "tiende", 10),
    ("en-US", "first grade", 1), ("en-US", "I'm in fourth grade", 4), ("de-DE", "erste Klasse", 1),
    ("de-DE", "ich bin in der dritten Klasse", 3), ("sv-SE", "andra klass", 2), ("nb-NO", "sjuende trinn", 7),
    ("es-ES", "cuarto de la ESO", 10), ("es-ES", "segundo de primaria", 2), ("it-IT", "terza media", 8),
    ("it-IT", "prima elementare", 1), ("pt-BR", "primeiro ano do ensino médio", 10),
    ("pt-PT", "quinto ano", 5), ("nl-NL", "derde groep", 1), ("ca-ES", "tercer de primària", 3),
    ("en-US", "seven", None),
])
def test_a_school_year_said_as_an_ordinal(lang, said, year):
    assert school_year_in(said, lang) == year


def test_grade_in_hears_ordinals(skill, monkeypatch):
    set_lang(skill, monkeypatch, "da-DK")
    assert skill.grade_in("første klasse") == "g1" and skill.grade_in("jeg går i anden") == "g2"
    assert skill.grade_in("1. klasse") == "g1"
    set_lang(skill, monkeypatch, "en-US")
    assert skill.grade_in("second grade") == "g2"


def test_an_own_answer_naming_a_topic_offers_a_lesson_in_it(skill, monkeypatch):
    from ovos_bus_client.message import Message
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("ida", "g5")
    asked, ran = [], []
    monkeypatch.setattr(skill, "ask_yesno", lambda prompt, *a, **k: asked.append(prompt) or "yes")
    monkeypatch.setattr(skill, "run", ran.append)
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id, "callback_data": {
        "kind": "own", "answer": "Oslo is the capital of Norway.", "engine": "capitals"}}))
    assert asked and "capitals" in asked[0].lower()
    assert type(ran[0]).__name__ == "Lesson" and ran[0].engine.id == "capitals"
    ran.clear(); asked.clear()
    skill.handle_question_action(Message("question:action", {"skill_id": skill.skill_id, "callback_data": {
        "kind": "own", "answer": "Oslo.", "engine": "capitals", "lesson": False}}))
    assert not asked and not ran


def test_found_lets_the_longest_win_and_says_where():
    from ovos_teacher_core.speech import found
    voc = {"gratis": ["gratis", "free of charge"], "free": ["free", "fri"]}
    assert found("it is free of charge", voc) == [("gratis", 6, "free of charge")]
    assert [n for n, _, _ in found("både gratis og fri", voc)] == ["gratis", "free"]
    assert found("nothing here", voc) == []
    reader = AnswerReader("da-DK", None, [])
    assert reader.found("jeg har brug for en pause", ["pause", "stop"]) == [("pause", 0, "jeg har brug for en pause")]


def test_the_renderer_reads_value_files(tmp_path):
    for lang, text in (("en-US", "dk,Denmark\nus,the United States\n"), ("fr-FR", "dk,au Danemark\n")):
        os.makedirs(tmp_path / lang)
        (tmp_path / lang / "countries.value").write_text(text)
    r = Renderer("fr-FR", [str(tmp_path)])
    assert r.value("countries", "dk") == "au Danemark"
    assert r.value("countries", "us") == "the United States"          # en-US for what French lacks
    assert r.value("countries", "zz", "?") == "?"


def test_a_choice_like_no_god_is_an_answer_not_the_command_no():
    p = Problem("believe", {}, "none", kind=CHOICE, choices=["one", "many", "none"])
    heard = {"one god": "one", "many gods": "many", "no god": "none", "no gods": "none"}
    reader = AnswerReader("en-US", lambda u, pr, l: heard.get(u.lower().strip()))
    assert reader.read("no god", p) == ("answer", "none")
    assert reader.read("no gods", p) == ("answer", "none")
    assert reader.read("no", p) == ("command", "no")              # "no" alone is still no
    assert reader.read("stop", p) == ("command", "stop")
    assert reader.read("one god", p) == ("answer", "one")
    plain = AnswerReader("en-US", lambda u, pr, l: None)
    assert plain.read("no god", p) == ("command", "no")           # nothing heard: the command


def test_check_dialogs_knows_hint_not_it_comes_from_core(tmp_path):
    from ovos_teacher_core.testing import check_dialogs
    root = tmp_path / "locale"
    for lang in ("en-US", "da-DK"):
        d = root / lang
        os.makedirs(d)
        for name, text in {"q_which.dialog": "Which?", "step_common.dialog": "Common.",
                           "step_different.dialog": "Different.", "topic_festivals.voc": "festivals",
                           "answer_is.dialog": "It is {answer}."}.items():
            (d / name).write_text(text + "\n")
    (root / "da-DK" / "hint_not_it.dialog").write_text("Det er ikke {not_it}.\n")   # own, with not_it
    problems = [x for x in check_dialogs([Festivals()], str(root), ["en-US", "da-DK"], seeds=3)
                if "hint_not_it" in x]
    assert problems == []
