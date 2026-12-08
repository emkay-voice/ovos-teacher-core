"""Calm mode, set per learner without a diagnosis – and a break for everyone."""
import json
from os.path import dirname, join

from ovos_bus_client.message import Message

from examples.capitals.engine import Capitals
from ovos_teacher_core import curriculum
from ovos_teacher_core.board import svg
from ovos_teacher_core.lesson import Lesson, Teacher
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.speech import AnswerReader, Renderer
from test_skill import set_lang, skill  # noqa: F401 – the fixture

EXAMPLE = join(dirname(dirname(__file__)), "examples", "capitals")


def lesson(tmp_path, calm=True, count=3):
    progress = Progress(str(tmp_path / "l.json"), owner="capitals")
    learner = progress.add("sofie", "g5")
    progress.set_calm(learner, calm)
    engine = curriculum.load_levels(Capitals(), join(EXAMPLE, "curriculum"))
    r = Renderer("en-US", [join(EXAMPLE, "locale")])
    t = Teacher("capitals", {"capitals": engine}, r, AnswerReader("en-US", lambda u, p, l: u), progress,
                practice_count=count)
    return Lesson(t, learner, "capitals"), progress, learner


def play(ls, answer):
    turns = [ls.start()]
    for _ in range(60):
        if turns[-1].done:
            break
        turns.append(ls.respond(answer(ls)))
    return turns


def right(ls):
    return str(ls.last_problem.answer)


def test_calm_words_are_short_and_the_same_each_time():
    r = Renderer("en-US", [])
    r.calm = True
    assert {r.line("right", {"answer": 4}) for _ in range(10)} == {"Right. 4."}
    r.calm = False
    assert len({r.line("right", {"answer": 4}) for _ in range(30)}) > 1


def test_a_calm_lesson_says_the_plan_and_how_many_are_left(tmp_path):
    ls, _, _ = lesson(tmp_path)
    turns = play(ls, right)
    said = " ".join(line for t in turns for line in t.lines)
    assert "First: I show you one. Then: we do one together. Then: you do 3. Then we are done." in said
    assert "Two more. Then we stop." in said and "Last one. Then we stop." in said
    assert "We are done. Good work." in said
    plans = [b["plan"] for t in turns for b in t.boards if b.get("plan")]
    assert plans[0]["steps"] == ["Look", "Together", "You", "Done"]
    assert plans[0]["at"] == 0 and plans[-1]["at"] == 3              # ticks off to the end
    assert "✓ Look" in svg([b for t in turns for b in t.boards if b.get("plan")][-1])


def test_without_calm_mode_nothing_changes(tmp_path):
    ls, _, _ = lesson(tmp_path, calm=False)
    said = " ".join(line for t in play(ls, right) for line in t.lines)
    assert "First:" not in said and "Then we stop" not in said
    assert not any(b.get("plan") for t in play(lesson(tmp_path, calm=False)[0], right) for b in t.boards)


def test_a_break_works_for_everyone_and_goes_on_where_it_was(tmp_path):
    ls, _, _ = lesson(tmp_path, calm=False, count=2)
    script = iter(["I need a break", None, None, "ready"])
    turns = play(ls, lambda l: next(script, right(l)))
    said = [line for t in turns for line in t.lines]
    i = said.index('Okay. We take a break. Say "ready" when you want to go on.')
    assert "Good. We go on." in said[i:]
    assert ls.done and ls.total == 2 and ls.right == 2                 # nothing was lost


def test_calm_is_a_plain_setting_and_nothing_else(tmp_path):
    _, progress, learner = lesson(tmp_path)
    progress.save()
    kept = json.load(open(progress.path))["learners"]["sofie"]
    assert kept["calm"] is True and set(kept) <= {"name", "grade", "teachers", "calm", "sections"}
    progress.set_calm(learner, False)
    assert "calm" not in learner


def test_the_control_panel_turns_it_on_and_off(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    skill.progress.add("ida", "g2")
    skill.progress.save()
    got = []
    skill.bus.on("ovos.teacher.capitals.calm.response", lambda m: got.append(m.data["calm"]))
    skill.bus.on("ovos.teacher.capitals.learners.response", lambda m: got.append(m.data["items"]))
    skill.handle_panel_calm(Message("ovos.teacher.capitals.calm", {"name": "Ida"}))
    skill.handle_panel_learners(Message("ovos.teacher.capitals.learners"))
    assert got[0] is True and "Calm mode" in got[1][0]["grade"]
    skill.handle_panel_calm(Message("ovos.teacher.capitals.calm", {"name": "Ida"}))
    assert got[2] is False
