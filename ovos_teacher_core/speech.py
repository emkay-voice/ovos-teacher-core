"""Turning engine data into sentences, and sentences into answers.

Texts are plain OpenVoiceOS resource files, so they translate like any
other skill's – in OVOS Localize too:

* ``locale/<lang>/<key>.dialog`` – one way of saying it per line,
  ``{fields}`` filled from data, ``(a|b)`` picks one of the options;
* ``locale/<lang>/<name>.voc`` – words and phrases, one per line.

Files may also sit in ``dialog/`` and ``vocab/`` folders under the language,
as some OpenVoiceOS skills keep them.

A :class:`Renderer` looks in the teacher's own locale first and then in
teacher-core's, so a teacher can override any shared dialog. How a value is
said – a number, a fraction, a word to spell – is the teacher's business:
it passes ``say_value(value, field, lang)``; without one, values are said as
they are written. A field written ``{Name}`` gets a capital first letter.

Everything said is also written, for the screen: hearing and reading go
well together. The written form uses the same sentence with values written
the teacher's way (``write_value``: 47 rather than "syvogfyrre"), unless the
teacher has a ``write_<key>.dialog`` – a written form of its own, such as
"{a} + {b} = {sum}".
"""
import os
import random
import json
import re
import string
from os.path import dirname, isdir, isfile, join
from typing import Callable, Dict, List, Optional, Tuple

CORE_LOCALE = join(dirname(__file__), "locale")
FALLBACK_LANG = "en-us"
COMMANDS = ("stop", "pause", "hint", "repeat", "dont_know", "yes", "no", "next")
TRUTH = ("true", "false")      # "rigtigt"/"forkert" for a yes/no question


def _words(text: str) -> str:
    """Lower case, no punctuation, single spaces: "That's right!" -> "that s right"."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (text or "").lower())).strip()


def lang_dir(root: str, lang: str) -> Optional[str]:
    """The folder for a language under a locale root: exact match (any case),
    else the same language in another country, else None."""
    if not isdir(root):
        return None
    names = os.listdir(root)
    lang = (lang or FALLBACK_LANG).lower()
    for n in names:
        if n.lower() == lang:
            return join(root, n)
    short = lang.split("-")[0]
    for n in sorted(names):
        if n.lower().split("-")[0] == short:
            return join(root, n)
    return None


def find_file(lang_folder: str, name: str) -> Optional[str]:
    """A resource file in a language folder, flat or in its type's folder."""
    sub = {"dialog": "dialog", "voc": "vocab", "intent": "intent", "entity": "intent"}
    for path in (join(lang_folder, name), join(lang_folder, sub.get(name.rsplit(".", 1)[-1], ""), name)):
        if isfile(path):
            return path
    return None


def _read_lines(path):
    with open(path, encoding="utf-8") as f:
        return [ln.strip() for ln in f if ln.strip() and not ln.strip().startswith("#")]


# ---- all of a teacher's dialogs in one file per language ----------------------
#
# A teacher can keep everything it *says* in ``locale/<lang>/teacher.json``
# instead of one .dialog file per key: ``{"carry_explain": ["…", "…"], …}`` –
# the key is the dialog's name, the value its lines (or one string). Thousands
# of small files make Emkay slow to start in the browser; one file doesn't.
# ``python -m ovos_teacher_core.pack <skill folder>`` moves a skill over. A key
# not in the file is looked for as a .dialog file, so a half-moved skill works.

PACK = "teacher.json"
_packs: Dict[str, Tuple[float, Dict[str, List[str]]]] = {}


def pack(lang_folder: str) -> Dict[str, List[str]]:
    """The dialogs in a language folder's ``teacher.json`` ({} when it has none)."""
    path = join(lang_folder, PACK)
    if not isfile(path):
        return {}
    mtime = os.path.getmtime(path)
    cached = _packs.get(path)
    if cached is None or cached[0] != mtime:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        table = {k: ([v] if isinstance(v, str) else [x for x in v if isinstance(x, str) and x.strip()])
                 for k, v in raw.items() if not k.startswith("_")}
        _packs[path] = cached = (mtime, table)
    return cached[1]


def dialog_lines(lang_folder: str, key: str) -> List[str]:
    """The lines of dialog ``key`` in a language folder: from ``teacher.json``,
    or from ``<key>.dialog`` – [] when it has neither."""
    table = pack(lang_folder)
    if key in table:
        return list(table[key])
    path = find_file(lang_folder, f"{key}.dialog")
    return _read_lines(path) if path else []


