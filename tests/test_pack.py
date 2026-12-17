"""One teacher.json per language instead of thousands of .dialog files."""
import json
import os
import random

from ovos_teacher_core.pack import pack_skill
from ovos_teacher_core.speech import PACK, Renderer, dialog_lines
from ovos_teacher_core.testing import check_locale


def make(tmp_path):
    for lang, words in (("en-US", ("Well done!", "Great!")), ("da-DK", ("Flot!", "Godt!"))):
        d = tmp_path / "locale" / lang
        os.makedirs(d / "dialog")
        (d / "right.dialog").write_text("\n".join(words) + "\n")
        (d / "dialog" / "carry_explain.dialog").write_text("Carry the {n}.\n" if lang == "en-US" else "Mente {n}.\n")
        (d / "topic_x.voc").write_text("x\n")
        (d / "start.intent").write_text("start\n")
    return tmp_path


def test_pack_moves_the_dialogs_and_keeps_the_rest(tmp_path):
    skill = make(tmp_path)
    before = Renderer("en-US", [str(skill / "locale")], rng=random.Random(1)).line("carry_explain", {"n": 1})
    counts = pack_skill(str(skill), keep=["start"])
    assert counts["en-US"][0] == 2
    d = skill / "locale" / "en-US"
    assert set(os.listdir(d)) == {PACK, "start.intent", "topic_x.voc"}
    assert json.load(open(d / PACK))["right"] == ["Well done!", "Great!"]
    r = Renderer("en-US", [str(skill / "locale")], rng=random.Random(1))
    assert r.line("carry_explain", {"n": 1}) == before == "Carry the 1."
    assert r.line("right") in ("Well done!", "Great!")
    assert check_locale(str(skill / "locale"), ["en-US", "da-DK"]) == []


def test_a_key_not_in_the_json_is_still_read_from_a_dialog_file(tmp_path):
    skill = make(tmp_path)
    pack_skill(str(skill))
    (skill / "locale" / "en-US" / "new_line.dialog").write_text("Brand new.\n")
    assert dialog_lines(str(skill / "locale" / "en-US"), "new_line") == ["Brand new."]
    assert Renderer("en-US", [str(skill / "locale")]).line("new_line") == "Brand new."


def test_check_locale_sees_a_missing_or_different_key(tmp_path):
    skill = make(tmp_path)
    pack_skill(str(skill))
    p = skill / "locale" / "da-DK" / PACK
    table = json.load(open(p))
    table["carry_explain"] = ["Mente."]
    del table["right"]
    json.dump(table, open(p, "w"))
    problems = check_locale(str(skill / "locale"), ["en-US", "da-DK"])
    assert "da-DK: right is missing in teacher.json" in problems
    assert "da-DK: carry_explain has other fields than en-US" in problems


def test_a_written_form_may_use_fewer_fields_never_more(tmp_path):
    """#49: the board doesn't need every field that is said."""
    skill = make(tmp_path)
    pack_skill(str(skill))
    for lang, spoken, written in (("en-US", "{a} on Mars with {mass}: {g}", "{a} on Mars: {g}"),
                                  ("da-DK", "{a} på Mars med {mass}: {g}", "{a} auf dem Mars: {g}")):
        p = skill / "locale" / lang / PACK
        table = json.load(open(p))
        table["step_pw"] = [spoken]
        table["write_step_pw"] = [written]
        json.dump(table, open(p, "w"))
    assert check_locale(str(skill / "locale"), ["en-US", "da-DK"]) == []
    p = skill / "locale" / "da-DK" / PACK
    table = json.load(open(p))
    table["write_step_pw"] = ["{a}: {g} ({planet})"]
    json.dump(table, open(p, "w"))
    assert check_locale(str(skill / "locale"), ["en-US", "da-DK"]) == \
        ["da-DK: write_step_pw uses a field step_pw doesn't have"]


def test_a_written_form_may_write_what_the_data_has(tmp_path):
    """The maths board writes {answer} as digits where the line says {item}:
    a field the first language's written form has is fine in the others too.
    (That the problem's data has it is check_dialogs'.)"""
    skill = make(tmp_path)
    pack_skill(str(skill))
    for lang, spoken, written in (("en-US", "It is {item}.", "{answer}"),
                                  ("da-DK", "Det er {item}.", "{answer}")):
        p = skill / "locale" / lang / PACK
        table = json.load(open(p))
        table["answer_pw"] = [spoken]
        table["write_answer_pw"] = [written]
        json.dump(table, open(p, "w"))
    assert check_locale(str(skill / "locale"), ["en-US", "da-DK"]) == []
