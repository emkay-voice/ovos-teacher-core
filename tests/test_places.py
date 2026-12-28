"""Emil has a lesson in the living room while Emma has one in the kitchen, with
the same teacher in the same house (#79, #91)."""
import json
import threading
import time

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from examples.capitals import CapitalsTeacherSkill
from ovos_teacher_core.places import KEEP, Places, name_of
from ovos_teacher_core.progress import Progress


def at(site, msg_type="x", data=None, session=None):
    """A message as the house gets it from the Emkay called ``site``."""
    return Message(msg_type, data or {}, {"destination": [f"{site}::1"], "source": "skills",
                                          "session": {"session_id": session or f"s-{site}", "site_id": site}})


@pytest.fixture
def skill(tmp_path, monkeypatch):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.settings["answer_seconds"] = 20
    s.initialize()
    monkeypatch.setattr(type(s), "lang", property(lambda self: "en-US"))
    monkeypatch.setattr(s, "activate", lambda *a, **k: None)
    s.gui = None
    s.progress.add("emil", "g5")
    s.progress.add("emma", "g3")
    s.progress.save()
    s.said, s.asked = {}, {}

    def say(text, *a, expect_response=False, **k):
        site = (s._places.message().context.get("session") or {}).get("site_id")
        s.said.setdefault(site, []).append(text)
        if expect_response:
            s.asked.setdefault(site, threading.Semaphore(0)).release()
    monkeypatch.setattr(s, "say", say)
    monkeypatch.setattr(s, "listen_on", lambda *a: True)
    yield s
    s.stop_everywhere()


def lesson(skill, site):
    skill.asked[site] = threading.Semaphore(0)
    t = threading.Thread(target=skill.handle_lesson, daemon=True,
                         args=(at(site, data={"utterance": "teach me capitals", "topic": "capitals"}),))
    t.start()
    assert skill.asked[site].acquire(timeout=10), "nothing was asked"
    return t


def answer(skill, site, text):
    m = at(site, data={"utterances": [text]})
    assert skill.can_converse(m)
    assert skill.converse(m) is True


def test_two_lessons_at_once(skill):
    skill.handle_switch_learner(at("living room", data={"name": "emil"}))
    skill.handle_switch_learner(at("kitchen", data={"name": "emma"}))
    emil, emma = skill.progress.learner("emil"), skill.progress.learner("emma")
    a, b = lesson(skill, "living room"), lesson(skill, "kitchen")
    here, there = skill._places.of(at("living room")), skill._places.of(at("kitchen"))
    assert here.session is not there.session
    assert here.session.learner is emil and there.session.learner is emma

    before = len(skill.said["living room"])
    for _ in range(30):                              # Emma answers on, Emil thinks
        if there.session is None:
            break
        answer(skill, "kitchen", "Paris")
        skill.asked["kitchen"].acquire(timeout=5)
    assert skill.progress.tried(emma, "capitals", "capitals") > 0
    assert skill.progress.tried(emil, "capitals", "capitals") == 0
    assert len(skill.said["living room"]) == before  # nothing of hers in his room

    # "stop" in the kitchen, or its lesson over: Emil's goes on
    skill._handle_session_stop(at("kitchen"))
    b.join(5)
    assert not b.is_alive() and a.is_alive() and here.session is not None
    skill._handle_session_stop(at("living room"))
    a.join(5)
    assert not a.is_alive()


def test_what_is_said_in_a_room_without_a_lesson_is_not_the_teachers(skill):
    skill.handle_switch_learner(at("living room", data={"name": "emil"}))
    t = lesson(skill, "living room")
    other = at("hall", data={"utterances": ["turn on the light"]})
    assert skill.can_converse(other) is False
    assert skill.converse(other) is False
    assert skill.can_stop(other) is False and skill.can_stop(at("living room")) is True
    skill._handle_session_stop(other)
    assert t.is_alive() and skill._places.of(at("living room")).session is not None
    skill.stop()                                     # the control panel, or the skill going away: everything
    t.join(5)
    assert not t.is_alive()


