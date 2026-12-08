"""Levels and curriculum maps, written in YAML by each teacher.

A teacher keeps its curriculum in a folder:

    curriculum/
      levels/<engine id>.yaml    the engine's levels, easy to hard
      map.yaml                   grade -> goals -> the levels that practise them

``levels/times_tables.yaml``::

    - id: tables_2_5_10
      grade: g2
      params: {tables: [2, 5, 10], max_factor: 10}
    - id: tables_3_4
      grade: g3
      params: {tables: [3, 4], max_factor: 10}

``map.yaml``::

    g2:
      - goal: times_tables_2_5_10        # dialog goal_<id> names it
        practise: [times_tables/tables_2_5_10]
      - goal: measure_in_the_kitchen
        kind: practical                  # or "oral"
        activity: activity_heavier_than  # dialog with an everyday task

A goal of kind ``practical`` or ``oral`` can't be practised with problems;
the teacher suggests its activity instead. The map is the teacher's own
reading of the curricula, and its README says so.
"""
from dataclasses import dataclass, field
from os.path import isdir, isfile, join
from typing import Dict, List, Optional

import yaml

from .engine import Engine, Level
from .grades import GRADE_IDS, grade_index

PRACTISE, PRACTICAL, ORAL = "practise", "practical", "oral"


@dataclass
class Goal:
    id: str
    grade: str
    kind: str = PRACTISE
    practise: List[str] = field(default_factory=list)   # "engine/level"
    activity: Optional[str] = None


@dataclass
class Curriculum:
    goals: Dict[str, List[Goal]] = field(default_factory=dict)   # grade -> goals

    def for_grade(self, grade: str) -> List[Goal]:
        return self.goals.get(grade, [])

    def levels_for(self, grade: str) -> List[str]:
        """Every "engine/level" practised in a grade."""
        return [ref for g in self.for_grade(grade) for ref in g.practise]

    def activities_for(self, grade: str) -> List[Goal]:
        return [g for g in self.for_grade(grade) if g.kind in (PRACTICAL, ORAL)]


def load_levels(engine: Engine, folder: str) -> Engine:
    """Give an engine the levels in ``folder/levels/<engine id>.yaml``, if
    that file exists. The engine's own levels are kept otherwise."""
    path = join(folder, "levels", f"{engine.id}.yaml")
    if isfile(path):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or []
        engine.levels = [Level(d["id"], d["grade"], d.get("params", {}), bool(d.get("screen", False))) for d in data]
    return engine


def load_map(folder: str) -> Curriculum:
    path = join(folder, "map.yaml")
    if not isfile(path):
        return Curriculum()
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    cur = Curriculum()
    for grade, goals in data.items():
        grade = str(grade)
        cur.goals[grade] = [Goal(id=g["goal"], grade=grade, kind=g.get("kind", PRACTISE),
                                 practise=list(g.get("practise", [])), activity=g.get("activity"))
                            for g in goals or []]
    return cur


def load(folder: str, engines: List[Engine]) -> Curriculum:
    """Load every engine's levels and the map from a teacher's folder."""
    if isdir(folder):
        for e in engines:
            load_levels(e, folder)
    return load_map(folder)


def problems(curriculum: Curriculum, engines: List[Engine]) -> List[str]:
    """What is wrong with a curriculum, as readable lines (empty if nothing)."""
    out = []
    by_id = {e.id: e for e in engines}
    for e in engines:
        if not e.levels:
            out.append(f"{e.id}: has no levels")
        grades = [grade_index(lvl.grade) for lvl in e.levels if lvl.grade in GRADE_IDS]
        for lvl in e.levels:
            if lvl.grade not in GRADE_IDS:
                out.append(f"{e.id}/{lvl.id}: unknown grade {lvl.grade!r}")
            else:
                try:
                    e.resolve(lvl)
                except ValueError as err:
                    out.append(str(err))
        if grades != sorted(grades):
            out.append(f"{e.id}: the grades go down as the levels get harder")
        if e.grade_from and e.grade_to and e.levels and all(lvl.grade in GRADE_IDS for lvl in e.levels):
            lo, hi = grade_index(e.grade_from), grade_index(e.grade_to)
            for lvl in e.levels:
                if not lo <= grade_index(lvl.grade) <= hi:
                    out.append(f"{e.id}/{lvl.id}: grade {lvl.grade} is outside {e.grade_from}–{e.grade_to}")
    for grade, goals in curriculum.goals.items():
        if grade not in GRADE_IDS:
            out.append(f"map: unknown grade {grade!r}")
        for g in goals:
            if g.kind not in (PRACTISE, PRACTICAL, ORAL):
                out.append(f"map/{grade}/{g.id}: unknown kind {g.kind!r}")
            if g.kind == PRACTISE and not g.practise:
                out.append(f"map/{grade}/{g.id}: practises nothing")
            if g.kind in (PRACTICAL, ORAL) and not g.activity:
                out.append(f"map/{grade}/{g.id}: a {g.kind} goal needs an activity")
            for ref in g.practise:
                eid, _, lid = ref.partition("/")
                if eid not in by_id:
                    out.append(f"map/{grade}/{g.id}: no engine {eid!r}")
                elif lid not in [lvl.id for lvl in by_id[eid].levels]:
                    out.append(f"map/{grade}/{g.id}: {eid} has no level {lid!r}")
    return out
