"""The teacher pipeline: one place that decides which teacher gets "teach me …".

With many teachers (maths, reading, language, religion …) every one of them
used to register its own "teach me {topic}", and Padatious picked one more or
less at random. The pipeline sits before Padatious in ``intents.pipeline``::

    "intents": {"pipeline": ["…", "ovos-teacher-pipeline-high",
                             "padatious_high", "…", "ovos-teacher-pipeline-medium",
                             "…", "ovos-teacher-pipeline-low", "fallback_low"]}

and knows nothing about the subjects itself. Every teacher announces its
subject and its topics when it starts, and again when the pipeline asks
(``ovos.teacher.pipeline.ping``)::

    ovos.teacher.announce  {"teacher_id": "math", "skill_id": "…",
                            "langs": {"da-DK": {"subject": ["matematik", …],
                                                "topics": {"fractions": ["brøker", …]}}}}

The ways of asking are shared – ``locale/<lang>/pipeline.json`` in
teacher-core, in every language: a lesson ("teach me …", "can you teach me
…"), quick practice ("shall we do some … exercises"), a quiz, a review, an
explanation, and school time with no topic ("school time", "teach me
something"). The topic decides the teacher – the longest topic phrase wins,
and a subject alone ("teach me maths") goes to that teacher, which picks the
topic itself. When two teachers are equally good, the first asks "Do you
mean maths or Danish?" and hands over.

The match is a bus message to the teacher, ``ovos.teacher.<id>.request``
with ``{"mode", "topic", "utterance", "count", …}``; TeacherSkill handles it
(skill.py), so a teacher's own code doesn't change.

- high: a whole sentence in the shared phrases, with a topic a teacher has,
  a subject, or school time.
- medium: a word for learning ("learn", "practise", "quiz") and a topic or
  subject somewhere in the sentence ("I'd like some fractions to practise").
- low: a whole sentence in the shared phrases with a topic nobody teaches
  ("teach me to juggle") – a teacher says what can be learned instead.
"""
import itertools
import json
import re
from os.path import dirname, isfile, join
from typing import Dict, List, Optional, Tuple

try:
    from ovos_plugin_manager.templates.pipeline import ConfidenceMatcherPipeline, IntentHandlerMatch
except ImportError:                                   # without OVOS (the tests of the phrases)
    class ConfidenceMatcherPipeline:                  # type: ignore
        def __init__(self, bus=None, config=None):
            self.bus, self.config = bus, config or {}

    class IntentHandlerMatch:                         # type: ignore
        def __init__(self, match_type, match_data=None, skill_id=None, utterance=None, updated_session=None):
            self.match_type, self.match_data = match_type, match_data
            self.skill_id, self.utterance = skill_id, utterance

try:
    from ovos_bus_client.message import Message
except ImportError:                                   # pragma: no cover
    Message = None

CORE_LOCALE = join(dirname(__file__), "locale")
PHRASES = "pipeline.json"
PIPELINE_ID = "ovos-teacher-pipeline"
KINDS = ("school", "quiz", "review", "explain", "quick", "lesson")   # the order a tie between kinds is settled in
MAX_VARIANTS = 400                                    # per template, a guard against typos like ((((


# ---- the phrases -------------------------------------------------------------
def expand(template: str) -> List[str]:
    """Every sentence a template says: ``(a|b)`` is one of them, ``[x]`` is
    optional. ``"(teach|show) me [some] {topic}"`` -> four sentences."""
    parts, i, n = [], 0, len(template)
    while i < n:
        c = template[i]
        if c in "([":
            close = ")" if c == "(" else "]"
            depth, j = 1, i + 1
            while j < n and depth:
                if template[j] == c:
                    depth += 1
                elif template[j] == close:
                    depth -= 1
                j += 1
            inner = template[i + 1:j - 1]
            options = _split_top(inner)
            if c == "[":
                options = options + [""]
            parts.append([v for o in options for v in (expand(o) if o.strip() else [""])])
            i = j
        else:
            j = i
            while j < n and template[j] not in "([":
                j += 1
            parts.append([template[i:j]])
            i = j
    out = []
    for combo in itertools.islice(itertools.product(*parts), MAX_VARIANTS):
        s = re.sub(r"\s+", " ", "".join(combo)).strip()
        if s and s not in out:
            out.append(s)
    return out


def _split_top(text: str) -> List[str]:
    """``a|b(c|d)`` -> ``["a", "b(c|d)"]``: split on | outside brackets."""
    out, depth, cur = [], 0, ""
    for c in text:
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == "|" and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
    out.append(cur)
    return out


def normalize(text: str) -> str:
    """Lower case, words only: "Kan du lære mig brøker?" -> "kan du lære mig brøker"."""
    text = (text or "").lower().replace("’", "'")
    text = re.sub(r"[^\w'\s]", " ", text)           # "apprends-moi" is "apprends moi"
    return re.sub(r"\s+", " ", text.replace("_", " ")).strip()


