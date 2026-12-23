"""The teacher pipeline: who gets "teach me …" (pipeline.py), and the teacher's side (skill.py)."""
import json
import os
from os.path import dirname, join

import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_teacher_core import examples
from ovos_teacher_core.pipeline import KINDS, Phrases, Registry, TeacherPipeline, expand
from ovos_teacher_core.speech import CORE_LOCALE

from conftest import EXAMPLE

LANGS = sorted(os.listdir(CORE_LOCALE))


def test_templates_spell_out_every_sentence():
    assert expand("(teach|show) me [some] {topic}") == [
        "teach me some {topic}", "teach me {topic}", "show me some {topic}", "show me {topic}"]
    assert expand("skole[dagen]") == ["skoledagen", "skole"]
    assert expand("[det er] skoletid") == ["det er skoletid", "skoletid"]


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_has_the_ways_of_asking(lang):
    with open(join(CORE_LOCALE, lang, "pipeline.json"), encoding="utf-8") as f:
        table = json.load(f)
    for kind in KINDS:
        assert table.get(kind), f"{lang}: no {kind} phrases"
    for kind in ("lesson", "explain", "quick", "quiz", "review"):
        assert all("{topic}" in t for t in table[kind]), (lang, kind)
    assert not any("{" in t for t in table["school"]), lang
    assert table.get("examples") and any("{topic}" in e for e in table["examples"]), lang
    p = Phrases(table)
    assert len(p.patterns) > 100 and len(p.school) > 10, lang
    for e in table["examples"]:                  # the store's examples really work
        said = p.sentence(e.replace("{topic}", "zzz"))
        assert said, f"{lang}: '{e}' is not understood"


@pytest.mark.parametrize("utterance,kind,topic", [
    ("Teach me fractions", "lesson", "fractions"),
    ("can you teach me about fractions please", "lesson", "fractions"),
    ("Hey Emkay, shall we do some times tables exercises?", "quick", "times tables"),
    ("give me 10 fractions problems", "quick", "fractions"),
    ("explain fractions to me again", "explain", "fractions"),
    ("let's revise the times tables", "review", "the times tables"),
    ("let's have a quiz on capitals", "quiz", "capitals"),
    ("school time", "school", ""),
    ("I'm bored, teach me something", "school", ""),
    ("what shall we learn today", "school", ""),
])
def test_english_sentences(utterance, kind, topic):
    said = Phrases.load("en-US").sentence(utterance)
    assert said and said[:2] == (kind, topic)


@pytest.mark.parametrize("utterance,kind,topic", [
    ("Lær mig brøker", "lesson", "brøker"),
    ("kan du lære mig om brøker?", "lesson", "brøker"),
    ("skal vi lave nogle brøker", "quick", "brøker"),
    ("giv mig 5 opgaver i brøker", "quick", "brøker"),
    ("forklar mig brøker igen", "explain", "brøker"),
    ("hvordan virker brøker", "explain", "brøker"),
    ("lad os repetere den lille tabel", "review", "den lille tabel"),
    ("jeg vil gerne lære at stave", "lesson", "stave"),
    ("skoletid", "school", ""),
    ("hej emkay, lær mig noget nyt", "school", ""),
    ("lad os lege skole", "school", ""),
])
def test_danish_sentences(utterance, kind, topic):
    said = Phrases.load("da-DK").sentence(utterance)
    assert said and said[:2] == (kind, topic)


def _pipeline():
    p = TeacherPipeline(bus=None)
    p.registry.announce({"teacher_id": "math", "skill_id": "math.test", "langs": {"da-DK": {
        "subject": ["matematik", "matte"],
        "topics": {"fractions": ["brøker", "brøk"], "tables": ["den lille tabel", "tabeller"]}}}})
    p.registry.announce({"teacher_id": "reading", "skill_id": "reading.test", "langs": {"da-DK": {
        "subject": ["dansk", "læsning"], "topics": {"spelling": ["stave", "stavning"], "tables": ["tabeller"]}}}})
    return p


def _match(p, utterance, lang="da-DK"):
    return p.match_high([utterance], lang) or p.match_medium([utterance], lang) or p.match_low([utterance], lang)


def test_the_topic_decides_the_teacher():
    m = _match(_pipeline(), "lær mig brøker")
    assert m.match_type == "ovos.teacher.math.request" and m.skill_id == "math.test"
    assert m.match_data["mode"] == "lesson" and m.match_data["topic"] == "brøker"
    m = _match(_pipeline(), "jeg vil gerne lære at stave")
    assert m.match_type == "ovos.teacher.reading.request"


def test_the_longest_topic_phrase_wins():
    reg = _pipeline().registry
    assert reg.find("den lille tabel", "da-DK") == (["math"], False)


