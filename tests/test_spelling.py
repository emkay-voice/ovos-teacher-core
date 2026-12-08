import json
from os.path import join

import pytest

from ovos_teacher_core import spelling
from ovos_teacher_core.board import svg
from ovos_teacher_core.lesson import Session, Teacher
from ovos_teacher_core.speech import CORE_LOCALE, Renderer

EMKAY_LANGS = ["en-US", "da-DK", "ca-ES", "de-DE", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
               "pt-BR", "pt-PT", "sv-SE"]


def test_letters_keep_accents_on_their_letter():
    assert spelling.letters("Øl") == ["Ø", "l"]
    assert spelling.letters("café au") == ["c", "a", "f", "é", "a", "u"]


def test_spelled_with_the_names_of_the_word_s_language():
    assert spelling.say("rytme", "da-DK") == "ær, y, te, em, e".replace("em", "æm")
    assert spelling.say("berry", "en-US") == "bee, ee, double ar, why"
    assert spelling.say("berry", "en-US", double=False) == "bee, ee, ar, ar, why"
    assert spelling.say("sol", "da-DK", slow=True) == "æs. o. æl"
    assert spelling.say("Straße", "de-DE") == "es, te, er, a, eszett, e"
    assert spelling.say("niño", "es-ES") == "ene, i, eñe, o"


def test_another_language_is_marked_for_its_own_voice():
    assert spelling.say("dog", "en-US", voice_lang="da-DK") == "<lang=en-US>dee, oh, jee</lang>"
    assert spelling.say("dog", "en-US", voice_lang="en-US") == "dee, oh, jee"


@pytest.mark.parametrize("said, lang, word", [
    ("ess oh el", "en-US", "sol"), ("s, o, l", "da-DK", "sol"), ("s – o – l", "en-US", "sol"),
    ("bee ee double ar why", "en-US", "berry"), ("double-u i en", "en-US", "win"),
    ("dobbelt-ve", "da-DK", "w"), ("æs o æl", "da-DK", "sol"), ("ene i eñe o", "es-ES", "niño"),
    ("sol", "da-DK", "sol"), ("SOL", "en-US", "sol"),
    ("i don't know", "en-US", None), ("", "en-US", None),
])
def test_a_word_spelled_out_loud_is_heard(said, lang, word):
    assert spelling.heard(said, lang) == word


@pytest.mark.parametrize("lang", EMKAY_LANGS)
def test_every_language_has_its_letter_names(lang):
    names = spelling.names(lang)
    assert all(c in names for c in "abcdefghijklmnopqrstuvwxyz"), lang
    assert "_checked" in names and "_double" in names
    assert names["_double"] == "" or "{letter}" in names["_double"]
    # every name is heard back as its letter
    for letter, name in names.items():
        if not letter.startswith("_"):
            assert spelling.heard(name, lang) == letter, (lang, letter, name)


def test_a_lesson_spells_and_the_board_lights_each_letter():
    r = Renderer("da-DK", [])
    s = Session(Teacher("t", {}, r, None, None))
    s.spell("sol", slow=True)
    assert s._out == ["æs", "o", "æl"]
    assert [b["spelling"] for b in s._boards] == [{"word": "sol", "at": 0}, {"word": "sol", "at": 1},
                                                  {"word": "sol", "at": 2}]
    s._out, s._boards = [], []
    s.spell("dog", "en-US")
    assert s._out == ["<lang=en-US>dee, oh, jee</lang>"]
    assert "<rect" in svg(s._boards[0]) and ">d</text>" in svg(s._boards[0])