def _pattern(sentence: str):
    """A sentence with ``{topic}`` / ``{count}`` as a regular expression."""
    out = ""
    for piece in re.split(r"(\{topic\}|\{count\})", normalize_template(sentence)):
        if piece == "{topic}":
            out += r"(?P<topic>.+?)"
        elif piece == "{count}":
            out += r"(?P<count>\S+)"
        else:
            out += re.escape(piece).replace(r"\ ", " ")
    return re.compile("^" + out + "$")


def normalize_template(sentence: str) -> str:
    keep = re.split(r"(\{topic\}|\{count\})", sentence)
    return " ".join(p if p in ("{topic}", "{count}") else normalize(p) for p in keep if p.strip()).strip()


class Phrases:
    """The shared ways of asking in one language, from ``pipeline.json``::

        {"lesson": ["teach me {topic}", "can you teach me {topic}", …],
         "quick": [...], "quiz": [...], "review": [...], "explain": [...],
         "school": ["school time", "teach me something", …],
         "words": {"lesson": ["learn", …], "quick": ["practise", …], …},
         "polite": ["please", "emkay", …]}
    """

    def __init__(self, table: dict):
        self.table = table
        self.patterns: List[Tuple[str, str, "re.Pattern"]] = []   # (kind, sentence, pattern)
        self.school: set = set()
        for kind in KINDS:
            for template in table.get(kind, []):
                for sentence in expand(template):
                    if kind == "school" and "{" not in sentence:
                        self.school.add(normalize(sentence))
                    else:
                        self.patterns.append((kind, sentence, _pattern(sentence)))
        # the most words outside {topic} first: "can you teach me {topic}" over "teach me {topic}"
        self.patterns.sort(key=lambda p: -len(re.sub(r"\{\w+\}", "", p[1])))
        self.words = {k: [normalize(w) for v in table.get("words", {}).get(k, []) for w in expand(v)]
                      for k in KINDS}
        self.polite = sorted({normalize(w) for v in table.get("polite", []) for w in expand(v)},
                             key=len, reverse=True)

    @classmethod
    def load(cls, lang: str, root: str = CORE_LOCALE) -> Optional["Phrases"]:
        from .speech import lang_dir
        d = lang_dir(root, lang)
        path = join(d, PHRASES) if d else None
        if not path or not isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def strip(self, utterance: str) -> str:
        """Without "please", "hey emkay" and the like at either end."""
        text = normalize(utterance)
        changed = True
        while changed and text:
            changed = False
            for w in self.polite:
                if text == w:
                    return ""
                if text.startswith(w + " "):
                    text, changed = text[len(w) + 1:], True
                elif text.endswith(" " + w):
                    text, changed = text[:-len(w) - 1], True
        return text

    def sentence(self, utterance: str) -> Optional[Tuple[str, str, Optional[str]]]:
        """(kind, topic, count) when the whole sentence is a way of asking."""
        text = self.strip(utterance)
        if not text:
            return None
        if text in self.school:
            return "school", "", None
        for kind, _, pattern in self.patterns:
            m = pattern.match(text)
            if m:
                d = m.groupdict()
                return kind, (d.get("topic") or "").strip(), d.get("count")
        return None

    def kind_word(self, utterance: str) -> Optional[str]:
        """The kind a learning word in the sentence points at ("practise" -> quick)."""
        text = f" {normalize(utterance)} "
        best, best_len = None, 0
        for kind in KINDS:
            for w in self.words.get(kind, []):
                if w and f" {w} " in text and len(w) > best_len:
                    best, best_len = kind, len(w)
        return best


# ---- the teachers ------------------------------------------------------------
class Registry:
    """What every teacher has said it teaches."""

    def __init__(self):
        self.teachers: Dict[str, dict] = {}            # teacher_id -> announce data
        self.order: List[str] = []

    def announce(self, data: dict):
        tid = data.get("teacher_id")
        if not tid:
            return
        if tid not in self.order:
            self.order.append(tid)
        self.teachers[tid] = data

    def forget(self, tid: str):
        self.teachers.pop(tid, None)
        if tid in self.order:
            self.order.remove(tid)

    def _lang(self, data: dict, lang: str) -> Optional[dict]:
        langs = data.get("langs") or {}
        if lang in langs:
            return langs[lang]
        short = lang.split("-")[0].lower()
        for code, table in langs.items():
            if code.split("-")[0].lower() == short:
                return table
        return None

    def in_lang(self, lang: str) -> List[str]:
        return [t for t in self.order if self._lang(self.teachers[t], lang)]

    def subject_name(self, tid: str, lang: str) -> str:
        table = self._lang(self.teachers.get(tid, {}), lang) or {}
        names = table.get("subject") or []
        return names[0] if names else tid

    def find(self, text: str, lang: str) -> Tuple[List[str], bool]:
        """The teachers of a topic: ``([teacher_id, …], subject_only)``.
        The longest phrase wins; teachers whose phrases are equally long are
        all returned (a tie). ``subject_only``: only a subject was named
        ("maths"), no topic of it."""
        from .speech import found
        text = normalize(text)
        if not text:
            return [], False
        best: Dict[str, Tuple[int, bool]] = {}
        for tid in self.in_lang(lang):
            table = self._lang(self.teachers[tid], lang)
            phrases = {f"t:{eid}": ps for eid, ps in (table.get("topics") or {}).items()}
            phrases["s:"] = table.get("subject") or []
            for name, _, phrase in found(text, phrases):
                score = len(phrase)
                subject = name == "s:"
                old = best.get(tid)
                # a topic beats the subject at the same length
                if not old or score > old[0] or (score == old[0] and old[1] and not subject):
                    best[tid] = (score, subject)
        if not best:
            return [], False
        top = max(s for s, _ in best.values())
        tids = [t for t in self.in_lang(lang) if t in best and best[t][0] == top]
        return tids, all(best[t][1] for t in tids)


