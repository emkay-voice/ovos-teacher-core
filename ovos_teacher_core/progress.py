"""Learners and their progress, kept on the device as JSON.

One file holds the learners of every teacher on the device, so a child is
the same child in maths and in spelling:

    {"current": "sofie",
     "learners": {"sofie": {"name": "Sofie", "grade": "g3",
       "teachers": {"math": {"times_tables": {
           "level": "tables_3_4",
           "levels": {"tables_2_5_10": {"tried": 12, "right": 11,
                                        "mastered_at": 1765000000, "reviews": 1}},
           "mistakes": {"neighbour_fact": 3}, "mistakes_talked": {},
           "last_seen": 1765090000}}}}}}

Nothing leaves the device. The format is plain so My Emkay can sync it later.
"""
import json
import os
import time
from typing import List, Optional, Tuple

from . import adaptive


def _key(name: str) -> str:
    return " ".join(name.strip().lower().split())


def default_path() -> str:
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "ovos-teacher-core", "learners.json")


class Progress:
    def __init__(self, path: Optional[str] = None):
        self.path = path or default_path()
        self.data = {"current": None, "learners": {}}
        if os.path.isfile(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                pass

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    # ---- learners ------------------------------------------------------
    def learner(self, name: Optional[str] = None) -> Optional[dict]:
        name = name or self.data.get("current")
        return self.data["learners"].get(_key(name)) if name else None

    def names(self) -> List[str]:
        return [l["name"] for l in self.data["learners"].values()]

    def add(self, name: str, grade: str) -> dict:
        learner = {"name": " ".join(w.capitalize() for w in name.split()), "grade": grade, "teachers": {}}
        self.data["learners"][_key(name)] = learner
        self.data["current"] = _key(name)
        return learner

    def switch(self, name: str) -> Optional[dict]:
        """Make a known learner the current one ("it's Sofie now")."""
        if _key(name) in self.data["learners"]:
            self.data["current"] = _key(name)
            return self.learner()
        return None

    def set_grade(self, learner: dict, grade: str):
        learner["grade"] = grade

    # ---- one engine of one teacher --------------------------------------
    def state(self, learner: dict, teacher: str, engine: str) -> dict:
        t = learner.setdefault("teachers", {}).setdefault(teacher, {})
        return t.setdefault(engine, {"level": None, "levels": {}, "mistakes": {}, "mistakes_talked": {}})

    def record(self, learner, teacher, engine, level, result: str, mistake: Optional[str] = None):
        st = self.state(learner, teacher, engine)
        lv = st["levels"].setdefault(level, {"tried": 0, "right": 0})
        lv["tried"] += 1
        if adaptive.is_right(result):
            lv["right"] += 1
        if mistake:
            st["mistakes"][mistake] = st["mistakes"].get(mistake, 0) + 1
        st["last_seen"] = int(time.time())

    def talked_about(self, learner, teacher, engine, mistake: str):
        st = self.state(learner, teacher, engine)
        st["mistakes_talked"][mistake] = st["mistakes"].get(mistake, 0)

    def set_level(self, learner, teacher, engine, level: str, mastered: Optional[str] = None):
        st = self.state(learner, teacher, engine)
        st["level"] = level
        if mastered:
            lv = st["levels"].setdefault(mastered, {"tried": 0, "right": 0})
            lv["mastered_at"] = int(time.time())
            lv["reviews"] = 0
            lv.pop("reviewed_at", None)

    def reviewed(self, learner, teacher, engine, level: str, passed: bool):
        lv = self.state(learner, teacher, engine)["levels"].setdefault(level, {"tried": 0, "right": 0})
        if passed:
            lv["reviews"] = lv.get("reviews", 0) + 1
            lv["reviewed_at"] = int(time.time())
        else:  # not mastered after all: practise it again
            lv.pop("mastered_at", None)
            self.state(learner, teacher, engine)["level"] = level

    def due(self, learner, teacher, now: Optional[float] = None) -> List[Tuple[str, str]]:
        """[(engine, level)] of this teacher's mastered levels due for review."""
        now = now or time.time()
        out = []
        for engine, st in learner.get("teachers", {}).get(teacher, {}).items():
            for level, lv in st["levels"].items():
                if adaptive.review_due(lv, now):
                    out.append((engine, level))
        return out

    def tried(self, learner, teacher, engine) -> int:
        st = learner.get("teachers", {}).get(teacher, {}).get(engine)
        return sum(lv["tried"] for lv in st["levels"].values()) if st else 0
