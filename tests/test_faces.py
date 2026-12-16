"""The face's expressions: at a lesson's moments, short, and never where they don't belong."""
from os.path import dirname, join

from ovos_bus_client.message import Message

from examples.capitals.engine import Capitals
from ovos_teacher_core import curriculum, faces
from ovos_teacher_core.engine import Check, Verdict
from ovos_teacher_core.lesson import Lesson, Quiz, Session, Teacher
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.safety import Safety
from ovos_teacher_core.speech import AnswerReader, Renderer
from test_skill import set_lang, skill  # noqa: F401 – the fixture

EXAMPLE = join(dirname(dirname(__file__)), "examples", "capitals")


def teacher(tmp_path, own=None, calm=False, no_faces=False, count=3, engine=None):
    progress = Progress(str(tmp_path / "l.json"), owner="capitals")
    learner = progress.add("sofie", "g5")
    progress.set_calm(learner, calm)
    progress.set_faces(learner, not no_faces)
    engine = engine or curriculum.load_levels(Capitals(), join(EXAMPLE, "curriculum"))
    r = Renderer("en-US", [join(EXAMPLE, "locale")])
    t = Teacher("capitals", {"capitals": engine}, r, AnswerReader("en-US", lambda u, p, l: u), progress,
                practice_count=count, safety=Safety("en-US", "DK"), faces=own or {})
    return t, progress, learner


def play(session, answer):
    turns = [session.start()]
    for _ in range(80):
        if turns[-1].done:
            break
        turns.append(session.respond(answer(session)))
    return turns


def right(s):
    return str(s.last_problem.answer)


def shown(turns):
    """[(line, face name)] for every line that got a face."""
    return [(line, b["face"]["name"]) for t in turns for line, b in zip(t.lines, t.boards)
            if b and b.get("face")]


def test_right_answers_a_run_and_a_finished_lesson(tmp_path):
    t, _, learner = teacher(tmp_path)
    turns = play(Lesson(t, learner, "capitals"), right)
    got = [name for _, name in shown(turns)]
    assert got.count("happy") >= 1 and "proud" in got
    assert got[-1] == "proud"                          # the lesson finished
    assert "sad" not in got
    assert len(got) < sum(len(tt.lines) for tt in turns) / 2    # not a face for every line


def test_a_wrong_answer_gets_thinking_along_never_sad(tmp_path):
    t, _, learner = teacher(tmp_path, count=1)
    got = [name for _, name in shown(play(Lesson(t, learner, "capitals", mode="quick"), lambda s: "Atlantis"))]
    assert "pondering" in got and "sad" not in got and "proud" in got


def test_nearly_right_is_almost(tmp_path):
    class Nearly(Capitals):
        def check(self, problem, given):
            if str(given) == "nearly":
                return Check(Verdict.NEARLY)
            return super().check(problem, given)

    engine = curriculum.load_levels(Nearly(), join(EXAMPLE, "curriculum"))
    t, _, learner = teacher(tmp_path, count=1, engine=engine)
    script = iter(["nearly"])
    got = [n for _, n in shown(play(Lesson(t, learner, "capitals", mode="quick"), lambda s: next(script, right(s))))]
    assert got[0] == "almost"


def test_a_hint_looks_up_and_a_break_is_sleepy(tmp_path):
    t, _, learner = teacher(tmp_path, count=1)
    script = iter(["hint", "I need a break", "ready"])
    got = [n for _, n in shown(play(Lesson(t, learner, "capitals", mode="quick"), lambda s: next(script, right(s))))]
    assert "look-up" in got and "sleepy" in got


def test_dont_know_has_no_face_of_its_own(tmp_path):
    t, _, learner = teacher(tmp_path, count=1)
    got = [n for _, n in shown(play(Lesson(t, learner, "capitals", mode="quick"), lambda s: "I don't know"))]
    assert got == ["proud"]                            # only the lesson finished