# ---- the plugin --------------------------------------------------------------
class TeacherPipeline(ConfidenceMatcherPipeline):
    """``ovos-teacher-pipeline`` – see the top of this file."""

    def __init__(self, bus=None, config: Optional[Dict] = None):
        super().__init__(bus=bus, config=config)
        self.registry = Registry()
        self._phrases: Dict[str, Optional[Phrases]] = {}
        if self.bus is not None and hasattr(self.bus, "on"):
            self.bus.on("ovos.teacher.announce", self.handle_announce)
            self.bus.on("ovos.teacher.gone", self.handle_gone)
            self.bus.on("mycroft.ready", self.ping)
            self.ping()

    # ---- the teachers tell what they teach ---------------------------------
    def ping(self, _=None):
        if Message is not None and self.bus is not None and hasattr(self.bus, "emit"):
            self.bus.emit(Message("ovos.teacher.pipeline.ping"))

    def handle_announce(self, message):
        self.registry.announce(message.data)

    def handle_gone(self, message):
        self.registry.forget(message.data.get("teacher_id", ""))

    def phrases(self, lang: str) -> Optional[Phrases]:
        if lang not in self._phrases:
            self._phrases[lang] = Phrases.load(lang)
        return self._phrases[lang]

    # ---- matching -----------------------------------------------------------
    def _match(self, tid: str, mode: str, utterance: str, lang: str, **data) -> IntentHandlerMatch:
        t = self.registry.teachers[tid]
        payload = {"mode": mode, "utterance": utterance, "lang": lang, "teacher_id": tid}
        payload.update({k: v for k, v in data.items() if v is not None})
        return IntentHandlerMatch(match_type=f"ovos.teacher.{tid}.request", match_data=payload,
                                  skill_id=t.get("skill_id"), utterance=utterance)

    def _route(self, kind: str, topic: str, count, utterance: str, lang: str) -> Optional[IntentHandlerMatch]:
        reg = self.registry
        teachers = reg.in_lang(lang)
        if not teachers:
            return None
        if kind == "school":
            lead = teachers[0]
            return self._match(lead, "school", utterance, lang, teachers=teachers,
                               names={t: reg.subject_name(t, lang) for t in teachers})
        tids, subject_only = reg.find(topic, lang)
        if not tids:
            return None
        topic = "" if subject_only else topic
        if len(tids) > 1:
            return self._match(tids[0], "ask", utterance, lang, topic=topic, count=count, asked=kind,
                               choices=tids, names={t: reg.subject_name(t, lang) for t in tids})
        return self._match(tids[0], kind, utterance, lang, topic=topic, count=count)

    def match_high(self, utterances: List[str], lang: str, message=None) -> Optional[IntentHandlerMatch]:
        phrases = self.phrases(lang)
        if not phrases:
            return None
        for utt in utterances:
            said = phrases.sentence(utt)
            if not said:
                continue
            kind, topic, count = said
            m = self._route(kind, topic, count, utt, lang)
            if m:
                return m
        return None

    def match_medium(self, utterances: List[str], lang: str, message=None) -> Optional[IntentHandlerMatch]:
        phrases = self.phrases(lang)
        if not phrases:
            return None
        for utt in utterances:
            kind = phrases.kind_word(utt)
            if not kind or kind == "school":
                continue
            m = self._route(kind, phrases.strip(utt), None, utt, lang)
            if m:
                # the whole sentence was the topic: keep what the teacher can use
                if m.match_data.get("topic") and m.match_data["mode"] != "ask":
                    m.match_data["topic"] = ""
                return m
        return None

    def match_low(self, utterances: List[str], lang: str, message=None) -> Optional[IntentHandlerMatch]:
        phrases = self.phrases(lang)
        if not phrases:
            return None
        teachers = self.registry.in_lang(lang)
        if not teachers:
            return None
        for utt in utterances:
            said = phrases.sentence(utt)
            if said and said[0] in ("lesson", "quick", "explain") and said[1]:
                return self._match(teachers[0], "unknown", utt, lang, topic=said[1], teachers=teachers,
                                   names={t: self.registry.subject_name(t, lang) for t in teachers})
        return None