def test_it_is_emma_now_is_for_this_emkay(skill, tmp_path):
    skill.handle_switch_learner(at("kitchen", data={"name": "emma"}))
    skill.handle_switch_learner(at("living room", data={"name": "emil"}))

    def who(site):
        with skill._places.at(at(site)):
            return (skill.progress.learner() or {}).get("name")
    assert who("kitchen") == "Emma" and who("living room") == "Emil"
    saved = json.loads((tmp_path / "learners.json").read_text())
    assert saved["current_by_site"] == {"kitchen": "emma", "living room": "emil"}
    # an Emkay where nobody has said who they are, in a house with two: it asks
    assert who("hall") is None


def test_the_only_child_is_not_asked(tmp_path):
    p = Progress(str(tmp_path / "l.json"), owner="math")
    p.add("emma", "g3")
    p.here = lambda: "hall"
    assert p.learner()["name"] == "Emma"


def test_another_teacher_hears_who_it_is(tmp_path):
    path = str(tmp_path / "l.json")
    maths, spelling = Progress(path, owner="math"), Progress(path, owner="spelling")
    for p in (maths, spelling):
        p.here = lambda: "kitchen"
    maths.add("emil", "g5")
    maths.add("emma", "g3")
    maths.save()
    spelling.reload()
    assert spelling.learner()["name"] == "Emma"
    maths.switch("emil")
    maths.save()
    spelling.reload()
    assert spelling.learner()["name"] == "Emil"
    # and what is changed here, and not saved yet, isn't undone by the other
    spelling.switch("emma")
    maths.save()
    spelling.save()
    assert json.loads(open(path).read())["current_by_site"]["kitchen"] == "emma"


def test_a_device_with_its_own_brain_is_as_before(tmp_path):
    own = Message("x", {}, {"session": {"session_id": "default", "site_id": "kitchen"}})
    assert name_of(own) is None and name_of(Message("x")) is None and name_of(None) is None
    p = Progress(str(tmp_path / "l.json"), owner="math")
    p.here = lambda: name_of(own)
    p.add("emma", "g3")
    p.save()
    assert json.loads((tmp_path / "l.json").read_text()) == {
        "current": "emma", "learners": {"emma": {"name": "Emma", "grade": "g3", "teachers": {}}}}


def test_a_device_without_a_name_is_remembered_while_its_session_lasts(tmp_path):
    p = Progress(str(tmp_path / "l.json"), owner="math")
    p.add("emil", "g5")
    m = Message("x", {}, {"session": {"session_id": "abc", "site_id": "unknown"}})
    p.here = lambda: name_of(m)
    p.add("emma", "g3")
    p.save()
    other = Progress(str(tmp_path / "l.json"), owner="spelling")
    other.here = p.here
    assert p.learner()["name"] == other.learner()["name"] == "Emma"
    assert "current_by_site" not in json.loads((tmp_path / "l.json").read_text())


def test_places_nobody_is_in_are_forgotten_and_a_lesson_never(skill):
    places = Places()
    busy = places.of(at("kitchen"))
    busy.session = object()
    for i in range(KEEP * 2):
        places.of(at(f"r{i}"))
    assert places.of(at("kitchen")) is busy and len(places._all) <= KEEP + 1


def test_two_lessons_saving_at_the_same_time(tmp_path):
    path = str(tmp_path / "l.json")
    teachers = [Progress(path, owner=f"t{i}") for i in range(4)]
    teachers[0].add("emma", "g3")
    teachers[0].save()

    def work(p):
        for i in range(40):
            p.reload()
            p.record(p.learner("emma"), p.owner, "e", f"l{i % 5}", "right")
            p.save()
    threads = [threading.Thread(target=work, args=(p,)) for p in teachers]
    [t.start() for t in threads]
    [t.join(30) for t in threads]
    end = Progress(path)
    assert [end.tried(end.learner("emma"), f"t{i}", "e") for i in range(4)] == [40] * 4
