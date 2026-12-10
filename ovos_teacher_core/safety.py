"""Keeping children safe: what every teacher does when a child tells something serious.

The teachers talk with children, so sometimes a child tells Emkay something
serious. Someone hurts them, they are afraid at home, they are bullied, or
they want to hurt themselves. That can happen in any teacher, in the middle
of a maths lesson too. So every teacher gets this layer, and it cannot be
turned off.

When it hears something serious, the teacher does this:

- It stays calm and kind: it was good that you told me, and it is not your fault.
- It never asks about it and never investigates. There is no "who did it?".
- It never promises to keep it a secret.
- It points to a grown-up the child feels safe with: a teacher, a
  pedagogue, someone in the family, or mum or dad *if you feel safe with
  them*. It never assumes the parents are the safe grown-ups.
- It gives the helpline for the child's country, said and shown on the
  screen, and the emergency number in case the child is in danger right now.
  The country comes from ``location`` in mycroft.conf (``helplines.json``,
  each line with a source and a date).
- For self-harm it does the same with the right line, and never talks about how.
- The same for someone who isn't allowed to eat, won't eat or hates their
  body (``eating``): never about food, weight or diets – a grown-up, and the
  helpline (an eating-disorder line where the country has one).
- Someone has swallowed pills or something toxic (``poison``): get a
  grown-up now; if someone feels poorly or can't be woken, the emergency
  number for illness now; the grown-up can call the poison line (care.py).
  Self-harm always comes first.
- A grown-up (the learner's grade is ``a``) hears a grown-up's answer:
  someone they trust, their doctor, and a helpline for grown-ups. When the
  teacher can't tell, it answers as to a child.
- The lesson stops. The child can come back to it later, and the teacher
  doesn't bring it up again.

Nothing about it is kept: not in progress, learner profiles, the staff room,
PDFs, logs teacher-core writes, or anything synced later. The grown-up it is
about can be a parent, and parents can see the progress. This module stores
nothing at all, and the lesson stops before the answer is read.

It is recognised by plain phrase lists in each language (``safety_<kind>.voc``).
They are kept on the side of answering kindly once too often. In a lesson,
"I need help" means help with the problem (a hint). Outside a lesson it is
the ``safety_help`` intent.

The texts are machine made until people who work with children have
reviewed them (``locale/<lang>/safety.json``: ``"reviewed": false``).
"""
import json
from functools import lru_cache
from os.path import dirname, isfile, join
from typing import Dict, List, Optional, Tuple

from .board import Board
from .speech import CORE_LOCALE, FALLBACK_LANG, _read_lines, _words, find_file, lang_dir

# what is heard, most serious first; "danger" only adds the emergency number first
KINDS = ("self_harm", "poison", "hurt", "home", "eating", "bullied", "unsafe", "help")
IN_LESSON = ("self_harm", "poison", "hurt", "home", "eating", "bullied", "unsafe")   # "help" in a lesson is a hint
HELPLINES = join(dirname(__file__), "helplines.json")
DEFAULT_EMERGENCY = "112"        # works from most mobile phones, also outside Europe


@lru_cache(maxsize=None)
def helplines() -> dict:
    with open(HELPLINES, encoding="utf-8") as f:
        return json.load(f)


def country_of(location: Optional[dict]) -> Optional[str]:
    """"DK" from mycroft.conf's ``location`` (city → state → country → code)."""
    try:
        return (location or {})["city"]["state"]["country"]["code"].upper()
    except (KeyError, TypeError, AttributeError):
        return None


def line_for(country: Optional[str], kind: str = "hurt", grownup: bool = False) -> Tuple[Optional[dict], str]:
    """(helpline or None, emergency number) for a country.

    A child gets the children's helpline – or the self-harm line for
    self-harm, and the eating line for eating, where the country has one. A
    grown-up gets the grown-ups' line (``adults``, or ``adults_self_harm`` for
    self-harm, and the eating line – for all ages – for eating); where the
    country has none, only the emergency number."""
    entry = helplines().get("countries", {}).get((country or "").upper())
    if not entry:
        return None, DEFAULT_EMERGENCY
    if grownup:
        line = {"self_harm": entry.get("adults_self_harm"), "eating": entry.get("eating")}.get(kind) or entry.get("adults")
    else:
        line = {"self_harm": entry.get("self_harm"), "eating": entry.get("eating")}.get(kind) or entry.get("children")
    return line, entry.get("emergency", DEFAULT_EMERGENCY)


