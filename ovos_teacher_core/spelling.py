"""Spelling a word letter by letter – and hearing a word spelled.

Teachers spell words: the reading teacher ("how do you spell *rytme*?",
dictation) and the language teacher ("how do you spell *squirrel*?", in the
target language). The letters are said with the letter names of the word's
language – a Danish "e" is not an English "e", and æ, ø, å, ß, é, ñ … have
names of their own. The names live in ``locale/<lang>/letter_names.json``::

    {"_checked": false,            # true once someone who speaks it has read it
     "_double": "double {letter}", # "double t" – "" where the language says both
     "a": "ay", "b": "bee", ...}

So a Danish Emkay can spell an English word with English letter names in the
English voice: :func:`say` marks the names with the word's language when it is
not the teacher's (``<lang=en-US>…</lang>``), and ``TeacherSkill.say`` sends
that part to the English voice. ``Session.spell`` says it in a lesson, and the
board lights up each letter as it is said.

The other way round, :func:`heard` turns a word spelled out loud
("es o el", "s – o – l", "double-u i en") or typed back into the word, so an
engine's ``check()`` can compare it.
"""
import json
import re
import unicodedata
from functools import lru_cache
from os.path import isfile, join
from typing import Dict, List, Optional

from .speech import CORE_LOCALE, FALLBACK_LANG, in_lang, lang_dir


@lru_cache(maxsize=None)
def names(lang: str) -> Dict[str, str]:
    """Letter -> its name in ``lang`` (plus ``_double`` and ``_checked``)."""
    d = lang_dir(CORE_LOCALE, lang) or lang_dir(CORE_LOCALE, FALLBACK_LANG)
    path = join(d, "letter_names.json")
    if not isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def checked(lang: str) -> bool:
    """Has someone who speaks ``lang`` read its letter names through?"""
    return bool(names(lang).get("_checked"))


def letters(word: str) -> List[str]:
    """The letters of ``word``, as written: "Øl" -> ["Ø", "l"]. Accents stay
    on their letter ("é" is one letter); spaces are left out."""
    return [c for c in unicodedata.normalize("NFC", word or "") if not c.isspace()]


def name(letter: str, lang: str) -> str:
    """One letter's name: "w" -> "double-u" (en), "dobbelt-ve" (da)."""
    return names(lang).get(letter.lower(), letter)


def say(word: str, lang: str, slow: bool = False, voice_lang: Optional[str] = None,
        double: bool = True) -> str:
    """``word`` spelled with the letter names of ``lang``: "bee, ee, double ar,
    why" – each name parted by a comma, or by a full stop when ``slow`` (a
    longer pause). ``double`` says a doubled letter as "double t" where the
    language does that. When ``voice_lang`` (the teacher's language) is not
    ``lang``, the names are marked with ``lang`` for the right voice."""
    groups = _groups(word, lang if double else None)
    said = (". " if slow else ", ").join(_said(g, lang) for g in groups)
    return in_lang(said, lang) if voice_lang and voice_lang.lower() != lang.lower() else said


def _groups(word: str, lang: Optional[str]) -> List[List[str]]:
    """Letters, a doubled one together when the language has a word for it."""
    out = []
    double = lang and names(lang).get("_double")
    for c in letters(word):
        if double and out and len(out[-1]) == 1 and out[-1][0].lower() == c.lower():
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _said(group: List[str], lang: str) -> str:
    one = name(group[0], lang)
    return names(lang)["_double"].format(letter=one) if len(group) > 1 else one


def heard(utterance: str, lang: str) -> Optional[str]:
    """The word spelled out loud ("es o el", "s, o, l", "bee double ee") or
    typed ("sol") – lower case – or None when it is no spelling at all."""
    text = unicodedata.normalize("NFC", (utterance or "").lower())
    text = re.sub(r"[,.;:!?–—]", " ", text).strip()
    if not text:
        return None
    if " " not in text and len(text) > 1 and text not in _by_name(lang):
        return text                                    # typed, or said as a word
    tokens = text.split()
    table = _by_name(lang)
    longest = max((len(n.split()) for n in table), default=1)
    double = _double_words(lang)
    out, i, twice = [], 0, False
    while i < len(tokens):
        found = None
        for size in range(min(longest, len(tokens) - i), 0, -1):
            phrase = " ".join(tokens[i:i + size])
            letter = table.get(phrase) or (phrase if size == 1 and len(phrase) == 1 else None)
            if letter:
                found = (letter, size)
                break
        if double and tokens[i:i + len(double)] == double and not (found and found[1] > len(double)):
            twice, i = True, i + len(double)           # "double" before the letter, not "doppia vu"
            continue
        if not found:
            return None                                # a word that is no letter: not spelling
        out.append(found[0] * (2 if twice else 1))
        twice, i = False, i + found[1]
    return "".join(out) or None


@lru_cache(maxsize=None)
def _by_name(lang: str) -> Dict[str, str]:
    """Name -> letter, also with hyphens as spaces ("double-u", "double u")."""
    table = {}
    for letter, n in names(lang).items():
        if letter.startswith("_"):
            continue
        for form in {n.lower(), n.lower().replace("-", " ")}:
            table.setdefault(form, letter)
    return table


def _double_words(lang: str) -> List[str]:
    """The words of "double {letter}" before the letter: ["double"]."""
    template = names(lang).get("_double") or ""
    before = template.split("{letter}")[0].replace("-", " ").strip().lower()
    return before.split() if before else []
