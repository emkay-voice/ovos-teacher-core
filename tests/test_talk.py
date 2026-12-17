"""A talk, where nobody is right or wrong – and the board's note and sources."""
import os

import pytest

from ovos_teacher_core.board import Board, svg
from ovos_teacher_core.engine import CHOICE, Engine, Level, Problem, Step
from ovos_teacher_core.lesson import Talk, TalkReader, Teacher
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.speech import AnswerReader, Renderer

TEXTS = {
    "topic_secrets.dialog": "good and bad secrets",
    "talk_secrets_1.dialog": "A good secret is a surprise.",
    "talk_secrets_2.dialog": "A bad secret makes you sad or scared.",
    "close_secrets_1.dialog": "You may always tell a bad secret.",
    "q_sad_secret.dialog": "A grown-up asks you to keep a secret that makes you sad. Tell or keep it?",
    "q_party.dialog": "Mum's birthday present is a surprise. Tell or keep it?",
    "step_why_tell.dialog": "A secret that makes you sad may always be told.",
    "step_why_keep.dialog": "A surprise is a good secret – keep it until the party.",
    "opt_tell.voc": "tell\ni would tell\ntell someone",
    "opt_keep.voc": "keep\nkeep it\ni would keep it",
    "opt_no.voc": "no\nnobody's fault",
    "opt_move.voc": "a little break where you move",
}


@pytest.fixture
def words(tmp_path):
    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    for name, text in TEXTS.items():
        (d / name).write_text(text + "\n")
    return str(tmp_path / "locale")


class Secrets(Engine):
    id = "secrets"


def questions():
    return [Problem("sad_secret", {}, "tell", kind=CHOICE, choices=["tell", "keep"], steps=[Step("why_tell", {})]),
            Problem("party", {}, "keep", kind=CHOICE, choices=["tell", "keep"], steps=[Step("why_keep", {})])]


def talk(words, tmp_path, calm=False, sources=None, seed=1):
    progress = Progress(str(tmp_path / "l.json"), owner="rights")
    learner = progress.add("sofie", "g2")
    progress.set_calm(learner, calm)
    t = Teacher("rights", {"secrets": Secrets()}, Renderer("en-US", [words]),
                AnswerReader("en-US", None, [words]), progress)
    covered = []
    ts = Talk(t, learner, "secrets", covered=lambda ln, topic: covered.append(topic),
              questions=questions(), sources=sources, seed=seed)
    return ts, covered, learner


def run(ts, answers):
    answers = iter(answers)
    turns = [ts.start()]
    while not turns[-1].done:
        turns.append(ts.respond(next(answers, "I don't know")))
    return turns, [line for t in turns for line in t.lines]


def test_a_talk_goes_through_and_is_counted_but_nothing_said_is_kept(words, tmp_path):
    ts, covered, learner = talk(words, tmp_path)
    def answer(p):
        return "I would tell" if p.question == "sad_secret" else "the second one"
    answers = [answer(p) for p in ts.questions]
    turns, said = run(ts, answers)
    assert said[0] == "Let's talk about good and bad secrets, Sofie."
    assert "A bad secret makes you sad or scared." in said and "You may always tell a bad secret." in said
    assert said.count("Yes, that's how it is.") == 2
    assert covered == ["secrets"]
    assert learner.get("teachers") == {}                       # no answer, no right or wrong


def test_whatever_is_chosen_is_explained_kindly(words, tmp_path):
    ts, covered, _ = talk(words, tmp_path)
    wrong = [("keep" if p.answer == "tell" else "tell") for p in ts.questions]
    _, said = run(ts, wrong)
    assert said.count("That's a good thought. Here's what we know.") == 2
    assert "A secret that makes you sad may always be told." in said
    _, said = run(talk(words, tmp_path)[0], ["I don't know", "hmm hmm"] * 4)
    assert "That's fine. Let me tell you." in said


def test_stopped_half_way_or_by_the_safety_layer_is_never_counted(words, tmp_path):
    ts, covered, _ = talk(words, tmp_path)
    run(ts, ["stop"])
    assert covered == []
    ts, covered, _ = talk(words, tmp_path)
    turns, said = run(ts, ["someone touches me"])
    assert ts.safe_stopped and covered == [] and not any("Thank you for talking" in s for s in said)