def test_a_subject_alone_lets_the_teacher_pick():
    m = _match(_pipeline(), "lær mig matematik")
    assert m.match_type == "ovos.teacher.math.request" and m.match_data["topic"] == ""


def test_two_teachers_equally_good_are_asked_about():
    m = _match(_pipeline(), "lær mig tabeller")
    assert m.match_data["mode"] == "ask" and m.match_data["choices"] == ["math", "reading"]
    assert m.match_data["names"] == {"math": "matematik", "reading": "dansk"}
    assert m.match_data["asked"] == "lesson"


def test_school_time_goes_to_the_first_teacher_with_all_of_them():
    m = _match(_pipeline(), "skoletid")
    assert m.match_data["mode"] == "school" and m.match_data["teachers"] == ["math", "reading"]


def test_a_learning_word_and_a_topic_is_a_medium_match():
    p = _pipeline()
    assert p.match_high(["jeg vil gerne have nogle brøker at øve på"], "da-DK") is None
    m = p.match_medium(["jeg vil gerne have nogle brøker at øve på"], "da-DK")
    assert m.match_type == "ovos.teacher.math.request" and m.match_data["mode"] == "quick"


def test_a_topic_nobody_teaches_is_a_low_match():
    p = _pipeline()
    assert p.match_high(["lær mig at cykle"], "da-DK") is None
    assert p.match_medium(["lær mig at cykle"], "da-DK") is None
    m = p.match_low(["lær mig at cykle"], "da-DK")
    assert m.match_data["mode"] == "unknown" and m.match_data["topic"] == "cykle"


def test_nothing_without_teachers_or_learning():
    assert _match(TeacherPipeline(bus=None, config={"catalog": False}), "lær mig brøker") is None
    assert _match(_pipeline(), "hvad er klokken") is None
    assert _match(_pipeline(), "spil noget musik") is None


def test_a_teacher_that_goes_is_forgotten():
    p = _pipeline()
    p.use_catalog = False
    p.handle_gone(Message("ovos.teacher.gone", {"teacher_id": "math"}))
    assert p.match_high(["lær mig brøker"], "da-DK") is None
    assert p.match_low(["lær mig brøker"], "da-DK").match_data["mode"] == "unknown"   # reading says what it has
    # with the catalogue, the teacher that went is still the one who knows it
    p.use_catalog = True
    m = p.match_high(["lær mig brøker"], "da-DK")
    assert m.match_type == "ovos-teacher-pipeline.missing" and m.match_data["teacher_id"] == "math"


# ---- the teacher's side -----------------------------------------------------
@pytest.fixture
def skill(tmp_path, monkeypatch):
    from examples.capitals import CapitalsTeacherSkill
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.said, s.emitted = [], []
    monkeypatch.setattr(s, "speak", lambda text, *a, **k: s.said.append(text))
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    s.gui = None
    s.bus.on("message", lambda m: s.emitted.append(json.loads(m) if isinstance(m, str) else m))
    return s


def _answers(skill, monkeypatch, replies):
    replies = iter(replies)

    def get_response(dialog=None, *a, **k):
        skill.said.append(dialog)
        return next(replies, None)
    monkeypatch.setattr(skill, "get_response", get_response)
    monkeypatch.setattr(skill, "wait_for_answer", lambda: next(replies, None))


def _lang(skill, monkeypatch, lang):
    monkeypatch.setattr(type(skill), "lang", property(lambda self: lang))


def test_the_teacher_announces_what_it_teaches(skill):
    a = skill.announcement()
    assert a["teacher_id"] == "capitals" and a["skill_id"] == "capitals-example.test"
    assert a["langs"]["da-DK"]["subject"] == ["geografi"]
    assert "hovedstæder" in a["langs"]["da-DK"]["topics"]["capitals"]
    assert a["grades"]["capitals"]


def test_the_pipeline_hears_the_announcement_and_routes_to_the_skill(skill):
    p = TeacherPipeline(bus=skill.bus)          # pings, the teacher answers
    m = p.match_high(["teach me capitals"], "en-US")
    assert m and m.match_type == "ovos.teacher.capitals.request"


def test_a_request_from_the_pipeline_runs_a_lesson(skill, monkeypatch):
    _lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    _answers(skill, monkeypatch, ["Oslo"] * 20)
    skill.handle_teacher_request(Message("ovos.teacher.capitals.request",
                                         {"mode": "lesson", "topic": "capitals", "utterance": "teach me capitals"}))
    assert any("capital of" in (line or "") for line in skill.said)


