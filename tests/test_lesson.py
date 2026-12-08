"""Lessons, played through as conversations with the capitals example."""
from helpers import make_teacher
from ovos_teacher_core import adaptive
from ovos_teacher_core.lesson import Homework, Lesson, Quiz

DANISH = {"copenhagen": "København", "oslo": "Oslo", "stockholm": "Stockholm", "helsinki": "Helsinki",
          "reykjavik": "Reykjavik", "berlin": "Berlin", "paris": "Paris", "madrid": "Madrid",
          "rome": "Rom", "warsaw": "Warszawa", "amsterdam": "Amsterdam", "london": "London"}


def play(session, answer, limit=200):
    """Run a session, answering each question with answer(session)."""
    said = []
    turn = session.start()
    for _ in range(limit):
        said += turn.lines
        if session.done:
            return said
        turn = session.respond(answer(session))
    raise AssertionError("the session never ended")


def test_lesson_shows_does_together_and_practises(tmp_path):
    t = make_teacher(tmp_path)
    learner = t.progress.add("sofie", "g3")
    lesson = Lesson(t, learner, "capitals")
    assert lesson.phases == ["show", "together", "practise"]
    said = play(lesson, lambda s: DANISH[s.last_problem.answer])
    text = " ".join(said)
    assert "Hovedstaden i" in text            # the worked example
    assert lesson.total == 6 and lesson.right == 6
    assert "6 ud af 6" in text or "Seks ud af seks" in text or "6 ud af 6 rigtige" in text
    st = t.progress.state(learner, "capitals", "capitals")
    assert st["level"] == "europe"            # placed up after a clean run
    assert st["levels"]["nordic"]["mastered_at"]


def test_wrong_twice_explains_and_moves_down(tmp_path):
    t = make_teacher(tmp_path, count=4)
    learner = t.progress.add("emil", "g5")
    lesson = Lesson(t, learner, "capitals")
    assert lesson.level == "europe"
    said = play(lesson, lambda s: "Paris" if s.last_problem.answer != "paris" else "Rom")
    text = " ".join(said)
    assert "Prøv igen" in text or "Hvad tror du så" in text or "forsøg mere" in text
    assert lesson.right == 0
    assert t.progress.state(learner, "capitals", "capitals")["level"] == "nordic"


def test_hint_and_dont_know(tmp_path):
    t = make_teacher(tmp_path, count=2)
    learner = t.progress.add("ida", "g3")
    lesson = Lesson(t, learner, "capitals", mode="quick")
    answers = iter(["giv mig et hint", "ved ikke", "jeg ved det ikke"])
    said = play(lesson, lambda s: next(answers))
    text = " ".join(said)
    assert "største by" in text                # the hint
    assert "Hovedstaden i" in text             # explained
    assert lesson.right == 0 and lesson.total == 2


def test_silence_pauses_and_stop_stops(tmp_path):
    t = make_teacher(tmp_path)
    learner = t.progress.add("ida", "g3")
    lesson = Lesson(t, learner, "capitals", mode="quick")
    said = play(lesson, lambda s: None)
    assert any("pause" in line for line in said)
    lesson = Lesson(t, learner, "capitals", mode="quick")
    lesson.start()
    turn = lesson.respond("stop")
    assert lesson.done and not turn.expect


def test_a_known_level_skips_the_example(tmp_path):
    t = make_teacher(tmp_path, count=1)
    learner = t.progress.add("ida", "g3")
    t.progress.record(learner, "capitals", "capitals", "nordic", adaptive.RIGHT)
    assert Lesson(t, learner, "capitals").phases == ["together", "practise"]
    t.explain = "short"
    assert Lesson(t, learner, "capitals").phases == ["practise"]


def test_review_passes_and_fails(tmp_path):
    t = make_teacher(tmp_path, count=4)
    learner = t.progress.add("ida", "g3")
    t.progress.set_level(learner, "capitals", "capitals", "europe", mastered="nordic")
    lesson = Lesson(t, learner, "capitals", level="nordic", mode="review")
    play(lesson, lambda s: DANISH[s.last_problem.answer])
    lv = t.progress.state(learner, "capitals", "capitals")["levels"]["nordic"]
    assert lv["reviews"] == 1
    lesson = Lesson(t, learner, "capitals", level="nordic", mode="review")
    play(lesson, lambda s: "Paris")
    assert "mastered_at" not in t.progress.state(learner, "capitals", "capitals")["levels"]["nordic"]


