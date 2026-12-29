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

The catalogue (catalog.py, docs/catalog.md): at high, when the topic is known
better by a teacher that hasn't announced itself, the pipeline handles it
itself – loading it (the device answers ``ovos.teacher.load``), offering to
fetch it (``ovos.pip.install``, going online for a moment if the device is
local only), or, for a guarded teacher, saying where it is turned on – and
asks the question again when that teacher announces itself. Where someone else
says yes to new skills (``skills.installer.ask`` in mycroft.conf, as in Emkay
Home) nothing is fetched from here: it asks (``ovos.skills.ask``), and
ovos-skill-store says how it went.
"""
import itertools
import json
import re
import time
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

try:
    from ovos_config.config import Configuration
except ImportError:                                   # without OVOS
    Configuration = dict                              # type: ignore

CORE_LOCALE = join(dirname(__file__), "locale")
PHRASES = "pipeline.json"
PIPELINE_ID = "ovos-teacher-pipeline"
KINDS = ("school", "quiz", "review", "explain", "quick", "lesson")   # the order a tie between kinds is settled in
REMIND = "remind"                                     # a review, but only of a topic said on its own (see Phrases)
MAX_VARIANTS = 400                                    # per template, a guard against typos like ((((

# the catalogue (catalog.py, docs/catalog.md): a teacher that knows it but isn't here
MISSING = f"{PIPELINE_ID}.missing"                    # the pipeline's own handlers
FETCH = f"{PIPELINE_ID}.fetch"
DECLINE = f"{PIPELINE_ID}.decline"
WAIT_REPLY = 1.0          # s: how long the device has to answer ovos.teacher.load / ovos.local_only.status
OFFER_TIME = 60           # s: how long "shall I fetch it?" waits for yes or no
ASK_AGAIN_TIME = 5 * 60   # s: a question is asked again if its teacher is ready within this
INSTALL_TIME = 4 * 60     # s: how long fetching a teacher may take
MAX_ARTICLE = 5           # letters: "the ", "den " beside a topic said on its own
MIN_SUGGEST_TOPIC = 4     # letters: a shorter topic phrase in a question offers no teacher
SUGGEST_AGAIN = 24 * 3600 # s: a teacher is offered for a topic at most once in this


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
         "remind": ["remind me about {topic}", "repeat {topic}"],
         "words": {"lesson": ["learn", …], "quick": ["practise", …], …},
         "polite": ["please", "emkay", …]}

    ``remind`` are ways to ask for a review that are first of all something
    else: "remind me about the bins at seven" is a reminder and "repeat after
    me …" is the parrot's. They count only when the topic is all there is:
    "remind me about fractions".
    """

    def __init__(self, table: dict):
        self.table = table
        self.patterns: List[Tuple[str, str, "re.Pattern"]] = []   # (kind, sentence, pattern)
        self.school: set = set()
        for kind in (*KINDS, REMIND):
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
        tids, subject_only, _ = self.find_scored(text, lang)
        return tids, subject_only

    def find_scored(self, text: str, lang: str) -> Tuple[List[str], bool, int]:
        """``find`` and the length of the phrase that won (0: none)."""
        tables = {t: self._lang(self.teachers[t], lang) for t in self.in_lang(lang)}
        return best_of(text, tables, self.in_lang(lang))


def best_of(text: str, tables: Dict[str, dict], order: List[str]) -> Tuple[List[str], bool, int]:
    """The teachers among ``tables`` (teacher_id -> ``{"subject", "topics"}``)
    whose phrase in ``text`` is longest: ``([teacher_id, …], subject_only, length)``."""
    from .speech import found
    text = normalize(text)
    if not text:
        return [], False, 0
    best: Dict[str, Tuple[int, bool]] = {}
    for tid in order:
        table = tables.get(tid) or {}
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
        return [], False, 0
    top = max(s for s, _ in best.values())
    tids = [t for t in order if t in best and best[t][0] == top]
    return tids, all(best[t][1] for t in tids), top