def test_a_topic_nobody_teaches_names_what_can_be_learned(skill, monkeypatch):
    _lang(skill, monkeypatch, "en-US")
    skill.handle_teacher_request(Message("x", {"mode": "unknown", "topic": "juggling", "teachers": ["capitals", "math"],
                                               "names": {"capitals": "geography", "math": "maths"}}))
    assert "geography or maths" in skill.said[-1]


def test_which_teacher_is_asked_and_handed_over(skill, monkeypatch):
    _lang(skill, monkeypatch, "en-US")
    sent = []
    monkeypatch.setattr(skill.bus, "emit", lambda m: sent.append(m))
    _answers(skill, monkeypatch, ["maths please"])
    skill.handle_which(Message("x", {"mode": "ask", "asked": "quick", "topic": "tables",
                                     "choices": ["capitals", "math"],
                                     "names": {"capitals": "geography", "math": "maths"}}))
    assert "geography or maths" in skill.said[0]
    assert sent[-1].msg_type == "ovos.teacher.math.request" and sent[-1].data["mode"] == "quick"


def test_school_time_makes_a_plan_and_hands_over(skill, monkeypatch):
    _lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    sent = []
    monkeypatch.setattr(skill.bus, "emit", lambda m: sent.append(m))
    _answers(skill, monkeypatch, ["yes"] + ["Oslo"] * 30)
    skill.handle_teacher_request(Message("x", {"mode": "school", "teachers": ["capitals", "math"],
                                               "names": {"capitals": "geography", "math": "maths"}}))
    assert any("geography and then maths" in (s or "") for s in skill.said)
    handed = [m for m in sent if m.msg_type.endswith(".request")][-1]
    assert handed.msg_type == "ovos.teacher.math.request"
    assert handed.data["plan"] == ["capitals", "math"] and handed.data["step"] == 1
    assert sent[-1].msg_type == "ovos.teacher.capitals.request.done"


def test_another_skill_asks_for_a_learners_lesson_and_hears_when_it_is_over(skill, monkeypatch):
    """Day Plan's step "Geography 15 teacher:capitals": the plan's person, no asking who,
    and request.done when the lesson is over."""
    _lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    skill.progress.add("ida", "g3")
    sent = []
    emit = skill.bus.emit
    monkeypatch.setattr(skill.bus, "emit", lambda m: (sent.append(m), emit(m)))
    _answers(skill, monkeypatch, ["Oslo"] * 20)
    skill.handle_teacher_request(Message("ovos.teacher.capitals.request",
                                         {"mode": "lesson", "learner": "emil", "source": "day_plan"}))
    assert skill.progress.learner()["name"].lower() == "emil"
    done = [m for m in sent if m.msg_type == "ovos.teacher.capitals.request.done"]
    assert done and done[-1].data == {"source": "day_plan", "mode": "lesson", "completed": True}


def test_a_request_that_cannot_run_is_done_but_not_completed(skill, monkeypatch):
    sent = []
    monkeypatch.setattr(skill.bus, "emit", lambda m: sent.append(m))
    monkeypatch.setattr(type(skill), "pipeline_open", lambda self: False)
    skill.handle_teacher_request(Message("x", {"mode": "lesson", "source": "day_plan"}))
    assert sent[-1].msg_type == "ovos.teacher.capitals.request.done" and not sent[-1].data["completed"]


def test_school_can_wait(skill, monkeypatch):
    _lang(skill, monkeypatch, "en-US")
    skill.progress.add("emil", "g5")
    _answers(skill, monkeypatch, ["no"])
    skill.handle_teacher_request(Message("x", {"mode": "school", "teachers": ["capitals"]}))
    assert "another time" in skill.said[-1] or "later" in skill.said[-1]


def test_with_the_pipeline_the_lesson_intents_are_left_to_it(tmp_path, monkeypatch):
    from examples.capitals import CapitalsTeacherSkill
    registered = []
    monkeypatch.setattr(CapitalsTeacherSkill, "pipeline_on", lambda self: True)
    monkeypatch.setattr(CapitalsTeacherSkill, "register_intent_file",
                        lambda self, name, handler: registered.append(name))
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    assert "lesson.intent" not in registered and "quick.intent" not in registered


def test_store_examples_come_from_the_shared_phrases(tmp_path):
    import shutil
    skill = tmp_path / "capitals"
    shutil.copytree(EXAMPLE, skill)
    for lang in ("da-DK", "en-US"):
        (skill / "locale" / lang / "skill.json").write_text(json.dumps(
            {"name": "x", "examples": ["Teach me capitals", "It's Sofie's turn"]}), encoding="utf-8")
    done = examples.write(str(skill))
    assert done["en-US"][0] == "Teach me geography."
    assert "School time!" in done["en-US"]
    assert "It's Sofie's turn" in done["en-US"] and "Teach me capitals" not in done["en-US"]
    assert done["da-DK"][0] == "Lær mig geografi."