def test_homework_explains_then_offers_one_together(tmp_path):
    t = make_teacher(tmp_path)
    p = t.engines["capitals"].generate("nordic", 3)
    hw = Homework(t, "capitals", p)
    answers = iter(["ja", "København", "Oslo", "Stockholm", "Helsinki", "Reykjavik"])
    said = play(hw, lambda s: DANISH[s.last_problem.answer] if s.last_problem is not p else next(answers))
    assert any("Hovedstaden i" in line for line in said)


def test_quiz_takes_turns_and_names_a_winner(tmp_path):
    t = make_teacher(tmp_path)
    a, b = t.progress.add("sofie", "g3"), t.progress.add("emil", "g5")
    quiz = Quiz(t, [a, b], "capitals", rounds=2)
    turns = []

    def answer(s):
        who = turns[-1] if turns else None
        return DANISH[s.last_problem.answer] if who == "Sofie" else "Banan"

    turn = quiz.start()
    for _ in range(50):
        for line in turn.lines:
            if "Sofie" in line and ("tur" in line or "dig" in line):
                turns.append("Sofie")
            elif "Emil" in line and ("tur" in line or "dig" in line):
                turns.append("Emil")
        if quiz.done:
            break
        turn = quiz.respond(answer(quiz))
    assert quiz.score["Sofie"] == 4
    assert quiz.score["Emil"] == 0
    assert any("Sofie" in line and ("vinder" in line or "vinderen" in line) for line in turn.lines)


def test_every_line_has_its_board(tmp_path):
    t = make_teacher(tmp_path, count=2)
    learner = t.progress.add("sofie", "g3")
    lesson = Lesson(t, learner, "capitals")
    turn = lesson.start()
    while True:
        assert len(turn.boards) == len(turn.lines)
        if lesson.done:
            break
        problem_board = turn.boards[-1]
        assert problem_board["title"] == lesson.last_problem.display
        turn = lesson.respond(DANISH[lesson.last_problem.answer])
    assert turn.boards[0]["lines"]                # the end is written too


def test_the_board_follows_the_working(tmp_path):
    """While worked steps are said the board knows which step it is at, so a
    teacher can draw the working as it is written by hand."""
    t = make_teacher(tmp_path, count=1)
    learner = t.progress.add("sofie", "g3")
    lesson = Lesson(t, learner, "capitals")
    turn = lesson.start()
    shown = list(zip(turn.lines, turn.boards))
    question = next(b for line, b in shown if "?" in line)
    assert question["step"] == -1 and not question["solving"]      # first just the problem
    worked = next(b for line, b in shown if line.startswith("Hovedstaden i"))
    assert worked["step"] == 0
    assert turn.boards[-1]["step"] in (-1, 1) or turn.boards[-1]["solving"]


def test_the_board_names_the_line_being_said(tmp_path):
    t = make_teacher(tmp_path, count=2)
    learner = t.progress.add("sofie", "g3")
    lesson = Lesson(t, learner, "capitals")
    turn = lesson.start()
    while True:
        for said, board in zip(turn.lines, turn.boards):
            assert board["current"], said      # every line has its written form
        if lesson.done:
            break
        turn = lesson.respond(DANISH[lesson.last_problem.answer])


def test_explain_again_shows_it_whatever_the_level(tmp_path):
    t = make_teacher(tmp_path, count=2)
    learner = t.progress.add("emil", "g5")
    t.progress.record(learner, "capitals", "capitals", "europe", adaptive.RIGHT)
    assert Lesson(t, learner, "capitals").phases == ["together", "practise"]     # known: no example
    lesson = Lesson(t, learner, "capitals", mode="explain")
    assert lesson.phases == ["show", "together", "practise"] and lesson.count == 3
    said = play(lesson, lambda s: DANISH[s.last_problem.answer])
    assert "igen" in said[0]


def test_a_demo_shows_examples_and_asks_nothing(tmp_path):
    from ovos_teacher_core.lesson import Demo
    t = make_teacher(tmp_path)
    demo = Demo(t)
    turns, turn = [], demo.start()
    for _ in range(50):
        turns.append(turn)
        if demo.done:
            break
        turn = demo.respond(None)
    assert demo.done and not any(tn.expect for tn in turns)
    said = " ".join(line for tn in turns for line in tn.lines)
    assert "Emne 1 af 1" in said and "gennemgangen" in said
    assert t.progress.names() == []                      # nothing saved for anyone