def has_dialog(lang_folder: str, key: str) -> bool:
    return key in pack(lang_folder) or find_file(lang_folder, f"{key}.dialog") is not None


_ALT = re.compile(r"\(([^()]*\|[^()]*)\)")


def expand_options(text: str, rng: random.Random) -> str:
    """Pick one option in every ``(a|b|c)``, as OpenVoiceOS dialogs do."""
    while True:
        m = _ALT.search(text)
        if not m:
            return re.sub(r"\s{2,}", " ", text).strip()
        text = text[:m.start()] + rng.choice(m.group(1).split("|")).strip() + text[m.end():]


class Renderer:
    def __init__(self, lang: str, locale_roots: List[str] = (),
                 say_value: Optional[Callable] = None, rng: Optional[random.Random] = None,
                 write_value: Optional[Callable] = None):
        self.lang = lang
        self.rng = rng or random.Random()
        self.say_value = say_value
        self.write_value = write_value
        roots = [*locale_roots, CORE_LOCALE]
        self.roots = roots
        self.dirs = [d for d in (lang_dir(r, lang) or lang_dir(r, FALLBACK_LANG) for r in roots) if d]
        self._cache = {}
        self._last = {}
        self.calm = False      # calm mode: calm_<key> where there is one, and always the same words

    def variants(self, key: str) -> List[str]:
        if self.calm and not key.startswith(("calm_", "write_")):
            own = self._variants("calm_" + key)
            if own:
                return own
        return self._variants(key)

    def _variants(self, key: str) -> List[str]:
        if key not in self._cache:
            self._cache[key] = []
            for d in self.dirs:
                lines = dialog_lines(d, key)
                if lines:
                    self._cache[key] = lines
                    break
        return self._cache[key]

    def has(self, key: str) -> bool:
        return bool(self.variants(key))

    def values(self, name: str) -> Dict[str, str]:
        """A lookup table from ``<name>.value`` – ``key,value`` lines, the
        usual OVOS format – in the teacher's language, with en-US for keys the
        language doesn't have (and the teacher's file before teacher-core's)."""
        ck = "value:" + name
        if ck not in self._cache:
            table: Dict[str, str] = {}
            fallback = [d for d in (lang_dir(r, FALLBACK_LANG) for r in self.roots) if d]
            for d in [*fallback[::-1], *self.dirs[::-1]]:      # later wins: own language, own teacher
                path = find_file(d, f"{name}.value")
                if not path:
                    continue
                for line in _read_lines(path):
                    if "," in line:
                        key, value = line.split(",", 1)
                        table[key.strip()] = value.strip()
            self._cache[ck] = table
        return self._cache[ck]

    def value(self, name: str, key: str, default: Optional[str] = None) -> Optional[str]:
        """One value: ``renderer.value("countries", "dk")`` -> "Danemark"."""
        return self.values(name).get(key, default)

    def line(self, key: str, data: Optional[dict] = None) -> str:
        """One way of saying ``key``, filled in – not the same as last time."""
        return self.pair(key, data)[0]

    def pair(self, key: str, data: Optional[dict] = None):
        """(said, written): one way of saying ``key``, and the same for the screen."""
        options = self.variants(key)
        if not options:
            raise KeyError(f"{self.lang}: no dialog {key!r}")
        if self.calm:
            options = options[:1]          # the same few phrases, not lots of variation
        elif len(options) > 1 and self._last.get(key) in options:
            options = [o for o in options if o != self._last[key]]
        text = self.rng.choice(options)
        self._last[key] = text
        text = expand_options(text, self.rng)
        data = data or {}
        calm = self.calm and not key.startswith("calm_") and bool(self._variants("calm_" + key))
        own = self._variants("write_calm_" + key) if calm else self._variants("write_" + key)
        written = plain(self.fill(own[0] if own else text, data, written=True))
        return self.fill(text, data), written

    def fill(self, text: str, data: dict, written: bool = False) -> str:
        out = []
        for literal, name, _spec, _conv in string.Formatter().parse(text):
            out.append(literal)
            if name is None:
                continue
            value = data.get(name, data.get(name.lower(), ""))
            if not isinstance(value, (str, int, float, Said)) and value is not None:
                value = time_value(self, value) or value          # datetimes, dates, durations
            if isinstance(value, Said):
                shown = value.written if written else value.said
            else:
                shown = self.write(value, name.lower()) if written else self.say(value, name.lower())
            if name[:1].isupper():
                shown = shown[:1].upper() + shown[1:]
            out.append(shown)
        return "".join(out)

    def today(self):
        """Today, for "today" and "tomorrow" – a teacher with a place sets
        ``renderer.clock`` to a function giving its own date."""
        import datetime as dt
        clock = getattr(self, "clock", None)
        return clock() if clock else dt.date.today()

    def join(self, items: List[str], word: str = "and") -> str:
        """"Sofie, Emil and Ida" in the language (dialog ``word_and``), or
        with ``word="or"``: "the sound, the words or the answer" (``word_or``)."""
        items = [str(i) for i in items]
        if len(items) < 2:
            return "".join(items)
        return f'{", ".join(items[:-1])} {self.line("word_" + word)} {items[-1]}'

    def say(self, value, field: str = "") -> str:
        if self.say_value:
            said = self.say_value(value, field, self.lang)
            if said is not None:
                return said
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value)


    def write(self, value, field: str = "") -> str:
        if self.write_value:
            shown = self.write_value(value, field, self.lang)
            if shown is not None:
                return shown
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, list):
            sep = ", " if value and all(isinstance(v, int) for v in value) else " "
            return sep.join(str(v) for v in value)
        if self.say_value and isinstance(value, str) and not value.isdigit():
            said = self.say_value(value, field, self.lang)   # ids become words: "norway" -> "Norge"
            if said is not None:
                return said
        return str(value)