def test_a_teachers_own_lesson_handler_is_what_runs(tmp_path, monkeypatch):
    """A teacher with its own handle_lesson (a talk, a parent's switch) gets the
    pipeline's requests through it – lessons, reviews and its part of school time."""
    from examples.capitals import CapitalsTeacherSkill

    class Own(CapitalsTeacherSkill):
        def handle_lesson(self, message):
            self.ran.append(message.data.get("topic"))

    s = Own(bus=FakeBus(), skill_id="own.test")
    s.ran = []
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.said = []
    monkeypatch.setattr(s, "say", lambda text, *a, **k: s.said.append(text))
    s.progress.add("emil", "g5")
    s.handle_teacher_request(Message("x", {"mode": "lesson", "topic": "capitals"}))
    s.handle_teacher_request(Message("x", {"mode": "review", "topic": "capitals"}))
    s.handle_teacher_request(Message("x", {"mode": "school", "plan": ["capitals"], "step": 0}))
    assert s.ran == ["capitals", "capitals", ""]


def test_a_teacher_switched_off_takes_no_requests_and_is_gone(skill, monkeypatch):
    sent = []
    monkeypatch.setattr(skill.bus, "emit", lambda m: sent.append(m))
    monkeypatch.setattr(type(skill), "pipeline_open", lambda self: False)
    skill.announce()
    assert sent[-1].msg_type == "ovos.teacher.gone"
    skill.handle_teacher_request(Message("x", {"mode": "unknown", "topic": "x"}))
    assert skill.said == []


def test_only_the_topics_turned_on_are_announced(skill, monkeypatch):
    monkeypatch.setattr(type(skill), "announced_engines", lambda self: [])
    assert "capitals" not in skill.announcement()["langs"]["en-US"]["topics"]


@pytest.mark.parametrize("lang", LANGS)
def test_the_store_examples_fit_every_teacher_not_only_maths(lang):
    """"Shall we do some sums in buildings?" – the examples say exercises, not sums (#42)."""
    with open(join(CORE_LOCALE, lang, "pipeline.json"), encoding="utf-8") as f:
        examples = " ".join(json.load(f)["examples"]).lower()
    for word in ("räkna", "sommen", "regne", "rechnen", "sums", "calculs", "cuentas", "contas", "conti"):
        assert f" {word} " not in f" {examples} ", (lang, word)


def test_a_loaded_teacher_answers_that_it_is_here(skill):
    replies = []
    skill.bus.on("ovos.teacher.load.response", lambda m: replies.append(m.data))
    skill.bus.emit(Message("ovos.teacher.load", {"teacher_id": skill.teacher_id}))
    skill.bus.emit(Message("ovos.teacher.load", {"teacher_id": "someone-else"}))
    # (the fixture initializes the skill twice, so it may answer twice)
    assert replies and all(r == {"status": "loaded", "teacher_id": skill.teacher_id} for r in replies)


def test_a_reminder_is_not_a_review():
    """ "Remind me about {topic}" is a review only of a topic said on its own: the
    rest are reminders, and "repeat after me …" is the parrot's."""
    p = TeacherPipeline(bus=FakeBus())
    for lang, said in (("da-DK", "mind mig om at tage på arbejde hver hverdag klokken otte om morgenen"),
                       ("da-DK", "mind mig om at ringe til mor hver hverdag klokken seks om aftenen"),
                       ("sv-SE", "påminn mig om att köpa mjölk klockan fem"),
                       ("pt-BR", "me lembre em vinte minutos de tirar o bolo do forno"),
                       ("en-US", "repeat after me i am learning english")):
        assert p.match_high([said], lang) is None, said
    for lang, said in (("da-DK", "mind mig om brøker"), ("en-US", "remind me about fractions"), ("en-US", "repeat the times tables")):
        found = p.match_high([said], lang)
        assert found and found.match_data["mode"] == "review", said


def test_time_to_learn_is_no_topic():
    """The learning word has to be beside the topic: "time to learn" was the AI teacher's."""
    p = TeacherPipeline(bus=FakeBus())
    for lang, said in (("da-DK", "tid til at lære"), ("it-IT", "è ora di imparare"), ("es-ES", "hora de aprender"),
                       ("gl-ES", "hora de aprender"), ("pt-PT", "hora de aprender"), ("pt-BR", "hora de aprender")):
        assert p.match_high([said], lang) is None, said
    assert p.match_high(["teach me about fractions"], "en-US") and p.match_high(["lær mig brøker"], "da-DK")