def test_the_childs_own_words_come_first():
    reader = TalkReader("da-DK", None, [])
    p = Problem("q", {}, "no", kind=CHOICE, choices=["no", "yes"])
    assert reader.read("nej", p) == ("answer", "no")             # "nej" is a choice here, not a no
    assert reader.read("den første", p) == ("answer", "no")
    assert reader.read("den anden", p) == ("answer", "yes")
    assert reader.read("stop", p) == ("command", "stop")
    assert reader.read("jeg har brug for en pause", p) == ("command", "pause")


def test_the_longest_phrase_wins_also_against_a_break(words):
    reader = TalkReader("en-US", None, [words])
    p = Problem("q", {}, "move", kind=CHOICE, choices=["move", "no"])
    assert reader.read("a little break where you move", p) == ("answer", "move")
    assert reader.read("I need a break", p) == ("command", "pause")
    assert reader.read("it's nobody's fault", p) == ("answer", "no")


def test_said_tells_how_long_a_teacher_core_phrase_is():
    reader = AnswerReader("da-DK", None, [])
    assert reader.said("jeg har brug for en pause", "pause", core=True) == len("jeg har brug for en pause")
    assert reader.said("en lille pause hvor du rører dig", "pause", core=True) == len("pause")
    assert reader.said("syv", "pause", core=True) == 0


def test_a_calm_talk_has_its_own_plan(words, tmp_path):
    ts, _, _ = talk(words, tmp_path, calm=True)
    turns, said = run(ts, ["tell", "keep"])
    assert "First: I tell you about good and bad secrets." in said
    assert "Then: 2 questions." in said and "Last one. Then we stop." in said
    plans = [b["plan"] for t in turns for b in t.boards if b.get("plan")]
    assert plans[0]["steps"] == ["Talk", "Questions", "Done"] and plans[-1]["at"] == 2


def test_a_line_shows_its_source_small_under_it(words, tmp_path):
    src = {"talk_secrets_2": [{"name": "Børns Vilkår", "title": "Hemmeligheder", "url": "https://bornsvilkar.dk",
                               "checked": "2026-12-08"}]}
    ts, _, _ = talk(words, tmp_path, sources=src.get)
    turns, said = run(ts, ["tell", "keep"])
    board = [b for t in turns for b in t.boards if b.get("source")][0]
    assert board["source_label"] == "Source: Børns Vilkår" and board["current"] == "A bad secret makes you sad or scared."
    assert "Source: Børns Vilkår" in svg(board) and "Source: Børns Vilkår" not in board["lines"]
    assert "What I told you comes from Børns Vilkår." in said


def test_a_note_stays_on_the_board():
    b = Board("7 + 5 = ?")
    b.note = "Not reviewed yet"
    for i in range(10):
        b.write(f"line {i}")
    b.clear("8 + 1 = ?")
    snap = b.snapshot()
    assert snap["note"] == "Not reviewed yet" and "Not reviewed yet" not in snap["lines"]
    assert "Not reviewed yet" in svg(snap)


class Listed(Engine):
    """A talk-teacher's engine: one level listing all its questions (#46)."""
    id = "secrets"
    levels = [Level("all", "g2", {"questions": ["sad_secret", "party"]})]

    def problem(self, question, rng=None):
        return {p.question: p for p in questions()}[question]


def test_a_talk_asks_every_question_of_the_topic_by_default(words, tmp_path):
    progress = Progress(str(tmp_path / "l.json"), owner="rights")
    learner = progress.add("sofie", "g2")
    t = Teacher("rights", {"secrets": Listed()}, Renderer("en-US", [words]),
                AnswerReader("en-US", None, [words]), progress)
    ts = Talk(t, learner, "secrets")
    assert sorted(p.question for p in ts.questions) == ["party", "sad_secret"]
    ts = Talk(t, learner, "secrets", questions=questions()[:1])        # questions= still decides
    assert [p.question for p in ts.questions] == ["sad_secret"]


