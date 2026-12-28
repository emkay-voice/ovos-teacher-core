"""Emil says he is Emma, and answers her questions with nonsense (emkay-voice/emkay#461)."""
import copy
import json

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from examples.capitals import CapitalsTeacherSkill
from ovos_teacher_core import aside as asides
from ovos_teacher_core.places import vouched
from ovos_teacher_core.progress import Progress, TopicsProgress


def at(site, level=None, name=None, **data):
    """A message the house let in, with what it says about who is there."""
    ctx = {"session": {"session_id": f"s-{site}", "site_id": site}}
    if level is not None:
        ctx.update(auth_level=level, user_id=f"p-{name}" if name else None, user_name=name)
    return Message("x", data, ctx)


TEACH = {"utterance": "teach me capitals", "topic": "capitals"}


@pytest.fixture
def skill(tmp_path, monkeypatch):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    monkeypatch.setattr(type(s), "lang", property(lambda self: "en-US"))
    monkeypatch.setattr(s, "activate", lambda *a, **k: None)
    s.gui = None
    s.said, s.asked = [], []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(s, "wait_for_answer", lambda: "nonsense")
    monkeypatch.setattr(s, "ask_yesno", lambda line, *a, **k: s.asked.append(line) or s.yesno)
    s.yesno = "no"
    s.progress.add("emil", "g5")
    s.progress.add("emma", "g3")
    s.progress.save()
    return s


def on_disk(skill):
    return json.loads(open(skill.progress.path, encoding="utf-8").read())


def test_nonsense_from_someone_who_says_he_is_emma_changes_nothing(skill):
    before = copy.deepcopy(on_disk(skill)["learners"]["emma"])
    skill.handle_lesson(at("kitchen", 2, "Emma", **TEACH))
    assert on_disk(skill)["learners"]["emma"] == before
    kept = skill.progress.asides()
    assert len(kept) == 1 and kept[0]["name"] == "Emma" and kept[0]["where"] == "kitchen"
    assert kept[0]["total"] > 0 and kept[0]["right"] == 0
    assert "aside until I know it was you, Emma" in skill.said[-1]

    # Emma, on her own tablet, says no
    skill.handle_lesson(at("Emma's tablet", 3, "Emma", **TEACH))
    assert skill.asked == [f"There is a lesson from kitchen: 0 of {kept[0]['total']} right. Was that you?"]
    assert skill.progress.asides() == [] and "aside" not in on_disk(skill)
    # and this one, where she is known, counts
    assert skill.progress.tried(skill.progress.learner("emma"), "capitals", "capitals") > 0


def test_it_was_emma(skill, monkeypatch):
    skill.handle_lesson(at("kitchen", 2, "Emma", **TEACH))
    kept = skill.progress.asides()[0]
    skill.yesno = "yes"
    monkeypatch.setattr(skill, "run", lambda session: None)      # only the question
    skill.handle_lesson(at("Emma's tablet", 3, "Emma", **TEACH))
    emma = skill.progress.learner("emma")
    st = emma["teachers"]["capitals"]["capitals"]
    assert sum(lv["tried"] for lv in st["levels"].values()) == kept["total"]
    assert st["last_seen"] == kept["at"]
    assert on_disk(skill)["learners"]["emma"]["teachers"] == emma["teachers"]


def test_asked_once_in_a_conversation(skill, monkeypatch):
    skill.handle_lesson(at("kitchen", 2, "Emma", **TEACH))
    skill.yesno = None                                           # she doesn't answer
    monkeypatch.setattr(skill, "run", lambda session: None)
    skill.handle_lesson(at("Emma's tablet", 3, "Emma", **TEACH))
    skill.handle_lesson(at("Emma's tablet", 3, "Emma", **TEACH))
    assert len(skill.asked) == 1 and len(skill.progress.asides()) == 1


def test_where_nobody_says_how_sure_they_are_a_lesson_counts_as_before(skill):
    skill.handle_switch_learner(Message("x", {"name": "emma"}, at("kitchen").context))
    skill.handle_lesson(at("kitchen", **TEACH))
    assert skill.progress.asides() == [] and not skill.asked
    assert skill.progress.tried(skill.progress.learner("emma"), "capitals", "capitals") > 0