def test_a_demo_of_one_topic_goes_through_every_level(tmp_path):
    from ovos_teacher_core.lesson import Demo
    t = make_teacher(tmp_path)
    engine = next(iter(t.engines.values()))
    demo = Demo(t, [engine.id])
    turn, said = demo.start(), []
    while True:
        said += turn.lines
        if demo.done:
            break
        turn = demo.respond(None)
    assert sum("Niveau" in line for line in said) == len(engine.levels)


def test_a_demo_stops(tmp_path):
    from ovos_teacher_core.lesson import Demo
    demo = Demo(make_teacher(tmp_path))
    demo.start()
    demo.stop()
    assert demo.done


def test_a_word_is_explained_and_an_example_shown(tmp_path):
    from ovos_teacher_core.lesson import Concept
    t = make_teacher(tmp_path)
    c = Concept(t, "capital", "capitals", "nordic")
    replies = iter(["ja", "nej"])                     # an example, yes; one more together, no
    said = play(c, lambda s: next(replies, "nej"))
    assert said[0].startswith("En hovedstad")
    assert any("Hovedstaden i" in line for line in said)


def test_a_child_is_never_stuck_on_what_is_not_understood(tmp_path):
    t = make_teacher(tmp_path)
    learner = t.progress.add("sofie", "g3")
    t.reader.parse_answer = lambda *a: None             # never an answer the teacher understands
    lesson = Lesson(t, learner, "capitals")
    said = play(lesson, lambda s: "blabla")
    assert lesson.done and said


def test_a_question_can_ask_for_an_answer_in_another_language_or_written(tmp_path):
    from ovos_teacher_core.lesson import Session

    class Ask(Session):
        def _run(self):
            kind, value = yield from self.ask("Hvad hedder hund på engelsk?", answer_lang="en-US", answer_mode="text")
            self.got = value

    s = Ask(make_teacher(tmp_path))
    turn = s.start()
    assert turn.expect and turn.answer_lang == "en-US" and turn.answer_mode == "text"


def test_lines_in_more_languages_are_written_without_marks():
    from ovos_teacher_core.speech import in_lang, parts, plain
    line = f"Hund hedder {in_lang('dog', 'en-US')} på engelsk."
    assert plain(line) == "Hund hedder dog på engelsk."
    assert parts(line) == [("Hund hedder", None), ("dog", "en-US"), ("på engelsk.", None)]
    assert parts(["Sig", ("Hund", "de-DE"), "igen"], "da-DK") == [("Sig", "da-DK"), ("Hund", "de-DE"), ("igen", "da-DK")]


def test_punctuation_after_another_language_goes_with_it():
    from ovos_teacher_core.speech import parts
    assert parts("Hvad betyder <lang=en-US>dog</lang>?") == [("Hvad betyder", None), ("dog?", "en-US")]
    assert parts("Ja, <lang=de-DE>für</lang>! Godt, at du blev ved.") == [
        ("Ja,", None), ("für!", "de-DE"), ("Godt, at du blev ved.", None)]
    assert parts("<lang=en-US>dog</lang> – <lang=de-DE>Hund</lang>.") == [("dog –", "en-US"), ("Hund.", "de-DE")]


def test_without_a_screen_levels_that_need_one_are_left_out(tmp_path):
    from ovos_teacher_core.lesson import Lesson
    t = make_teacher(tmp_path)
    eng = t.engines["capitals"]
    first, second = eng.levels[0], eng.levels[1]
    second.screen = True
    try:
        learner = t.progress.add("emil", "g5")
        t.screen = False
        lesson = Lesson(t, learner, "capitals", level=second.id)
        assert lesson.level == first.id and lesson.left_out          # the nearest one without a picture
        lines = lesson.start().lines
        assert any("skærm" in line for line in lines)                 # said once …
        again = Lesson(t, learner, "capitals", level=second.id)
        assert not any("skærm" in line for line in again.start().lines)   # … not every lesson
        assert lesson._usable(first.id, +1) != second.id
        t.screen = True
        assert Lesson(t, learner, "capitals", level=second.id).level == second.id
    finally:
        second.screen = False