def test_fields_every_text_of_a_talk_can_use(words, tmp_path):
    """#45: the country's emergency number in a text, said digit by digit and written as a number."""
    from ovos_teacher_core.speech import Said
    d = os.path.join(words, "en-US")
    with open(os.path.join(d, "talk_secrets_2.dialog"), "w") as f:
        f.write("If someone is in danger, call {emergency}.\n")
    with open(os.path.join(d, "q_party.dialog"), "w") as f:
        f.write("A surprise for mum – or call {emergency}?\n")
    progress = Progress(str(tmp_path / "l.json"), owner="rights")
    t = Teacher("rights", {"secrets": Secrets()}, Renderer("en-US", [words]),
                AnswerReader("en-US", None, [words]), progress)
    ts = Talk(t, progress.add("sofie", "g2"), "secrets", questions=questions(),
              fill={"emergency": Said.number("112")})
    turns, said = run(ts, [])
    assert "If someone is in danger, call 1 1 2." in said
    assert "A surprise for mum – or call 1 1 2?" in said
    written = [line for tn in turns for b in tn.boards if b for line in b["lines"]]
    assert any("call 112" in line for line in written)


def test_check_dialogs_knows_the_fields_every_text_has(tmp_path):
    from ovos_teacher_core.testing import check_dialogs

    class Burns(Engine):
        id = "burns"
        levels = [Level("one", "g2", {})]

        def make(self, params, rng):
            return Problem("burn", {}, "call", kind=CHOICE, choices=["call", "wait"])

    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    (d / "q_burn.dialog").write_text("A big burn – call {emergency}?\n")
    (d / "topic_burns.voc").write_text("burns\n")
    (d / "topic_burns.dialog").write_text("burns\n")
    assert check_dialogs([Burns()], str(tmp_path / "locale"), ["en-US"]) == \
        ["en-US: q_burn.dialog asks for ['emergency'] that burns doesn't give"]
    assert check_dialogs([Burns()], str(tmp_path / "locale"), ["en-US"], fields=["emergency"]) == []


def test_the_plain_reader_hears_a_choice_from_the_teachers_opt_vocs(tmp_path):
    """#50: "only the pepper" is jumps_pepper, "the salt and the pepper" jumps_both."""
    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    (d / "opt_jumps_pepper.voc").write_text("the pepper\nonly the pepper\nthe pepper jumps\n")
    (d / "opt_jumps_both.voc").write_text("both\nthe salt and the pepper\nboth of them\n")
    (d / "opt_nothing.voc").write_text("nothing\nnothing happens\nneither\n")
    r = AnswerReader("en-US", None, [str(tmp_path / "locale")])
    p = Problem("pepper", {}, "jumps_pepper", kind=CHOICE, choices=["jumps_pepper", "jumps_both", "nothing"])
    assert r.read("only the pepper", p) == ("answer", "jumps_pepper")
    assert r.read("the salt and the pepper", p) == ("answer", "jumps_both")
    assert r.read("I think nothing happens", p) == ("answer", "nothing")
    assert r.read("the second one", p) == ("answer", "jumps_both")
    assert r.read("hint", p) == ("command", "hint")
    assert r.read("stop", p) == ("command", "stop")


def test_check_choices_finds_a_choice_without_its_voc(tmp_path):
    from ovos_teacher_core.testing import check_choices

    class Pepper(Engine):
        id = "pepper"
        levels = [Level("one", "g2", {})]

        def make(self, params, rng):
            return Problem("pepper", {}, "jumps_pepper", kind=CHOICE, choices=["jumps_pepper", "nothing", "yes"])

    d = tmp_path / "locale" / "en-US"
    os.makedirs(d)
    (d / "opt_nothing.voc").write_text("nothing\n")
    assert check_choices([Pepper()], str(tmp_path / "locale"), ["en-US"]) == ["en-US: opt_jumps_pepper.voc is missing"]


def test_a_choice_named_outright_beats_the_nth_one(tmp_path):
    """Portuguese "segunda-feira" (Monday) holds "segunda" (the second one):
    the teacher's own reading of the answer wins when it is one of the choices."""
    days = ["sunday", "monday", "tuesday"]
    r = AnswerReader("pt-PT", lambda u, p, l: "monday" if "feira" in u else None, [str(tmp_path)])
    p = Problem("weekday", {}, "monday", kind=CHOICE, choices=days)
    assert r.read("segunda-feira", p) == ("answer", "monday")
    assert r.read("a segunda", p) == ("answer", "monday")        # the second one: still monday here
    p2 = Problem("weekday", {}, "tuesday", kind=CHOICE, choices=["tuesday", "sunday", "monday"])
    assert r.read("segunda-feira", p2) == ("answer", "monday")
    assert r.read("a segunda", p2) == ("answer", "sunday")       # no day named: the second one
