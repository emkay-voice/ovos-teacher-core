"""Everything the teachers keep about somebody, away for good (emkay-voice/emkay-home#162)."""
import json

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core import progress as p
from ovos_teacher_core.pipeline import TeacherPipeline
from ovos_teacher_core.progress import Progress


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "learners.json")


def disk(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def lesson(prog, name, teacher):
    ln = prog.learner(name)
    prog.record(ln, teacher, "e", "l1", "right")
    prog.save()
    return ln


def two_teachers(path):
    math = Progress(path, owner="math")
    math.add("Emma", "g3")
    math.add("Emil", "g5")
    math.save()
    space = Progress(path, owner="space")
    for prog, teacher in ((math, "math"), (space, "space")):
        lesson(prog, "Emma", teacher)
        lesson(prog, "Emil", teacher)
    return math, space


def test_gone_from_every_teacher_and_only_her(path):
    math, space = two_teachers(path)
    copy = math.set_aside(math.learner("Emma"), "math")
    math.record(copy, "math", "e", "l1", "right")
    math.aside_done(copy)
    math.here = lambda: "kitchen"
    math.switch("Emma")
    math.save()
    emil = disk(path)["learners"]["emil"]
    assert math.forget("  emma ") is True
    # the other teacher had her in its memory, and writes the file again
    lesson(space, "Emil", "space")
    math.save()
    got = disk(path)
    assert "emma" not in json.dumps(got).lower()
    assert got["learners"]["emil"]["teachers"]["math"] == emil["teachers"]["math"]
    assert space.learner("Emma") is None


def test_a_lesson_going_on_is_not_written(path):
    math, space = two_teachers(path)
    counted, copy = space.learner("Emma"), space.set_aside(space.learner("Emma"), "space")
    space.before_lesson(counted, "space")
    space.before_lesson(copy, "space")
    math.forget("Emma")
    for ln in (counted, copy):
        space.record(ln, "space", "e", "l1", "right")
        space.save()
        space.after_lesson(ln, "space")
        space.save()
    assert "emma" not in json.dumps(disk(path)).lower()


def test_the_same_name_again_is_somebody_new(path):
    math, space = two_teachers(path)
    math.forget("Emma")
    math.add("Emma", "g1")
    math.save()
    space.reload()
    assert space.learner("Emma")["grade"] == "g1" and not space.learner("Emma")["teachers"]
    lesson(space, "Emma", "space")
    assert disk(path)["learners"]["emma"]["teachers"]["space"]["e"]["levels"]["l1"]["tried"] == 1


def test_nobody_of_that_name(path):
    math, _ = two_teachers(path)
    before = disk(path)
    assert math.forget("Sofie") is False and disk(path) == before
    assert Progress(path + ".none").forget("Sofie") is False


def test_with_no_teacher_loaded_the_pipeline_does_it(path, monkeypatch):
    two_teachers(path)
    monkeypatch.setattr(p, "default_path", lambda: path)
    bus, answers = FakeBus(), []
    TeacherPipeline(bus, {})
    bus.on("ovos.teacher.learner.forget.response", lambda m: answers.append(m.data))
    bus.emit(Message("ovos.teacher.learner.forget", {"name": ""}))
    assert not answers and "emma" in disk(path)["learners"]
    bus.emit(Message("ovos.teacher.learner.forget", {"name": "Emma"}))
    assert answers == [{"done": True}] and list(disk(path)["learners"]) == ["emil"]