class Said:
    """A value said one way and written another – a field every text can use
    (Talk's ``fill``): ``Said.number("112")`` is said "1 1 2" and written "112"."""

    def __init__(self, said: str, written: Optional[str] = None):
        self.said, self.written = str(said), str(written if written is not None else said)

    @classmethod
    def number(cls, number: str) -> "Said":
        """A phone number said digit by digit: "116 111" -> "1 1 6, 1 1 1"."""
        groups = [g for g in str(number).replace("-", " ").split() if g]
        return cls(", ".join(" ".join(g) if g.isdigit() else g for g in groups), str(number))

    def __str__(self):
        return self.written

    def __eq__(self, other):
        return isinstance(other, Said) and (self.said, self.written) == (other.said, other.written)

    def __repr__(self):
        return f"Said({self.said!r}, {self.written!r})"


class FullDate:
    """A date always said in full ("Monday the 14th of December"), never as
    "today" or "tomorrow" – a night of shooting stars, a birthday.

    ``year``: None says it when it isn't this year, False never (a sentence
    that names the year itself: "In {year}, Easter Sunday is on {date}"),
    True always. ``weekday=False`` leaves the weekday out: "April 4th", "den
    fjerde april", "el 4 d'abril" (``date_plain`` – with the article the
    language puts before a date, where the weekday form has one)."""

    def __init__(self, day, year=None, weekday: bool = True):
        self.day, self.year, self.weekday = day, year, weekday


# ---- times, dates and durations, said and written in the language's way ---------
#
# A datetime field is a clock time ("15 35" said and "15.35" written in Danish,
# "3:35 PM" in English), a date field "today", "tomorrow", a weekday this week
# or "Monday the 14th of December" (said with ordinals where the language has
# them, written short), a timedelta "7 hours and 10 minutes". The words are
# teacher-core's own (clock_*, date_*, day_ordinals, weekday_N, date_month_N,
# dur_*), so a teacher only passes datetimes, dates and timedeltas.

def clock_words(r: "Renderer", when) -> Said:
    import datetime as dt
    when = when + dt.timedelta(seconds=30)          # to the nearest minute
    h, m = when.hour, when.minute
    twelve = r.has("clock_hours") and r.line("clock_hours").strip() == "12"
    data = {"hour": ((h % 12) or 12) if twelve else h, "mm": f"{m:02d}", "m": m,
            "ampm": r.line("clock_am" if h < 12 else "clock_pm") if r.has("clock_am") else ""}
    if m == 0 and r.has("clock_said_hour"):
        said = r.line("clock_said_hour", data)
    elif m < 10 and r.has("clock_said_low"):
        said = r.line("clock_said_low", data)
    else:
        said = r.line("clock_said", data)
    return Said(said.strip(), r.line("clock_written", data).strip())