def test_her_name_said_to_the_teacher_is_no_more_than_said(skill):
    m = at("kitchen", 0, **TEACH)
    skill._places.of(m)
    skill.handle_switch_learner(Message("x", {"name": "emma"}, m.context))
    skill.handle_lesson(m)
    assert len(skill.progress.asides()) == 1
    assert vouched(at("k", 5))["level"] == 0                     # sure of nobody is not sure


def test_somebody_the_house_knows_and_the_teacher_doesnt(skill, monkeypatch):
    """Noah is on the house's list: he is asked his grade – and isn't taken for Emma, who was here before."""
    skill.handle_switch_learner(Message("x", {"name": "emma"}, at("kitchen").context))
    asked = []
    monkeypatch.setattr(skill, "get_response", lambda line=None, *a, **k: asked.append(line) or "grade 2")
    skill.handle_lesson(at("kitchen", 3, "Noah", **TEACH))
    assert len(asked) == 1 and "Noah" in asked[0]
    noah = skill.progress.learner("noah")
    assert noah["grade"] == "g2" and skill.progress.tried(noah, "capitals", "capitals") > 0
    assert skill.progress.tried(skill.progress.learner("emma"), "capitals", "capitals") == 0
    skill.said.clear()
    skill.handle_progress(at("kitchen", 3, "Ida"))               # nobody the teacher knows, and nobody else's results
    assert len(skill.said) == 1 and "Emma" not in skill.said[0] and "Noah" not in skill.said[0]


def test_results_are_only_for_her(skill):
    skill.handle_lesson(at("tablet", 3, "Emma", **TEACH))
    skill.said.clear()
    skill.handle_progress(at("kitchen", 2, "Emma"))
    assert skill.said == ["I only tell Emma that, when I know it is Emma."]
    skill.said.clear()
    skill.handle_progress(at("tablet", 3, "Emma"))
    assert skill.said and "only tell" not in skill.said[0]


def test_a_parent_settles_it_and_takes_a_lesson_out_again(skill):
    skill.handle_lesson(at("kitchen", 2, "Emma", **TEACH))
    got = []
    for t in ("aside.list", "aside.settle", "undo"):
        skill.bus.on(f"ovos.teacher.capitals.{t}.response", lambda m: got.append(m.data))
    ask = lambda what, **data: {"aside.list": skill.handle_asides, "aside.settle": skill.handle_aside_settle,
                                "undo": skill.handle_undo}[what](Message(f"ovos.teacher.capitals.{what}", data))
    ask("aside.list")
    one = got[-1]["items"][0]
    ask("aside.settle", id=one["id"], counts=True)
    assert got[-1] == {"done": True}
    tried = lambda: skill.progress.tried(skill.progress.learner("emma"), "capitals", "capitals")
    assert tried() == one["total"]
    ask("aside.settle", id=one["id"], counts=True)
    assert got[-1] == {"done": False} and tried() == one["total"]        # not twice
    ask("undo", name="Emma")
    assert got[-1] == {"done": True} and tried() == 0
    ask("undo", name="Emma")
    assert got[-1] == {"done": False}
    ask("undo")          # nobody named: nobody's
    assert got[-1] == {"done": False}


# ---- the writing itself ------------------------------------------------------------

@pytest.fixture
def p(tmp_path):
    p = Progress(str(tmp_path / "l.json"), owner="math")
    p.add("emma", "g3")
    return p


def a_lesson(p, learner, up=False):
    p.before_lesson(learner, "math")
    for _ in range(5):
        p.record(learner, "math", "times", "a", "right")
    if up:
        p.set_level(learner, "math", "times", "b", "a")
    p.covered(learner, "math", "times")
    return p.after_lesson(learner, "math")


