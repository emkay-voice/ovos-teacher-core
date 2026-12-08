"""Adaptivity, learners, curriculum, speech and the test helpers."""
import random
import time
from os.path import join

from conftest import EXAMPLE
from examples.capitals.engine import Capitals
from ovos_teacher_core import adaptive, curriculum, grades
from ovos_teacher_core.engine import Level
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.speech import CORE_LOCALE, AnswerReader, Renderer, expand_options
from ovos_teacher_core.testing import check_curriculum, check_dialogs, check_engine, check_locale

R, H, W = adaptive.RIGHT, adaptive.RIGHT_WITH_HELP, adaptive.WRONG


def capitals():
    e = Capitals()
    curriculum.load(join(EXAMPLE, "curriculum"), [e])
    return e


# ---- adaptivity -------------------------------------------------------------

def test_moves():
    assert adaptive.move([R, R, R, R]) == "up"
    assert adaptive.move([R, W, R, R, R]) == "up"
    assert adaptive.move([R, R, R, H]) is None          # help doesn't count as clean
    assert adaptive.move([R, R, W, W]) == "down"
    assert adaptive.move([R, R, R]) is None
    assert adaptive.move([R, R, R], placing=True) == "up"


def test_start_level_follows_grade():
    e = capitals()
    assert adaptive.start_level(e, "k") == "nordic"      # younger: the first level
    assert adaptive.start_level(e, "g4") == "nordic"
    assert adaptive.start_level(e, "g9") == "europe"


def test_review_days():
    day = 86400
    lv = {"mastered_at": 0}
    assert not adaptive.review_due(lv, 0.5 * day)
    assert adaptive.review_due(lv, 1 * day)
    lv.update(reviews=1, reviewed_at=day)
    assert not adaptive.review_due(lv, 3 * day)
    assert adaptive.review_due(lv, 4 * day)
    lv.update(reviews=4)
    assert not adaptive.review_due(lv, 1000 * day)


def test_mistake_pattern():
    st = {"mistakes": {"forgot_carry": 3, "other": 1}, "mistakes_talked": {}}
    assert adaptive.mistake_pattern(st) == "forgot_carry"
    st["mistakes_talked"]["forgot_carry"] = 3
    assert adaptive.mistake_pattern(st) is None


def test_grades():
    assert grades.grade_from_school_year(0) == "k"
    assert grades.grade_from_school_year(3) == "g3"
    assert grades.grade_for_age(4) == "p4"
    assert grades.grade_for_age(9) == "g4"
    assert grades.in_band("g3", "g1", "g5") and not grades.in_band("g7", "g1", "g5")


# ---- learners -----------------------------------------------------------------

def test_learners_are_kept_and_switched(tmp_path):
    path = str(tmp_path / "learners.json")
    p = Progress(path)
    sofie = p.add("sofie", "g3")
    p.add("emil hansen", "g5")
    p.record(sofie, "math", "times", "t2", R)
    p.record(sofie, "math", "times", "t2", W, "neighbour_fact")
    p.save()
    q = Progress(path)
    assert q.learner()["name"] == "Emil Hansen"
    assert q.switch("SOFIE")["grade"] == "g3"
    st = q.state(q.learner(), "math", "times")
    assert st["levels"]["t2"] == {"tried": 2, "right": 1}
    assert st["mistakes"] == {"neighbour_fact": 1}
    assert q.switch("nobody") is None


def test_due_reviews(tmp_path):
    p = Progress(str(tmp_path / "l.json"))
    ln = p.add("ida", "g3")
    p.set_level(ln, "math", "times", "t3", mastered="t2")
    assert p.due(ln, "math") == []
    assert p.due(ln, "math", now=time.time() + 2 * 86400) == [("times", "t2")]


# ---- curriculum -----------------------------------------------------------------

def test_example_curriculum_is_whole():
    assert check_curriculum(join(EXAMPLE, "curriculum"), [Capitals()]) == []
    cur = curriculum.load(join(EXAMPLE, "curriculum"), [Capitals()])
    assert cur.levels_for("g5") == ["capitals/europe"]
    assert [g.activity for g in cur.activities_for("g5")] == ["activity_map"]