def date_words(r: "Renderer", day, today=None, relative: bool = True, year=None, weekday: bool = True) -> Said:
    import datetime as dt
    today = today or r.today()
    if relative:
        if day == today:
            return Said(r.line("date_today"))
        if day == today + dt.timedelta(days=1):
            return Said(r.line("date_tomorrow"))
        if today < day < today + dt.timedelta(days=7):
            return Said(r.line(f"weekday_{day.weekday()}"))      # a weekday this week
    ordinals = [o.strip() for o in r.line("day_ordinals").split(",")] if r.has("day_ordinals") else []
    ordinals = ordinals if len(ordinals) == 31 and all(ordinals) else []
    month = f"date_month_{day.month}" if r.has(f"date_month_{day.month}") else f"month_{day.month}"
    data = {"weekday": r.line(f"weekday_{day.weekday()}"), "month": r.line(month),
            "day": day.day, "year": day.year}
    with_year = (day.year != today.year) if year is None else bool(year)
    key = ("date" if weekday else "date_plain") + ("_year" if with_year else "")
    written = r.line(key, data)
    if ordinals:
        data["day"] = ordinals[day.day - 1]
        return Said(r.line(key + "_said" if r.has(key + "_said") else key, data), written)
    return Said(written)


def duration_words(r: "Renderer", length) -> str:
    minutes = int(round(length.total_seconds() / 60))
    h, m = divmod(minutes, 60)
    parts = []
    if h:
        parts.append(r.line("dur_hour" if h == 1 else "dur_hours", {"n": h}))
    if m:
        parts.append(r.line("dur_minute" if m == 1 else "dur_minutes", {"n": m}))
    return r.join(parts) or r.line("dur_minutes", {"n": 0})


def _date_parser(r: "Renderer", value):
    """A language teacher-core has no words for: OpenVoiceOS' own
    ovos-date-parser, when it is installed (it covers many more languages)."""
    import datetime as dt
    try:
        import ovos_date_parser as dp
    except Exception:  # noqa: BLE001 – not installed, or not importable with this ovos-number-parser
        return None
    try:
        if isinstance(value, dt.datetime):
            return Said(dp.nice_time(value, lang=r.lang, speech=True),
                        dp.nice_time(value, lang=r.lang, speech=False))
        if isinstance(value, FullDate):
            return Said(dp.nice_date(dt.datetime.combine(value.day, dt.time()), lang=r.lang))
        if isinstance(value, dt.date):
            now = dt.datetime.combine(r.today(), dt.time())
            return Said(dp.nice_date(dt.datetime.combine(value, dt.time()), lang=r.lang, now=now))
        if isinstance(value, dt.timedelta):
            return Said(dp.nice_duration(value, lang=r.lang))
    except Exception:  # noqa: BLE001 – a language it doesn't have either
        return None
    return None


def time_value(r: "Renderer", value):
    """A Said for a datetime, date or timedelta (or FullDate) – None for anything else.

    teacher-core's own words where it has them (the 14 Emkay languages, the
    clock_*/date_*/dur_* texts); otherwise ovos-date-parser, if installed."""
    import datetime as dt
    if not r.has("clock_said"):
        got = _date_parser(r, value)
        if got is not None:
            return got
    if isinstance(value, dt.datetime):
        return clock_words(r, value)
    if isinstance(value, dt.date):
        return date_words(r, value)
    if isinstance(value, FullDate):
        return date_words(r, value.day, relative=False, year=value.year, weekday=value.weekday)
    if isinstance(value, dt.timedelta):
        return Said(duration_words(r, value))
    return None


def found(utterance: str, phrases: Dict[str, List[str]]) -> List[Tuple[str, int, str]]:
    """Every phrase of several vocs in a sentence, overlaps resolved:
    ``[(name, position, phrase)]`` in the order they were said. Where phrases
    overlap the longest wins – "free of charge" is ``gratis``, not ``free``;
    "både gratis og fri" is both. ``phrases``: name -> its phrases."""
    text = _words(utterance)
    hits = []
    for name, options in phrases.items():
        for phrase in options:
            p = _words(phrase)
            if not p:
                continue
            for m in re.finditer(r"(?<!\w)" + re.escape(p) + r"(?!\w)", text):
                hits.append((m.start(), m.end(), name, p))
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    taken, out = [], []
    for start, end, name, p in hits:
        if any(start < e and s < end for s, e in taken):
            continue
        taken.append((start, end))
        out.append((name, start, p))
    return sorted(out, key=lambda x: x[1])