def test_accepted_is_the_same_as_if_it_had_counted(p, tmp_path):
    q = Progress(str(tmp_path / "other.json"), owner="math")
    q.add("emma", "g3")
    p._when = q._when = 1798000000
    assert a_lesson(q, q.learner("emma"), up=True) is False
    assert a_lesson(p, p.set_aside(p.learner("emma"), "math"), up=True) is True
    p._when = None
    p.accept(p.asides()[0]["id"])
    assert p.learner("emma")["teachers"] == q.learner("emma")["teachers"]


def test_her_level_stays_when_she_has_moved_on_since(p):
    emma = p.learner("emma")
    p.set_level(emma, "math", "times", "a")
    a_lesson(p, p.set_aside(emma, "math"), up=True)
    p.set_level(emma, "math", "times", "c", "b")
    p.accept(p.asides()[0]["id"])
    st = emma["teachers"]["math"]["times"]
    assert st["level"] == "c" and st["levels"]["a"]["mastered_at"] and st["levels"]["a"]["tried"] == 5


def test_another_teacher_saving_neither_loses_nor_brings_back(p):
    other = Progress(p.path, owner="spelling")
    a_lesson(p, p.set_aside(p.learner("emma"), "math"))
    p.save()
    other.save()
    assert len(Progress(p.path).asides()) == 1
    assert other.accept(other.asides()[0]["id"]) is None          # not that teacher's to write
    p.drop(p.asides()[0]["id"])
    p.save()
    other.save()
    assert Progress(p.path).asides() == [] and other.asides() == []


def test_a_lesson_in_another_room_is_not_mixed_in(p):
    emma = p.learner("emma")
    one, two = p.set_aside(emma, "math"), p.set_aside(emma, "math")
    p.before_lesson(one, "math")
    three = p.set_aside(emma, "math")
    p.record(one, "math", "times", "a", "right")
    p.before_lesson(three, "math")
    p.record(three, "math", "times", "a", "wrong")
    assert p.after_lesson(one, "math") and p.after_lesson(three, "math")
    assert sorted((a["right"], a["total"]) for a in p.asides()) == [(0, 1), (1, 1)]
    assert not p.is_aside(one) and p.is_aside(two) and emma["teachers"] == {}


def test_old_ones_are_forgotten(p):
    p._when = 1
    a_lesson(p, p.set_aside(p.learner("emma"), "math"))
    p._when = None
    assert p.asides() == []
    for _ in range(asides.KEEP_LESSONS + 5):
        a_lesson(p, p.set_aside(p.learner("emma"), "math"))
    assert len(p.asides()) == asides.KEEP_LESSONS


def test_a_teacher_that_keeps_no_answers_keeps_none_aside_either(tmp_path):
    t = TopicsProgress(str(tmp_path / "l.json"), owner="body")
    t.add("emma", "g3")
    copy_ = t.set_aside(t.learner("emma"), "body")
    t.before_lesson(copy_, "body")
    t.record(copy_, "body", "feelings", "a", "wrong", "a mistake")
    t.covered(copy_, "body", "feelings")
    t.after_lesson(copy_, "body")
    t.save()
    raw = open(t.path).read()
    assert "wrong" not in raw and "mistake" not in raw
    one = t.asides()[0]
    assert one["total"] == 0
    t.accept(one["id"])
    assert list(t.learner("emma")["teachers"]["body"]) == ["feelings"]


def test_every_language_can_ask():
    from ovos_teacher_core.speech import Renderer
    for lang in ("en-US", "da-DK", "de-DE", "sv-SE", "nb-NO", "nl-NL", "fr-FR", "es-ES", "ca-ES", "gl-ES", "eu-ES",
                 "it-IT", "pt-PT", "pt-BR"):
        r = Renderer(lang, [], lambda *a: None)
        said = r.line("aside_was_it_you", {"where": "Kitchen", "right": 14, "total": 20})
        assert "Kitchen" in said and "{" not in said, said
        for key in ("aside_was_it_you_topic", "aside_was_it_you_somewhere", "aside_was_it_you_topic_somewhere",
                    "aside_yes", "aside_no", "aside_kept", "progress_only_for"):
            assert "{" not in r.line(key, {"where": "K", "right": 1, "total": 2, "name": "Emma"})