def test_curriculum_problems_are_found():
    e = capitals()
    e.levels = [Level("europe", "g5", e.levels[1].params), Level("nordic", "g3", e.levels[0].params),
                Level("odd", "g4", {"colour": "red"})]
    cur = curriculum.Curriculum({"g3": [curriculum.Goal("x", "g3", practise=["capitals/none"]),
                                        curriculum.Goal("y", "g3", kind="practical")]})
    found = " | ".join(curriculum.problems(cur, [e]))
    assert "grades go down" in found
    assert "unknown knobs" in found
    assert "no level 'none'" in found
    assert "needs an activity" in found


# ---- speech -------------------------------------------------------------------

def test_options_and_fields():
    rng = random.Random(1)
    assert expand_options("(hi|hello) there", rng) in ("hi there", "hello there")
    r = Renderer("da-DK", [], rng=rng)
    assert r.fill("{Name} har {n}", {"name": "sofie", "n": 3}) == "Sofie har 3"
    assert r.join(["Sofie", "Emil", "Ida"]) == "Sofie, Emil og Ida"


def test_teacher_dialogs_come_first_and_core_fills_in():
    r = Renderer("da-DK", [join(EXAMPLE, "locale")])
    assert r.line("topic_capitals") == "hovedstæder"     # the teacher's own
    assert r.has("praise_short")                         # teacher-core's
    assert Renderer("da", []).has("praise_short")        # "da" finds da-DK
    assert Renderer("fr-FR", []).has("praise_short")     # falls back to English


def test_not_the_same_line_twice():
    r = Renderer("da-DK", [], rng=random.Random(3))
    lines = [r.line("right", {"answer": 4}) for _ in range(20)]
    assert all(a != b for a, b in zip(lines, lines[1:]))


def test_commands():
    a = AnswerReader("da-DK", lambda u, p, lang: u)
    assert a.read("giv mig et hint") == ("command", "hint")
    assert a.read("jeg ved det ikke") == ("command", "dont_know")
    assert a.read("stop") == ("command", "stop")
    assert a.read("sig det igen") == ("command", "repeat")
    assert a.read("København") == ("answer", "København")
    assert AnswerReader("en-US", lambda u, p, lang: None).read("hmm") == ("nothing", None)


def test_or_next_to_and():
    r = Renderer("da-DK", [])
    assert r.join(["Sofie", "Emil", "Ida"]) == "Sofie, Emil og Ida"
    assert r.join(["lyden", "ordene", "svaret"], "or") == "lyden, ordene eller svaret"
    assert Renderer("fr-FR", []).join(["a", "b"], "or") == "a ou b"


def test_true_and_false_answer_a_yes_no_question():
    from ovos_teacher_core.engine import Problem
    p = Problem("is_it", {}, "yes", choices=["yes", "no"])
    da = AnswerReader("da-DK", lambda u, pr, l: None)
    assert da.read("rigtigt", p) == ("answer", "yes")
    assert da.read("det er ikke rigtigt", p) == ("answer", "no")
    assert da.read("falsk", p) == ("answer", "no")
    assert da.read("ja", p) == ("answer", "yes")
    en = AnswerReader("en-US", lambda u, pr, l: None)
    assert en.read("That's right!", p) == ("answer", "yes")
    assert en.read("not true", p) == ("answer", "no")
    assert en.read("let's do it") == ("command", "yes")     # phrases with ' match too
    # no yes/no question: "rigtigt" is not an answer of its own
    assert da.read("rigtigt") == ("nothing", None)


def test_check_engine_loads_levels_from_the_curriculum():
    e = Capitals()
    e.levels = []
    assert check_engine(e, seeds=5)[0].startswith("capitals: no levels")
    assert check_engine(e, seeds=5, curriculum=join(EXAMPLE, "curriculum")) == []


def test_a_time_said_in_portuguese_is_not_stop():
    # "quinze para as três" is a quarter to three – "para" alone must not end the lesson
    for lang in ("pt-BR", "pt-PT"):
        a = AnswerReader(lang, lambda u, p, l: u)
        assert a.read("quinze para as três") == ("answer", "quinze para as três")
        assert a.read("quero parar") == ("command", "stop")
        assert a.read("pare") == ("command", "stop")


# ---- the test helpers themselves ----------------------------------------------

def test_example_engine_passes_the_checks():
    e = capitals()
    assert check_engine(e) == []
    assert check_dialogs([e], join(EXAMPLE, "locale"), ["en-US", "da-DK"]) == []
    assert check_locale(join(EXAMPLE, "locale"), ["en-US", "da-DK"]) == []


EMKAY_LANGS = ["en-US", "da-DK", "ca-ES", "de-DE", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
               "pt-BR", "pt-PT", "sv-SE"]


