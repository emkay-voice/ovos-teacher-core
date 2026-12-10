"""The catalogue: the teachers that aren't here, and the pipeline offering them."""
import json
import os

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core import catalog
from ovos_teacher_core.pipeline import DECLINE, FETCH, MISSING, TeacherPipeline
from ovos_teacher_core.speech import CORE_LOCALE, Renderer

KEYS = ("catalog_guarded", "catalog_loading", "catalog_off", "catalog_offer", "catalog_offer_offline",
        "catalog_declined", "catalog_cant_go_online", "catalog_fetching", "catalog_fetch_failed",
        "catalog_offline_again")


# ---- building it --------------------------------------------------------------
def _teacher(tmp_path, tid="stars", guarded=False):
    d = tmp_path / f"ovos-skill-{tid}-teacher"
    (d / "locale" / "da-DK").mkdir(parents=True)
    (d / "pyproject.toml").write_text(f'[project]\nname = "ovos-skill-{tid}-teacher"\n')
    own = "\n    def pipeline_open(self):\n        return False\n" if guarded else ""
    (d / "__init__.py").write_text(f'class T:\n    teacher_id = "{tid}"\n{own}')
    loc = d / "locale" / "da-DK"
    (loc / "subject.voc").write_text("astronomi\nom (stjernerne|rummet)\n")
    (loc / "topic_planets.voc").write_text("planeter\nplaneterne\n")
    (loc / "skill.json").write_text(json.dumps({"skill_id": f"ovos-skill-{tid}-teacher.emkay-voice"}))
    return str(d)


def test_a_teacher_is_read_from_its_own_locale(tmp_path):
    t = catalog.read_teacher(_teacher(tmp_path))
    assert t["teacher_id"] == "stars" and t["package"] == "ovos-skill-stars-teacher"
    assert t["skill_id"] == "ovos-skill-stars-teacher.emkay-voice" and not t["guarded"]
    da = t["langs"]["da-DK"]
    assert da["subject"] == ["astronomi", "om stjernerne", "om rummet"]
    assert da["topics"] == {"planets": ["planeter", "planeterne"]}


def test_a_teacher_with_its_own_switch_or_a_sensitive_one_is_guarded(tmp_path):
    assert catalog.read_teacher(_teacher(tmp_path, "stars", guarded=True))["guarded"]
    assert catalog.read_teacher(_teacher(tmp_path, "body"))["guarded"]


def test_a_folder_without_a_teacher_is_left_out(tmp_path):
    (tmp_path / "x").mkdir()
    assert catalog.read_teacher(str(tmp_path / "x")) is None


def test_build_write_and_load(tmp_path):
    built = catalog.build([_teacher(tmp_path)], check_pypi=False)
    catalog.write(built, str(tmp_path / "out"))
    assert catalog.load("da-DK", str(tmp_path / "out"))["stars"]["package"] == "ovos-skill-stars-teacher"
    assert catalog.load("da", str(tmp_path / "out"))      # the same language in another country
    assert catalog.load("fr-FR", str(tmp_path / "out")) == {}


def test_the_released_catalogue_is_there_in_every_language():
    langs = sorted(os.listdir(CORE_LOCALE))
    for lang in langs:
        teachers = catalog.load(lang)
        assert "math" in teachers, lang
        assert teachers["body"]["guarded"] and not teachers["math"]["guarded"]


@pytest.mark.parametrize("lang", sorted(os.listdir(CORE_LOCALE)))
def test_every_language_says_it(lang):
    r = Renderer(lang)
    for key in KEYS:
        line = r.line(key, {"subject": "X"})
        assert line and "{" not in line, (lang, key)


# ---- the pipeline offering a teacher that isn't here --------------------------
class Device:
    """A bus with what a device answers: loading, local only, pip."""

    def __init__(self, load=None, local_only=False, pip="complete"):
        self.bus = FakeBus()
        self.said, self.sent, self.asked_again = [], [], []
        self.local = local_only
        self.bus.on("speak", lambda m: self.said.append((m.data["meta"]["dialog"], m.data["utterance"],
                                                         m.data["expect_response"])))
        self.bus.on("recognizer_loop:utterance", lambda m: self.asked_again.append(m.data["utterances"][0]))
        if load:
            self.bus.on("ovos.teacher.load", lambda m: self.bus.emit(m.response({"status": load})))
        self.bus.on("ovos.local_only.status", lambda m: self.bus.emit(m.response({"enabled": self.local})))

        def set_local(m):
            self.sent.append(("local_only", m.data["enabled"]))
            self.local = m.data["enabled"]
            self.bus.emit(m.response({"enabled": self.local}))
        self.bus.on("ovos.local_only", set_local)

        def install(m):
            self.sent.append(("pip", m.data["packages"]))
            if pip:
                self.bus.emit(m.reply(f"ovos.pip.install.{pip}", {}))
        self.bus.on("ovos.pip.install", install)
        self.p = TeacherPipeline(bus=self.bus, config={"wait_reply": 0.2})

    def keys(self):
        return [k for k, _, _ in self.said]

    def run(self, match):
        """What OVOS does with a match: emit its message to the handler."""
        self.bus.emit(Message(match.match_type, match.match_data))