def test_calm_mode_only_happy_the_same_each_time_and_shorter(tmp_path):
    t, _, learner = teacher(tmp_path, calm=True, count=3)
    script = iter(["Atlantis", "hint"])
    turns = play(Lesson(t, learner, "capitals"), lambda s: next(script, right(s)))
    exprs = [b["face"] for tt in turns for b in tt.boards if b and b.get("face")]
    assert exprs and {e["name"] for e in exprs} == {"happy"}
    assert all(e["seconds"] <= faces.CALM_SECONDS for e in exprs)


def test_a_learner_can_have_them_off(tmp_path):
    t, progress, learner = teacher(tmp_path, no_faces=True)
    assert learner["no_faces"] is True
    assert shown(play(Lesson(t, learner, "capitals"), right)) == []
    progress.set_faces(learner, True)
    assert "no_faces" not in learner


def test_the_safety_layer_never_shows_one(tmp_path):
    t, _, learner = teacher(tmp_path)
    turns = play(Lesson(t, learner, "capitals"), lambda s: right(s) if s.total < 2 else "my dad hits me")
    last = turns[-1]
    assert last.done and all(not (b or {}).get("face") for b in last.boards)


def test_a_quiz_starts_surprised_but_not_in_calm_mode(tmp_path):
    t, progress, learner = teacher(tmp_path)
    other = progress.add("ida", "g4")
    quiz = Quiz(t, [learner, other], "capitals", rounds=1)
    assert shown([quiz.start()])[0][1] == "surprised"
    calm_quiz = Quiz(t, [learner, other], "capitals", rounds=1)
    calm_quiz.calm = True
    assert all(n != "surprised" for _, n in shown([calm_quiz.start()]))


def test_a_teacher_has_its_own_faces(tmp_path):
    t, _, learner = teacher(tmp_path, own={"right": ("loving", 3), "streak": "loving", "done": None})
    got = [n for _, n in shown(play(Lesson(t, learner, "capitals"), right))]
    assert set(got) == {"loving"}                      # and nothing when the lesson is done


def test_for_moment_and_calm_rules():
    assert faces.for_moment("right") == {"name": "happy", "seconds": 3}
    assert faces.for_moment("quiz", calm=True) is None
    assert faces.for_moment("streak", calm=True) == {"name": "happy", "seconds": faces.CALM_SECONDS}
    assert faces.for_moment("hint", {"hint": "look-left"}) == {"name": "look-left"}
    assert faces.calm({"name": "loving", "seconds": 3}) is None
    assert faces.data(None) is None


def test_the_skill_sends_it_after_its_line(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    order = []
    monkeypatch.setattr(skill, "say", lambda text, *a, **k: order.append(("say", text)))
    skill.bus.on(faces.MESSAGE, lambda m: order.append(("face", m.data)))

    class Show(Session):
        def _run(self):
            self.say("right", {"answer": "Oslo"})
            self.face("proud", 3)
            self.say("bye", {})
            yield from ()

    skill.run(Show(skill._teacher()))
    assert [k for k, _ in order] == ["say", "face", "say"]
    assert order[1][1] == {"name": "proud", "seconds": 3}


def test_the_helper_and_the_control_panel(skill, monkeypatch):
    set_lang(skill, monkeypatch, "en-US")
    sent, got = [], []
    skill.bus.on(faces.MESSAGE, lambda m: sent.append(m.data))
    skill.bus.on("ovos.teacher.capitals.faces.response", lambda m: got.append(m.data["faces"]))
    skill.progress.add("ida", "g2")
    skill.progress.save()
    skill.face("proud", 3)
    assert sent == [{"name": "proud", "seconds": 3}]
    skill.handle_panel_faces(Message("ovos.teacher.capitals.faces", {"name": "Ida"}))
    assert got == [False]
    skill.face("proud", 3)
    assert len(sent) == 1                               # off for Ida
    skill.handle_panel_faces(Message("ovos.teacher.capitals.faces", {"name": "Ida"}))
    assert got == [False, True]
