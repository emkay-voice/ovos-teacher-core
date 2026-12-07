"""The engine contract, tried with two small engines that know no subject:
one with number answers, one with text answers."""
import pytest

from ovos_teacher_core.engine import (
    NUMBER, ORDER, TEXT, Check, Engine, Level, Param, Problem, Step, Verdict)


class Doubles(Engine):
    id = "doubles"
    grade_from, grade_to = "g1", "g3"
    params = [Param("max", "int", default=10, min=1, max=100)]
    levels = [Level("to_10", "g1", {"max": 10}), Level("to_50", "g2", {"max": 50})]

    def make(self, params, rng):
        n = rng.randint(2, params["max"])
        p = Problem(question="double", data={"n": n}, answer=2 * n, display=f"2 × {n} = ?",
                    steps=[Step("double_add", {"n": n, "answer": 2 * n}, ask=2 * n, ask_key="n_plus_n")],
                    hints=[Step("hint_double_add", {"n": n})])
        p.add_mistake(n, "forgot_to_double")
        p.add_mistake(2 * n + 1, "counted_on", nearly=True)
        return p


class Words(Engine):
    id = "words"
    grade_from, grade_to = "g2", "g4"
    params = [Param("words", "list")]
    levels = [Level("short", "g2", {"words": ["kat", "hund", "hest"]})]

    def make(self, params, rng):
        w = rng.choice(params["words"])
        return Problem(question="spell", data={"word": w}, answer=w, kind=TEXT)


def test_same_seed_same_problem():
    e = Doubles()
    assert e.generate("to_50", 7) == e.generate("to_50", 7)
    p = e.generate("to_10", 3)
    assert (p.engine, p.level, p.seed) == ("doubles", "to_10", 3)


def test_level_knobs_are_kept():
    e = Doubles()
    assert all(e.generate("to_10", s).data["n"] <= 10 for s in range(200))


def test_unknown_and_bad_knobs_are_refused():
    e = Doubles()
    e.levels = [Level("bad", "g1", {"max": 500}), Level("odd", "g1", {"colour": "red"})]
    with pytest.raises(ValueError):
        e.generate("bad", 1)
    with pytest.raises(ValueError):
        e.generate("odd", 1)


def test_check_right_wrong_nearly_mistake():
    e = Doubles()
    p = e.generate("to_10", 1)
    n = p.data["n"]
    assert e.check(p, 2 * n) == Check(Verdict.RIGHT)
    assert e.check(p, float(2 * n)).right
    assert e.check(p, n) == Check(Verdict.WRONG, "forgot_to_double")
    assert e.check(p, 2 * n + 1) == Check(Verdict.NEARLY, "counted_on")
    assert e.check(p, 999) == Check(Verdict.WRONG)
    assert e.check(p, None) == Check(Verdict.WRONG)


def test_a_mistake_that_is_right_is_not_registered():
    p = Problem(question="q", data={}, answer=4)
    p.add_mistake(4, "oops")
    assert p.mistakes == {}


def test_text_answers():
    e = Words()
    p = Problem(question="spell", data={}, answer="Hest", kind=TEXT, accepted=["hesten"])
    assert e.check(p, " hest! ").right
    assert e.check(p, "HESTEN").right
    assert e.check(p, "hets").verdict == Verdict.NEARLY      # two letters swapped
    assert e.check(p, "heste").verdict == Verdict.NEARLY     # one letter too many
    assert e.check(p, "ko").verdict == Verdict.WRONG
    short = Problem(question="spell", data={}, answer="kat", kind=TEXT)
    assert e.check(short, "kar").verdict == Verdict.WRONG    # too short to be "nearly"


def test_order_answers():
    e = Words()
    p = Problem(question="order", data={}, answer=[1, 2, 3, 4], kind=ORDER)
    assert e.check(p, [1, 2, 3, 4]).right
    assert e.check(p, [1, 3, 2, 4]).verdict == Verdict.NEARLY
    assert e.check(p, [4, 3, 2, 1]).verdict == Verdict.WRONG


def test_problem_round_trip():
    e = Doubles()
    p = e.generate("to_50", 11)
    q = Problem.from_dict(p.to_dict())
    assert q == p
    assert e.check(q, p.answer).right
    assert q.kind == NUMBER
