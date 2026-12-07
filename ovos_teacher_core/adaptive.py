"""Keeping a learner just at the edge of what they can.

* **Placement** – start at the hardest level whose grade is at or below the
  learner's grade; in the first round on a new engine, three right in a row
  without help moves straight up.
* **Up** after 4 of the last 5 right without help (the last two right),
  **down** after 2 wrong in a row.
* **Mastery** – a level is mastered when the learner moves up from it.
* **Review** – mastered levels come back after 1, 3, 7 and 21 days.
* **Mistake patterns** – the same typical mistake 3 times since it was last
  talked about is worth practising on its own.

The numbers live here, in one place.
"""
from typing import List, Optional

from .engine import Engine
from .grades import grade_index

UP_WINDOW = 5         # look at the last 5 answers on a level ...
UP_NEEDED = 4         # ... 4 of them right without help moves up
DOWN_AFTER = 2        # this many wrong in a row moves down
PLACEMENT_RUN = 3     # right in a row, first time on an engine, moves up
REVIEW_DAYS = [1, 3, 7, 21]
MISTAKE_PATTERN = 3   # the same mistake this many times is a pattern

RIGHT = "right"                  # right first time, no help
RIGHT_WITH_HELP = "right_help"   # right after a hint or a second try
WRONG = "wrong"


def start_level(engine: Engine, grade: str) -> str:
    chosen = engine.levels[0].id
    for lvl in engine.levels:
        if grade_index(lvl.grade) <= grade_index(grade):
            chosen = lvl.id
    return chosen


def is_right(result: str) -> bool:
    return result in (RIGHT, RIGHT_WITH_HELP)


def move(results: List[str], placing: bool = False) -> Optional[str]:
    """"up", "down" or None, from the results on the current level."""
    if len(results) >= DOWN_AFTER and not any(is_right(r) for r in results[-DOWN_AFTER:]):
        return "down"
    if placing and len(results) >= PLACEMENT_RUN and all(r == RIGHT for r in results[-PLACEMENT_RUN:]):
        return "up"
    last = results[-UP_WINDOW:]
    clean = [r == RIGHT for r in last]
    if len(last) >= UP_WINDOW - 1 and sum(clean) >= UP_NEEDED and all(clean[-2:]):
        return "up"
    return None


def review_due(level_state: dict, now: float) -> bool:
    """Is a mastered level due for a review?"""
    if "mastered_at" not in level_state:
        return False
    n = level_state.get("reviews", 0)
    if n >= len(REVIEW_DAYS):
        return False
    since = level_state.get("reviewed_at", level_state["mastered_at"])
    return now >= since + REVIEW_DAYS[n] * 86400


def mistake_pattern(engine_state: dict) -> Optional[str]:
    """The mistake to talk about, if one keeps coming back."""
    counts = engine_state.get("mistakes", {})
    seen = engine_state.get("mistakes_talked", {})
    worst = None
    for key, n in counts.items():
        if n - seen.get(key, 0) >= MISTAKE_PATTERN and (worst is None or n > counts[worst]):
            worst = key
    return worst
