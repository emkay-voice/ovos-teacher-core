"""The staff room: every teacher's part of a learner, in one overview."""
import re
import zlib

from ovos_bus_client.message import Message

from ovos_teacher_core import report
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.speech import Renderer

CODE = {"teacher": "code", "title": "Programmering", "made": 1765000000, "grade": "g3",
        "mastered": 2, "tried": 14, "pct": 79, "strong": ["Løkker"], "weak": [], "due": [],
        "this_week": ["Løkker"],
        "topics": [{"title": "Løkker", "step": 2, "steps": 4, "tried": 14, "pct": 79, "due": False,
                    "last_seen": 1765000000, "full": False}],
        "goals": [], "mistakes": [{"title": "Glemt at lukke løkken", "topic": "Løkker", "count": 3}]}


def text_of(pdf: bytes) -> str:
    out = []
    for m in re.finditer(rb"stream\n(.*?)\nendstream", pdf, re.S):
        out.append(zlib.decompress(m.group(1)).decode("latin-1"))
    return "\n".join(out)


def test_two_teachers_on_one_file_keep_each_other_s_work(tmp_path):
    path = str(tmp_path / "learners.json")
    math, reading = Progress(path, owner="math"), Progress(path, owner="reading")
    sofie = math.add("sofie", "g3")
    math.save()
    reading.reload()
    r_sofie = reading.learner("sofie")
    math.record(sofie, "math", "times_tables", "t2", "right")
    reading.record(r_sofie, "reading", "syllables", "s1", "right")
    math.save()
    reading.save()                       # without the owner it would undo maths
    math.save()
    both = Progress(path)
    assert set(both.learner("sofie")["teachers"]) == {"math", "reading"}
    assert sofie is math.learner("sofie")      # the dict in use stays the same


def test_a_section_handed_over_makes_the_learner_too(tmp_path):
    p = Progress(str(tmp_path / "l.json"), owner="math")
    p.put_section("ida", "code", CODE)
    p.save()
    ida = Progress(str(tmp_path / "l.json")).learner("Ida")
    assert ida["name"] == "Ida" and ida["grade"] == "g3" and ida["sections"]["code"]["title"] == "Programmering"


def test_the_staff_room_pdf_has_every_teacher():
    r = Renderer("da-DK", [])
    maths = dict(CODE, teacher="math", title="Matematik", topics=[dict(CODE["topics"][0], title="Tabeller")],
                 mistakes=[])
    learner = {"name": "Sofie", "grade": "g3", "sections": {"code": CODE, "math": maths}}
    text = text_of(report.staffroom_pdf([learner], r, now=1765000000))
    assert "Sofie - alle l\xe6rere" in text
    assert text.index("(Matematik)") < text.index("(Programmering)")
    assert "Tabeller" in text and "Glemt at lukke l\xf8kken" in text and "Kommer igen og igen" in text
