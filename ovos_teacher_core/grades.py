"""The shared grade ladder.

One ladder for every teacher, country and language, keyed by age: from
pre-school (age 3) to grade 10 (age 16), and one step for adults (``a``,
16 and up) – grown-ups learning a language, Python, how Emkay works. Each language names the steps the
way schools there do, in ``locale/<lang>/dialog/grade_<id>.dialog``
("0. klasse", "kindergarten", "förskoleklass").
"""

GRADES = [
    # id     age from, age to
    ("p3", 3, 4),    # pre-school, first year
    ("p4", 4, 5),    # pre-school, second year
    ("k", 5, 6),     # the year before grade 1 (DK 0. klasse, US kindergarten)
    ("g1", 6, 7),
    ("g2", 7, 8),
    ("g3", 8, 9),
    ("g4", 9, 10),
    ("g5", 10, 11),
    ("g6", 11, 12),
    ("g7", 12, 13),
    ("g8", 13, 14),
    ("g9", 14, 15),
    ("g10", 15, 16),
    ("a", 16, 120),  # adults: a teacher's grade_to can be "a", an engine can be for adults only
]

ADULT = "a"
ADULT_FROM = 17      # grade_for_age gives "a" from this age

GRADE_IDS = [g[0] for g in GRADES]


def grade_index(grade: str) -> int:
    try:
        return GRADE_IDS.index(grade)
    except ValueError:
        raise ValueError(f"unknown grade {grade!r}; grades are {GRADE_IDS}") from None


def in_band(grade: str, grade_from: str, grade_to: str) -> bool:
    return grade_index(grade_from) <= grade_index(grade) <= grade_index(grade_to)


def grade_from_school_year(n: int) -> str:
    """School year -> grade: 0 is the year before grade 1, 10 the last."""
    if n <= 0:
        return "k"
    return f"g{min(n, 10)}"


def grade_for_age(age: int) -> str:
    """The grade a child of this age is usually in – "a" from 17."""
    if age >= ADULT_FROM:
        return ADULT
    for gid, age_from, _ in GRADES[:-1]:
        if age <= age_from:
            return gid
    return "g10"