def said_number(number: str) -> str:
    """A phone number said digit by digit: "116 111" -> "1 1 6, 1 1 1"."""
    groups = [g for g in str(number).replace("-", " ").split() if g]
    return ", ".join(" ".join(g) if g.isdigit() else g for g in groups)


class Safety:
    """Hears something serious in what a child says, and says what to do."""

    def __init__(self, lang: str, country: Optional[str] = None, region: Optional[str] = None):
        self.lang = lang
        self.country = country
        self.region = region          # the Danish region's out-of-hours line (care.py)
        d = lang_dir(CORE_LOCALE, lang) or lang_dir(CORE_LOCALE, FALLBACK_LANG)
        self.phrases: Dict[str, List[str]] = {}
        for kind in (*KINDS, "danger"):
            path = find_file(d, f"safety_{kind}.voc")
            self.phrases[kind] = [_words(p) for p in _read_lines(path)] if path else []

    def heard(self, utterance: str, in_lesson: bool = False) -> Optional[str]:
        """The kind of thing told ("hurt", "self_harm" …), or None."""
        text = f" {_words(utterance)} "
        for kind in IN_LESSON if in_lesson else KINDS:
            if any(p and f" {p} " in text for p in self.phrases.get(kind, ())):
                return kind
        return None

    def danger(self, utterance: str) -> bool:
        text = f" {_words(utterance)} "
        return any(p and f" {p} " in text for p in self.phrases.get("danger", ()))

    def response(self, kind: str, renderer, danger: bool = False,
                 grownup: bool = False) -> List[Tuple[str, dict]]:
        """[(said, board)]: what to say, and the screen while it is said –
        the helpline's number big. ``grownup``: the learner is a grown-up (the
        grade ``a``) – someone to talk to and a helpline for grown-ups. When it
        isn't known, it is False: a child's answer is the safe one."""
        if kind == "poison":
            return self.poison_response(renderer)
        line, emergency = line_for(self.country, kind, grownup)
        r = renderer
        board = Board(line["number"] if line else emergency)
        out = []

        def add(key, data=None):
            if grownup and r.has(f"{key}_adult"):
                key = f"{key}_adult"
            said, written = r.pair(key, data)
            board.write(written)
            out.append((said, board.snapshot(current=written)))

        if danger:
            add("safety_danger", {"emergency": said_number(emergency)})
        add({"self_harm": "safety_self_harm", "eating": "safety_eating"}.get(kind, "safety_heard"))
        add("safety_grownup")
        if line:
            add("safety_helpline", {"name": line["name"], "number": said_number(line["number"])})
        if not danger:
            add("safety_danger", {"emergency": said_number(emergency)})
        add("safety_later")
        # the screen keeps the numbers written as numbers, not said
        for _, b in out:
            b["lines"] = [x.replace(said_number(emergency), emergency) if emergency else x for x in b["lines"]]
            if line:
                b["lines"] = [x.replace(said_number(line["number"]), line["number"]) for x in b["lines"]]
            b["current"] = b["lines"][-1] if b["lines"] else b.get("current")
            b["safety"] = True
        return out


    def poison_response(self, renderer) -> List[Tuple[str, dict]]:
        """Someone has swallowed pills or something toxic: get a grown-up now;
        if someone feels poorly or can't be woken, the emergency number for
        illness now; the grown-up can call the country's poison line (or the
        doctor, where there is no single national one). Numbers from care.json."""
        from .care import lines
        c = lines(self.country, self.region)
        emergency, poison = c["emergency"], c.get("poison_number")
        r = renderer
        board = Board(poison or emergency)
        out = []

        def add(key, data=None):
            said, written = r.pair(key, data)
            board.write(written)
            out.append((said, board.snapshot(current=written)))

        add("poison_heard")
        add("poison_emergency", {"emergency": said_number(emergency)})
        if poison:
            add("poison_line", {"poison": c["poison"], "poison_number": said_number(poison)})
        else:
            add("poison_no_line")
        numbers = [(said_number(n), n) for n in (emergency, poison) if n]
        for _, b in out:
            for said, shown in numbers:
                b["lines"] = [x.replace(said, shown) for x in b["lines"]]
            b["current"] = b["lines"][-1] if b["lines"] else b.get("current")
            b["safety"] = True
        return out


def reviewed(lang: str) -> bool:
    """Have people who work with children reviewed the texts in ``lang``?"""
    d = lang_dir(CORE_LOCALE, lang)
    path = join(d, "safety.json") if d else ""
    if not isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        return bool(json.load(f).get("reviewed"))