# ---- the plugin --------------------------------------------------------------
class TeacherPipeline(ConfidenceMatcherPipeline):
    """``ovos-teacher-pipeline`` – see the top of this file."""

    def __init__(self, bus=None, config: Optional[Dict] = None):
        super().__init__(bus=bus, config=config)
        self.registry = Registry()
        self._phrases: Dict[str, Optional[Phrases]] = {}
        self._catalog: Dict[str, Dict[str, dict]] = {}     # lang -> the catalogue's teachers
        self._yesno: Dict[str, Dict[str, List[str]]] = {}  # lang -> core's yes.voc / no.voc
        self.offers: Dict[str, dict] = {}                  # session -> a teacher offered, waiting for yes/no
        self.waiting: Dict[str, List[Tuple[float, object]]] = {}  # teacher_id -> questions to ask again
        self.wait_reply = float(self.config.get("wait_reply", WAIT_REPLY))
        self.use_catalog = bool(self.config.get("catalog", True))
        # after another skill answered a question on a teacher's topic: offer
        # the teacher, to explain it deeper and show it (docs/catalog.md)
        self.suggest = bool(self.config.get("suggest", True))
        self.answered: Dict[str, dict] = {}                # session -> a common query answer going on
        self.suggested: Dict[Tuple[str, str], float] = {}  # (teacher_id, topic) -> when offered
        if self.bus is not None and hasattr(self.bus, "on"):
            self.bus.on("ovos.teacher.announce", self.handle_announce)
            self.bus.on("ovos.teacher.gone", self.handle_gone)
            self.bus.on("ovos.teacher.learner.forget", self.handle_forget)
            self.bus.on("mycroft.ready", self.ping)
            self.bus.on(MISSING, self.handle_missing)
            self.bus.on(FETCH, self.handle_fetch)
            self.bus.on(DECLINE, self.handle_decline)
            self.bus.on("ovos.intent.matched", self.handle_matched)
            self.bus.on("ovos.utterance.handled", self.handle_handled)
            # teacher-core's control-panel page saved intents.ovos-teacher-pipeline
            self.bus.on("ovos.teacher.pipeline.config", self.handle_config)
            self.ping()

    def handle_config(self, message):
        """The settings as the control panel saved them – in use at once."""
        conf = (message.data or {}).get("config") or {}
        if "suggest" in conf:
            self.suggest = bool(conf["suggest"])
        if "catalog" in conf:
            self.use_catalog = bool(conf["catalog"])

    # ---- the teachers tell what they teach ---------------------------------
    def ping(self, _=None):
        if Message is not None and self.bus is not None and hasattr(self.bus, "emit"):
            self.bus.emit(Message("ovos.teacher.pipeline.ping"))

    def handle_announce(self, message):
        self.registry.announce(message.data)
        # a teacher that was being loaded or fetched: ask its questions again
        tid = message.data.get("teacher_id")
        now = time.time()
        for t, asked in self.waiting.pop(tid, []):
            # the question again (recognizer_loop:utterance), or – after
            # "shall the teacher explain it deeper?" – the teacher's explanation
            if now - t <= ASK_AGAIN_TIME and Message is not None:
                self.bus.emit(Message(asked.msg_type, dict(asked.data), dict(asked.context or {})))

    def handle_forget(self, message):
        """Everything the teachers keep about somebody, away – also when no teacher is loaded now."""
        from .progress import Progress
        name = (message.data or {}).get("name")
        if isinstance(name, str) and name.strip():
            Progress().forget(name)
            self.bus.emit(message.response({"done": True}))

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

    def _route(self, kind: str, topic: str, count, utterance: str, lang: str,
               catalog: bool = False) -> Optional[IntentHandlerMatch]:
        reg = self.registry
        teachers = reg.in_lang(lang)
        whole = kind == REMIND
        if whole:
            kind = "review"
        if kind == "school":
            if not teachers:
                return None
            lead = teachers[0]
            return self._match(lead, "school", utterance, lang, teachers=teachers,
                               names={t: reg.subject_name(t, lang) for t in teachers})
        tids, subject_only, score = reg.find_scored(topic, lang)
        if whole and not self._only_the_topic(topic, score):
            tids = []
        if catalog and self._clearly_learning(kind, topic, utterance, lang):
            # a teacher that isn't here knows it better (a longer phrase): offer that one
            missing = self.missing(topic, lang)
            if missing and missing[1] > score and not (whole and not self._only_the_topic(topic, missing[1])):
                return self._missing_match(missing[0], kind, topic, utterance, lang)
        if not tids:
            return None
        topic = "" if subject_only else topic
        if len(tids) > 1:
            return self._match(tids[0], "ask", utterance, lang, topic=topic, count=count, asked=kind,
                               choices=tids, names={t: reg.subject_name(t, lang) for t in tids})
        return self._match(tids[0], kind, utterance, lang, topic=topic, count=count)

    def match_high(self, utterances: List[str], lang: str, message=None) -> Optional[IntentHandlerMatch]:
        answer = self._offer_answer(utterances, lang, message)
        if answer:
            return answer
        phrases = self.phrases(lang)
        if not phrases:
            return None
        for utt in utterances:
            said = phrases.sentence(utt)
            if not said:
                continue
            kind, topic, count = said
            m = self._route(kind, topic, count, utt, lang, catalog=self.use_catalog)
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

    # ---- the catalogue: who knows it, when that teacher isn't here ---------
    #
    # A topic only a teacher in the catalogue (catalog.py) knows goes to the
    # pipeline's own handlers (docs/catalog.md):
    #   - installed but not loaded yet (Emkay loads teachers when first needed):
    #     the device answers ovos.teacher.load with "loading"; say it takes a
    #     moment, and ask the question again when the teacher has announced
    #   - not installed: offer to fetch it (ovos.pip.install); local only:
    #     ask to go online for a moment first, and go offline again after
    #   - guarded (body, brain, rights): never fetched by voice – say where
    #     it is turned on
    def catalog(self, lang: str) -> Dict[str, dict]:
        if lang not in self._catalog:
            from .catalog import load
            self._catalog[lang] = load(lang)
        return self._catalog[lang]

    @staticmethod
    def _only_the_topic(topic: str, score: int) -> bool:
        """The phrase that was found is all of the topic, but for an article."""
        return bool(score) and len(normalize(topic)) - score <= MAX_ARTICLE

    def _clearly_learning(self, kind: str, topic: str, utterance: str, lang: str) -> bool:
        """Only a sentence that is surely about learning brings in a teacher
        that isn't here – offering to fetch one is more than routing to one
        that is. "How does the heart work?" (explain) is left to Wikipedia,
        and the loose lesson phrases ("let's make food", "time for bed") need
        a learning word ("learn", "teach", "lesson") beside the topic: in
        "time to learn" it is the topic, and that is for a skill to say.
        Practice, a quiz and a review are learning by their phrases ("test me
        on …")."""
        if kind in ("quick", "quiz", "review"):
            return True
        if kind != "lesson":
            return False
        phrases = self.phrases(lang)
        beside = f" {normalize(utterance)} ".replace(f" {normalize(topic)} ", " ", 1) if topic else utterance
        return bool(phrases and phrases.kind_word(beside))

    def missing(self, text: str, lang: str) -> Optional[Tuple[str, int]]:
        """The catalogue's teacher that isn't here and knows ``text`` best,
        and the length of its phrase – or None."""
        tables = {t: e for t, e in self.catalog(lang).items() if t not in self.registry.teachers}
        if not tables:
            return None
        tids, _, score = best_of(text, tables, sorted(tables))
        return (tids[0], score) if tids else None

    def _missing_match(self, tid: str, kind: str, topic: str, utterance: str, lang: str) -> IntentHandlerMatch:
        return IntentHandlerMatch(match_type=MISSING, skill_id=PIPELINE_ID, utterance=utterance,
                                  match_data={"teacher_id": tid, "mode": kind, "topic": topic,
                                              "utterance": utterance, "lang": lang})

    @staticmethod
    def _session(message) -> str:
        ctx = getattr(message, "context", None) or {}
        sess = ctx.get("session") or {}
        return sess.get("session_id", "default") if isinstance(sess, dict) else "default"

    def _yes_no(self, utterance: str, lang: str) -> Optional[str]:
        """"yes", "no" or None, from teacher-core's own yes.voc and no.voc."""
        if lang not in self._yesno:
            from .catalog import _voc
            from .speech import lang_dir
            d = lang_dir(CORE_LOCALE, lang)
            self._yesno[lang] = {k: _voc(d, k) for k in ("yes", "no")} if d else {}
        from .speech import found
        hits = found(utterance, self._yesno[lang])
        if not hits:
            return None
        # the longest phrase decides: "nej tak" is no, even with a yes in it somewhere
        names = {n for n, _, _ in hits}
        if len(names) == 1:
            return names.pop()
        return max(hits, key=lambda h: len(h[2]))[0]

    def _offer_answer(self, utterances: List[str], lang: str, message) -> Optional[IntentHandlerMatch]:
        """The answer to "shall I fetch it?", while that question is open."""
        if not self.offers:
            return None
        sid = self._session(message)
        offer = self.offers.pop(sid, None)
        if not offer or time.time() - offer["t"] > OFFER_TIME:
            return None
        for utt in utterances:
            said = self._yes_no(utt, lang)
            if not said:
                continue
            data = dict(offer["data"], answer=utt)
            if said == "yes" and offer.get("status") == "here":
                # a teacher that is here explains it
                tid = data["teacher_id"]
                if tid in self.registry.teachers:
                    return self._match(tid, "explain", data.get("utterance", ""), lang,
                                       topic=data.get("topic", ""))
                return None
            if said == "yes" and offer.get("status") == "installed":
                return IntentHandlerMatch(match_type=MISSING, skill_id=PIPELINE_ID, utterance=utt,
                                          match_data=data)     # loaded, then it explains
            return IntentHandlerMatch(match_type=FETCH if said == "yes" else DECLINE,
                                      skill_id=PIPELINE_ID, utterance=utt, match_data=data)
        return None          # something else was said: the offer is dropped

    # ---- the handlers ---------------------------------------------------------
    def _ask(self, msg_type: str, data: dict, message, timeout: Optional[float] = None) -> Optional[dict]:
        """Ask the device; its answer's data, or None when nothing answers."""
        if Message is None or not hasattr(self.bus, "wait_for_response"):
            return None
        reply = self.bus.wait_for_response(Message(msg_type, data, dict(getattr(message, "context", None) or {})),
                                           f"{msg_type}.response", timeout=timeout or self.wait_reply)
        return reply.data if reply else None

    def _wait_any(self, send, msg_types: List[str], timeout: float) -> Optional[object]:
        """Emit ``send`` and wait for the first of ``msg_types``."""
        import threading
        got, done = [], threading.Event()

        def heard(m):
            got.append(m)
            done.set()
        for t in msg_types:
            self.bus.on(t, heard)
        try:
            self.bus.emit(send)
            done.wait(timeout)
        finally:
            for t in msg_types:
                self.bus.remove(t, heard)
        return got[0] if got else None

    def _say(self, message, key: str, data: dict, lang: str, expect_response: bool = False):
        from .speech import Renderer
        text = Renderer(lang).line(key, data)
        ctx = dict(getattr(message, "context", None) or {}, skill_id=PIPELINE_ID)
        self.bus.emit(Message("speak", {"utterance": text, "expect_response": expect_response, "lang": lang,
                                        "meta": {"dialog": key, "skill": PIPELINE_ID}}, ctx))

    def _done(self, message):
        """The handler's done-signal, so OVOS ends the utterance (ovos.utterance.handled)."""
        ctx = dict(getattr(message, "context", None) or {}, skill_id=PIPELINE_ID)
        self.bus.emit(Message("mycroft.skill.handler.complete", {"name": message.msg_type}, ctx))

    def _asked(self, data: dict, message):
        """The question as it was asked, to ask again when its teacher is here –
        or, after "shall the teacher explain it deeper?", the teacher's explanation."""
        ctx = dict(getattr(message, "context", None) or {})
        if data.get("explain"):
            tid = data.get("teacher_id", "")
            return Message(f"ovos.teacher.{tid}.request",
                           {"mode": "explain", "topic": data.get("topic", ""), "teacher_id": tid,
                            "utterance": data.get("utterance", ""), "lang": data.get("lang")}, ctx)
        return Message("recognizer_loop:utterance", {"utterances": [data.get("utterance", "")],
                                                     "lang": data.get("lang")}, ctx)

    def _wait_for(self, tid: str, data: dict, message):
        self.waiting.setdefault(tid, []).append((time.time(), self._asked(data, message)))

    def _entry(self, data: dict) -> Tuple[str, dict, dict]:
        tid = data.get("teacher_id", "")
        entry = self.catalog(data.get("lang", "")).get(tid, {})
        names = entry.get("subject") or [tid]
        return tid, entry, {"subject": names[0]}

    def handle_missing(self, message):
        """A teacher in the catalogue knows it, and it hasn't announced itself."""
        data = dict(message.data)
        lang = data.get("lang", "")
        tid, entry, said = self._entry(data)
        try:
            if entry.get("guarded"):
                # set up and turned on in the control panel, never fetched by voice;
                # the one asking may be a grown-up, so no "ask a grown-up" (docs/words.md)
                return self._say(message, "catalog_guarded", said, lang)
            state = self._ask("ovos.teacher.load", {"teacher_id": tid, "skill_id": entry.get("skill_id"),
                                                    "package": entry.get("package")}, message) or {}
            if state.get("status") == "loading":
                # installed, loading now: the first answer takes a while – say so
                self._wait_for(tid, data, message)
                return self._say(message, "catalog_loading", said, lang)
            if state.get("status") == "loaded":
                # it's here, but takes no requests (turned off)
                return self._say(message, "catalog_off", said, lang)
            local = self._ask("ovos.local_only.status", {}, message) or {}
            offline = bool(local.get("enabled"))
            self.offers[self._session(message)] = {"t": time.time(), "data": dict(data, local_only=offline)}
            self._say(message, "catalog_offer_offline" if offline else "catalog_offer", said, lang,
                      expect_response=True)
        finally:
            self._done(message)

    def handle_decline(self, message):
        try:
            self._say(message, "catalog_declined", {}, message.data.get("lang", ""))
        finally:
            self._done(message)

    def handle_fetch(self, message):
        """Yes to "shall I fetch it?": install it the OVOS way (ovos.pip.install);
        the question is asked again when the teacher has announced itself."""
        data = dict(message.data)
        lang = data.get("lang", "")
        tid, entry, said = self._entry(data)
        online_for_now = False
        try:
            if ((Configuration().get("skills") or {}).get("installer") or {}).get("ask"):
                state = self._ask("ovos.skills.ask", {"package": entry.get("package") or tid,
                                                      "name": said["subject"]}, message, timeout=10) or {}
                return self._say(message, "catalog_asked" if state.get("status") == "waiting" else "catalog_not_asked",
                                 said, lang)
            if data.get("local_only"):
                state = self._ask("ovos.local_only", {"enabled": False}, message)
                if not state or state.get("enabled"):
                    return self._say(message, "catalog_cant_go_online", said, lang)
                online_for_now = True
            self._say(message, "catalog_fetching", said, lang)
            self._wait_for(tid, data, message)
            ctx = dict(message.context or {}, skill_id=PIPELINE_ID)
            reply = self._wait_any(Message("ovos.pip.install", {"packages": [entry.get("package") or tid]}, ctx),
                                   ["ovos.pip.install.complete", "ovos.pip.install.failed"], INSTALL_TIME)
            if reply is None or reply.msg_type.endswith(".failed"):
                self.waiting.pop(tid, None)
                self._say(message, "catalog_fetch_failed", said, lang)
        finally:
            if online_for_now:
                self._ask("ovos.local_only", {"enabled": True}, message)
                self._say(message, "catalog_offline_again", said, lang)
            self._done(message)

    # ---- after another skill's answer: a teacher can go deeper ------------------
    #
    # A question common query answered (Wikipedia, Wikidata …) on a topic a
    # teacher has: when the answer is done, the pipeline offers the teacher –
    # "Would you like the teacher – astronomy – to explain it more deeply and
    # show it on the board?" – once per topic a day. Not after a teacher's own
    # answer, never a guarded teacher that isn't here and turned on.
    def handle_matched(self, message):
        """``ovos.intent.matched``: remember a common query answer by another skill."""
        if not self.suggest:
            return
        data = message.data or {}
        # "question:action.<skill>"; ovos-core with the spec's names says "action.<skill>"
        name = str(data.get("intent_name", ""))
        if not name.startswith(("question:action", "action.")):
            return
        if data.get("skill_id") in {t.get("skill_id") for t in self.registry.teachers.values()}:
            return            # a teacher answered itself, and offers practice itself
        self.answered[self._session(message)] = {"utterance": data.get("utterance") or "",
                                                 "lang": data.get("lang") or "", "t": time.time()}

    def handle_handled(self, message):
        """``ovos.utterance.handled``: the answer is done – offer a teacher if one fits."""
        sid = self._session(message)
        asked = self.answered.pop(sid, None)
        if not asked or time.time() - asked["t"] > 120 or sid in self.offers:
            return
        found = self.teacher_for(asked["utterance"], asked["lang"])
        if not found:
            return
        tid, topic, here = found
        key = (tid, normalize(topic))
        if time.time() - self.suggested.get(key, 0) < SUGGEST_AGAIN:
            return
        lang = asked["lang"]
        data = {"teacher_id": tid, "topic": topic, "utterance": asked["utterance"], "lang": lang,
                "explain": True}
        if here:
            status, line = "here", "catalog_suggest"
            said = {"subject": self.registry.subject_name(tid, lang)}
        else:
            _, entry, said = self._entry(data)
            state = self._ask("ovos.teacher.load", {"teacher_id": tid, "skill_id": entry.get("skill_id"),
                                                    "package": entry.get("package"), "check": True},
                              message) or {}
            if state.get("status") == "loaded":
                return        # here, but turned off
            if state.get("status") in ("installed", "loading"):
                status, line = "installed", "catalog_suggest"
            else:
                local = self._ask("ovos.local_only.status", {}, message) or {}
                data["local_only"] = bool(local.get("enabled"))
                status = "missing"
                line = "catalog_suggest_fetch_offline" if data["local_only"] else "catalog_suggest_fetch"
        self.suggested[key] = time.time()
        self.offers[sid] = {"t": time.time(), "data": data, "status": status}
        self._say(message, line, said, lang, expect_response=True)

    def teacher_for(self, utterance: str, lang: str) -> Optional[Tuple[str, str, bool]]:
        """The teacher whose topic is in ``utterance``: ``(teacher_id, topic
        phrase, is here)`` – a teacher that is here wins a tie; a guarded one
        that isn't here never comes up."""
        here_tables = {t: self.registry._lang(self.registry.teachers[t], lang)
                       for t in self.registry.in_lang(lang)}
        away = {t: e for t, e in (self.catalog(lang).items() if self.use_catalog else [])
                if t not in self.registry.teachers and not e.get("guarded")}
        here_ids, _, here_score = best_of(utterance, here_tables, self.registry.in_lang(lang))
        away_ids, _, away_score = best_of(utterance, away, sorted(away))
        if here_ids and here_score >= away_score:
            tid, table, here = here_ids[0], here_tables[here_ids[0]], True
        elif away_ids:
            tid, table, here = away_ids[0], away[away_ids[0]], False
        else:
            return None
        from .speech import found
        phrases = {"t": [p for ps in (table.get("topics") or {}).values() for p in ps] + (table.get("subject") or [])}
        hits = found(normalize(utterance), phrases)
        topic = max((h[2] for h in hits), key=len) if hits else ""
        if len(topic) < MIN_SUGGEST_TOPIC:
            return None       # "mad", "ai": too short to be sure the question is about it
        return tid, topic, here