def test_core_locale_is_whole():
    """The shared words are there in every Emkay language, with the same fields."""
    assert check_locale(CORE_LOCALE, EMKAY_LANGS) == []
    import json
    keys = set(json.load(open(join(CORE_LOCALE, "en-US", "controlpanel.json"), encoding="utf-8")))
    for lang in EMKAY_LANGS:
        page = json.load(open(join(CORE_LOCALE, lang, "controlpanel.json"), encoding="utf-8"))
        assert set(page) == keys, lang


def test_a_broken_engine_is_caught():
    e = capitals()
    real = e.make

    def broken(params, rng):
        p = real(params, random.Random())   # ignores the seed
        p.answer = "atlantis"
        return p
    e.make = broken
    found = " | ".join(check_engine(e, seeds=5))
    assert "same seed" in found


# ---- the control panel ----------------------------------------------------------

def test_example_control_panel_is_up_to_date():
    import json
    from ovos_teacher_core.controlpanel import build
    page, texts = build(EXAMPLE)
    with open(join(EXAMPLE, "controlpanel.json"), encoding="utf-8") as f:
        assert json.load(f) == page, "run: python -m ovos_teacher_core.controlpanel examples/capitals"
    assert {"teacher.learners", "capitals.title"} <= set(texts["da-DK"])
    assert not any("{bus}" in json.dumps(b) for b in page["blocks"])


# ---- the board ------------------------------------------------------------------

def test_board_keeps_the_working():
    from ovos_teacher_core.board import KEEP, Board, svg
    b = Board("37 + 31 = ?")
    b.write("37 + 31 = ?")            # the title is not written twice
    b.write("30 + 30 = 60")
    b.write("30 + 30 = 60")           # nor the same line twice in a row
    b.write("7 + 1 = ?")
    snap = b.snapshot()
    assert snap == {"title": "37 + 31 = ?", "lines": ["30 + 30 = 60", "7 + 1 = ?"], "asking": True,
                    "current": "7 + 1 = ?", "drawing": None, "step": -1, "ask_step": None, "solving": False}
    assert b.snapshot(current="37 + 31 = ?")["current"] == "37 + 31 = ?"   # said, though not written twice
    for i in range(10):
        b.write(f"line {i}")
    assert len(b.snapshot()["lines"]) == KEEP
    picture = svg({"title": "a < b & c", "lines": ["x"], "asking": False})
    assert picture.startswith("<svg") and "a &lt; b &amp; c" in picture


def test_written_form_uses_its_own_dialog_or_the_same_sentence(tmp_path):
    loc = tmp_path / "da-DK"
    loc.mkdir()
    (loc / "step_add.dialog").write_text("{a} plus {b} er {s}.\n")
    (loc / "write_step_add.dialog").write_text("{a} + {b} = {s}\n")
    (loc / "step_say.dialog").write_text("Så er det {s}.\n")
    words = {4: "fire", 3: "tre", 7: "syv"}
    r = Renderer("da-DK", [str(tmp_path)], say_value=lambda v, f, l: words.get(v))
    assert r.pair("step_add", {"a": 4, "b": 3, "s": 7}) == ("fire plus tre er syv.", "4 + 3 = 7")
    assert r.pair("step_say", {"s": 7}) == ("Så er det syv.", "Så er det 7.")


def test_yes_and_no_answer_a_yes_no_question():
    from ovos_teacher_core.engine import CHOICE, Problem
    from ovos_teacher_core.speech import AnswerReader
    reader = AnswerReader("da-DK", None, [])
    p = Problem(question="prime", data={}, answer="no", kind=CHOICE, choices=["yes", "no"])
    assert reader.read("nej", p) == ("answer", "no")
    assert reader.read("ja", p) == ("answer", "yes")
    assert reader.read("ja") == ("command", "yes")


def test_a_step_for_adults_on_the_grade_ladder():
    from ovos_teacher_core.grades import GRADE_IDS, grade_for_age, in_band
    assert GRADE_IDS[-1] == "a" and GRADE_IDS[-2] == "g10"
    assert grade_for_age(15) == "g10" and grade_for_age(16) == "g10"
    assert grade_for_age(17) == "a" and grade_for_age(45) == "a"
    assert in_band("a", "g8", "a") and not in_band("a", "g1", "g10")
    assert in_band("a", "a", "a") and not in_band("g10", "a", "a")   # an engine for adults only
    assert Renderer("da-DK", []).line("grade_a") == "voksen"