def test_a_topic_only_a_missing_teacher_knows_goes_to_the_catalogue():
    d = Device()
    m = d.p.match_high(["lær mig brøker"], "da-DK")
    assert m.match_type == MISSING and m.skill_id == "ovos-teacher-pipeline"
    assert m.match_data["teacher_id"] == "math" and m.match_data["mode"] == "lesson"


def test_a_teacher_that_is_here_always_wins():
    d = Device()
    d.p.registry.announce({"teacher_id": "mine", "skill_id": "mine.test",
                           "langs": {"da-DK": {"subject": ["noget"], "topics": {"f": ["brøker"]}}}})
    assert d.p.match_high(["lær mig brøker"], "da-DK").match_type == "ovos.teacher.mine.request"


def test_installed_but_not_loaded_says_it_takes_a_moment_and_asks_again():
    d = Device(load="loading")
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    assert d.keys() == ["catalog_loading"] and "matematik" in d.said[0][1]
    assert d.sent == []                                   # nothing fetched
    d.bus.emit(Message("ovos.teacher.announce", {"teacher_id": "math", "skill_id": "m",
                                                 "langs": {"da-DK": {"subject": ["matematik"], "topics": {}}}}))
    assert d.asked_again == ["lær mig brøker"]


def test_not_installed_is_offered_and_fetched_on_yes():
    d = Device()
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    assert d.keys() == ["catalog_offer"] and d.said[0][2] is True      # listens for the answer
    yes = d.p.match_high(["ja tak"], "da-DK")
    assert yes.match_type == FETCH
    d.run(yes)
    assert d.sent == [("pip", ["ovos-skill-math-teacher"])]
    assert d.keys()[-1] == "catalog_fetching"
    d.bus.emit(Message("ovos.teacher.announce", {"teacher_id": "math", "skill_id": "m",
                                                 "langs": {"da-DK": {"subject": ["matematik"], "topics": {}}}}))
    assert d.asked_again == ["lær mig brøker"]


def test_no_thanks_leaves_it():
    d = Device()
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    no = d.p.match_high(["nej tak"], "da-DK")
    assert no.match_type == DECLINE
    d.run(no)
    assert d.keys()[-1] == "catalog_declined" and d.sent == []


def test_something_else_drops_the_offer():
    d = Device()
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    assert d.p.match_high(["hvad er klokken"], "da-DK") is None
    assert d.p.match_high(["ja"], "da-DK") is None        # the offer is gone


def test_local_only_asks_to_go_online_and_goes_back_offline():
    d = Device(local_only=True)
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    assert d.keys() == ["catalog_offer_offline"]
    d.run(d.p.match_high(["ja"], "da-DK"))
    assert d.sent == [("local_only", False), ("pip", ["ovos-skill-math-teacher"]), ("local_only", True)]
    assert d.keys()[-2:] == ["catalog_fetching", "catalog_offline_again"]


def test_a_fetch_that_fails_says_so():
    d = Device(pip="failed")
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    d.run(d.p.match_high(["ja"], "da-DK"))
    assert d.keys()[-1] == "catalog_fetch_failed"
    assert "math" not in d.p.waiting


def test_a_guarded_teacher_is_never_fetched_by_voice():
    d = Device()
    m = d.p.match_high(["lær mig om kroppen"], "da-DK")
    assert m.match_type == MISSING and m.match_data["teacher_id"] == "body"
    d.run(m)
    assert d.keys() == ["catalog_guarded"] and d.sent == []
    line = d.said[0][1]
    # the one asking may be a grown-up: no "ask a grown-up", but children with one (docs/words.md)
    assert "kontrolpanelet" in line and "børn bør" in line
    assert d.p.offers == {}


def test_a_teacher_here_but_turned_off_says_so():
    d = Device(load="loaded")
    d.run(d.p.match_high(["lær mig brøker"], "da-DK"))
    assert d.keys() == ["catalog_off"] and d.sent == []


@pytest.mark.parametrize("utterance,lang", [
    ("hvordan virker hjertet", "da-DK"),          # a question: Wikipedia answers it
    ("lad os lave mad", "da-DK"),                 # the recipe helper's, not a lesson
    ("kan vi have lidt matematik", "da-DK"),      # a loose lesson phrase, no learning word
    ("how does the heart work", "en-US"),
    ("time for fractions", "en-US"),
    ("i need help with fractions", "en-US"),
])
def test_only_a_sentence_surely_about_learning_brings_in_a_missing_teacher(utterance, lang):
    assert Device().p.match_high([utterance], lang) is None


@pytest.mark.parametrize("utterance,lang,tid", [
    ("lær mig om kunstig intelligens", "da-DK", "ai"),
    ("forhør mig i tabeller", "da-DK", "math"),    # practice is learning by its phrase
    ("teach me fractions", "en-US", "math"),
    ("test me on fractions", "en-US", "math"),
])
def test_a_learning_sentence_does(utterance, lang, tid):
    m = Device().p.match_high([utterance], lang)
    assert m and m.match_type == MISSING and m.match_data["teacher_id"] == tid
