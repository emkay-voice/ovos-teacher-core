"""A teacher picks which shared control-panel blocks, actions and fields it takes (#69)."""
import json

from ovos_teacher_core import controlpanel


def _page(tmp_path, spec):
    (tmp_path / "controlpanel.teacher.json").write_text(json.dumps(
        {"controlpanel": 1, "id": "dance", "bus": "ovos.teacher.dance.", "blocks": [spec]}))
    page, _ = controlpanel.build(str(tmp_path))
    return page


def _names(page):
    out = []
    for b in page["blocks"]:
        out.append(controlpanel.BLOCK_NAMES.get(b["type"], b["type"]))
        out += [controlpanel._item_name(i) for k in ("fields", "actions") for i in b.get(k, [])]
    return out


def test_only_some_blocks_actions_and_fields(tmp_path):
    page = _page(tmp_path, {"type": "teacher-core", "only": ["learners", "staffroom_all", "answer_questions"],
                            "hints": {"answer_questions": "dance.answer_questions.hint"}})
    names = _names(page)
    assert names[:4] == ["learners", "report", "staffroom", "calm"]      # the whole learners block
    assert "staffroom_all" in names and "answer_questions" in names
    for gone in ("demo", "stop", "report_all", "practice_count", "explain", "demo_pause"):
        assert gone not in names
    form = next(b for b in page["blocks"] if b["type"] == "form")
    assert form["fields"][0]["hint"] == "dance.answer_questions.hint"


def test_leave_out(tmp_path):
    names = _names(_page(tmp_path, {"type": "teacher-core",
                                    "leave_out": ["demo", "demo_pause", "practice_count", "explain"]}))
    assert "demo" not in names and "practice_count" not in names
    assert "answer_questions" in names and "learners" in names and "stop" in names


def test_all_of_it_by_default(tmp_path):
    names = _names(_page(tmp_path, {"type": "teacher-core"}))
    assert {"learners", "actions", "settings", "demo", "practice_count"} <= set(names)


def test_a_page_with_another_prefix_is_refused_and_the_teacher_hears_its_own():
    """#72: the page's messages must start with its "bus" (the control panel
    refuses it otherwise), and a teacher with an older prefix hears the shared
    blocks under it as well as under ovos.teacher.<id>."""
    from ovos_teacher_core.controlpanel import foreign_messages
    page = {"bus": "ovos.dance_teacher.", "blocks": [
        {"query": "ovos.dance_teacher.learners"},
        {"actions": [{"send": "ovos.teacher.dance.calm"}]}]}
    assert foreign_messages(page) == ["ovos.teacher.dance.calm"]
    assert foreign_messages({**page, "blocks": page["blocks"][:1]}) == []


def test_a_teacher_hears_the_shared_blocks_under_its_pages_prefix(tmp_path):
    import json
    from examples.capitals import CapitalsTeacherSkill
    from ovos_utils.fakebus import FakeBus
    from conftest import EXAMPLE

    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals.prefix")
    s.res_dir = str(tmp_path)
    (tmp_path / "controlpanel.json").write_text(json.dumps({"bus": "ovos.capitals_teacher."}))
    assert s._panel_prefixes() == [f"ovos.teacher.{s.teacher_id}.", "ovos.capitals_teacher."]
    s.res_dir = EXAMPLE
    assert s._panel_prefixes()[0] == f"ovos.teacher.{s.teacher_id}."