class AnswerReader:
    """Commands from teacher-core's vocab, and answers from the teacher's own
    ``parse_answer(utterance, problem, lang)`` (None when it hears none)."""

    def __init__(self, lang: str, parse_answer: Optional[Callable] = None,
                 locale_roots: List[str] = ()):
        self.lang = lang
        self.parse_answer = parse_answer
        self.locale_roots = list(locale_roots)
        dirs = [d for d in (lang_dir(r, lang) or lang_dir(r, FALLBACK_LANG)
                            for r in [*locale_roots, CORE_LOCALE]) if d]
        self.dirs = dirs
        self.vocab = {}
        for name in (*COMMANDS, *TRUTH):
            for d in dirs:
                path = find_file(d, f"{name}.voc")
                if path:
                    self.vocab[name] = [_words(ln) for ln in _read_lines(path)]
                    break

    def _says(self, text: str, name: str) -> bool:
        return any(f" {phrase} " in text for phrase in self.vocab.get(name, []) if phrase)

    def phrases(self, name: str, core: bool = False) -> List[str]:
        """The phrases of ``name``.voc – the teacher's own first, then
        teacher-core's (only teacher-core's with ``core``)."""
        key = ("core:" if core else "") + name
        if key not in self.vocab:
            dirs = [d for d in (lang_dir(CORE_LOCALE, self.lang) or lang_dir(CORE_LOCALE, FALLBACK_LANG),) if d] \
                if core else self.dirs
            self.vocab[key] = []
            for d in dirs:
                path = find_file(d, f"{name}.voc")
                if path:
                    self.vocab[key] = [_words(ln) for ln in _read_lines(path)]
                    break
        return self.vocab[key]

    def said(self, utterance: str, name: str, core: bool = False) -> int:
        """How long the longest phrase of ``name``.voc in ``utterance`` is – 0
        for none. So a teacher can weigh teacher-core's "jeg har brug for en
        pause" against its own answer "en lille pause, hvor du rører dig"."""
        text = f" {_words(utterance)} "
        return max((len(p) for p in self.phrases(name, core) if p and f" {p} " in text), default=0)

    def found(self, utterance: str, names: List[str], core: bool = False) -> List[Tuple[str, int, str]]:
        """``speech.found`` with the phrases of these vocs (the teacher's own
        first): ``[(name, position, phrase)]``, the longest winning where they
        overlap – for a multiple-choice ``parse_answer``."""
        return found(utterance, {n: self.phrases(n, core) for n in names})

    def command(self, utterance: str) -> Optional[str]:
        """The command said – the one with the longest phrase, if more match."""
        best, length = None, 0
        for name in COMMANDS:
            n = self.said(utterance, name)
            if n > length:
                best, length = name, n
        return best

    def truth(self, utterance: str) -> Optional[str]:
        """"yes" for "rigtigt", "sandt", "that's right"; "no" for "forkert",
        "falsk", "not true" – how children answer true-or-false questions."""
        text = f" {_words(utterance)} "
        if self._says(text, "false"):      # first: "not true" holds "true"
            return "no"
        if self._says(text, "true"):
            return "yes"
        return None

    def _part_of_answer(self, utterance: str, cmd: str, choices) -> bool:
        """Could the command's phrase be just a part of an answer? Only for
        yes/no (and any command but stop and a break on a choice problem), and
        only when more was said than the command's own phrase."""
        if cmd in ("stop", "pause"):
            return False
        if cmd not in ("yes", "no") and not choices:
            return False
        return self.said(utterance, cmd) < len(_words(utterance))

    def read(self, utterance: str, problem=None):
        """("answer", value) | ("command", name) | ("nothing", None).

        A command wins unless the utterance holds digits: Danish "giv mig et
        hint" holds the number word "et", but it asks for a hint.

        For a problem with choices, the teacher's ``opt_<choice>.voc`` are
        heard first (the longest phrase wins, and wins over a shorter
        command), then "the first / second / third one", then the teacher's
        own ``parse_answer``.
        """
        choices = getattr(problem, "choices", None) or []
        if "yes" in choices and "no" in choices:
            said = self.truth(utterance)
            if said:
                return "answer", said
        cmd = self.command(utterance)
        if cmd in ("yes", "no") and problem is not None and cmd in (getattr(problem, "choices", None) or []):
            return "answer", cmd                      # "is 91 a prime?" – "no" is the answer, not a command
        if cmd and problem is not None and self.parse_answer and self._part_of_answer(utterance, cmd, choices):
            # "no god", "no idea": the command's word is only part of an answer
            value = self.parse_answer(utterance, problem, self.lang)
            if value is not None and value != "":
                return "answer", value
        if choices:
            # the teacher's own words for a choice (opt_<choice>.voc), the
            # longest phrase winning – "only the pepper" over "the pepper"
            heard = sorted(((self.said(utterance, f"opt_{c}"), c) for c in choices), key=lambda x: -x[0])
            best = heard[0][0] if heard else 0
            if best and (len(heard) == 1 or heard[1][0] != best) \
                    and (not cmd or best > self.said(utterance, cmd, core=True)):
                return "answer", heard[0][1]
        if cmd and not re.search(r"\d", utterance or ""):
            return "command", cmd
        if choices:
            nth = [i for i, name in enumerate(("choice_first", "choice_second", "choice_third"))
                   if self.said(utterance, name, core=True)]
            if len(nth) == 1 and nth[0] < len(choices):
                # a choice named outright wins: Portuguese "segunda-feira" (Monday)
                # holds "segunda" (the second one)
                named = self.parse_answer(utterance, problem, self.lang) if self.parse_answer else None
                if named in choices:
                    return "answer", named
                return "answer", choices[nth[0]]         # "the second one"
        value = self.parse_answer(utterance, problem, self.lang) if self.parse_answer else utterance
        if value is not None and value != "":
            return "answer", value
        if cmd:
            return "command", cmd
        return "nothing", None


# ---- speech in more than one language ---------------------------------------
#
# A line can have parts in another language than the teacher's: "Hund hedder
# <lang=en-US>dog</lang> på engelsk." The skill says each part as its own
# speak message with that part's ``lang``, so the TTS picks a voice for it;
# the board shows the line without the marks.

_LANG = re.compile(r"<lang=([A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*)>(.*?)</lang>", re.S)


def in_lang(text: str, lang: str) -> str:
    """``text`` marked as said in ``lang`` – for a dialog value or a line."""
    return f"<lang={lang}>{text}</lang>" if text and lang else text or ""


def parts(text, lang: Optional[str] = None):
    """[(text, lang)] of a line: ``lang`` (None: the teacher's own) for the
    unmarked parts, the marked language for the rest. ``text`` may also be a
    list of strings and (text, lang) pairs."""
    if isinstance(text, (list, tuple)):
        out = []
        for part in text:
            out += parts(part[0], part[1]) if isinstance(part, tuple) else parts(part, lang)
        return _joined(out)
    out, at = [], 0
    for m in _LANG.finditer(text or ""):
        out.append((text[at:m.start()], lang))
        out.append((m.group(2), m.group(1)))
        at = m.end()
    out.append(((text or "")[at:], lang))
    return _joined(out)


_PUNCT_START = re.compile(r"^[^\w\s]+")


def _joined(out):
    """Neighbouring parts in the same language as one; no empty parts.
    Punctuation right after a part goes with that part ("dog?", "für!"), and a
    part with no letters or digits is never said on its own."""
    moved = []
    for t, lang in out:
        lead = _PUNCT_START.match(t) if moved else None
        if lead:                                  # "?" or "!," right after the part before
            moved[-1] = (moved[-1][0] + lead.group(0), moved[-1][1])
            t = t[lead.end():]
        moved.append((t, lang))
    joined = []
    for t, lang in moved:
        if not t.strip():
            continue
        if not any(ch.isalnum() for ch in t) and joined:
            space = " " if t[:1].isspace() else ""
            joined[-1] = (joined[-1][0] + space + t.strip(), joined[-1][1])
            continue
        if joined and joined[-1][1] == lang:
            joined[-1] = (joined[-1][0] + " " + t.strip(), lang)
        else:
            joined.append((t.strip(), lang))
    return joined


def plain(text: str) -> str:
    """A line without its language marks, for the screen."""
    return _LANG.sub(lambda m: m.group(2), text or "")
