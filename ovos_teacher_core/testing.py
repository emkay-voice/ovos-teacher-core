"""Test helpers, so every teacher tests its engines the same way.

In a teacher's tests::

    from ovos_teacher_core.testing import check_engine, check_dialogs, check_curriculum

    @pytest.mark.parametrize("engine", ENGINES, ids=lambda e: e.id)
    def test_engine(engine):
        assert check_engine(engine) == []

    def test_dialogs():
        assert check_dialogs(ENGINES, LOCALE, ["en-US", "da-DK"]) == []

    def test_curriculum():
        assert check_curriculum(CURRICULUM, ENGINES) == []

Each helper returns readable lines describing what is wrong; an empty list
means all is well.
"""
import json
import string
from os import walk, listdir
from os.path import isdir, join
from typing import Iterable, List, Optional

from . import curriculum as _curriculum
from .engine import Engine, Problem, Verdict
from .speech import CORE_LOCALE, dialog_lines, find_file, has_dialog, lang_dir, pack, PACK


def check_engine(engine: Engine, seeds: int = 200, curriculum: Optional[str] = None) -> List[str]:
    """Generate every level over many seeds and check the contract holds:
    the same seed gives the same problem, the answer passes its own check,
    typical wrong answers really are wrong and come back as their mistake,
    "nearly" answers are nearly, and a problem survives a trip through JSON.

    When the levels live in the teacher's YAML (``levels = []`` in the
    engine), give the curriculum folder: the levels are loaded from
    ``<curriculum>/levels/<engine id>.yaml`` first, as the skill does."""
    if curriculum:
        _curriculum.load_levels(engine, curriculum)
    out = []
    if not engine.id:
        out.append(f"{type(engine).__name__}: no id")
    if not engine.levels:
        hint = "" if curriculum else " (levels in YAML? give check_engine the curriculum folder)"
        return out + [f"{engine.id}: no levels{hint}"]
    for lvl in engine.levels:
        for seed in range(seeds):
            where = f"{engine.id}/{lvl.id} seed {seed}"
            try:
                p = engine.generate(lvl.id, seed)
            except Exception as err:  # noqa: BLE001 – report, don't stop
                out.append(f"{where}: generate failed: {err!r}")
                break
            if p.to_dict() != engine.generate(lvl.id, seed).to_dict():
                out.append(f"{where}: the same seed gave another problem")
            if (p.engine, p.level, p.seed) != (engine.id, lvl.id, seed):
                out.append(f"{where}: engine/level/seed not filled in")
            if not engine.check(p, p.answer).right:
                out.append(f"{where}: the answer {p.answer!r} is not right by its own check")
            for a in p.accepted:
                if not engine.check(p, a).right:
                    out.append(f"{where}: the accepted answer {a!r} is not right")
            for wrong, mistake in p.mistakes.items():
                c = engine.check(p, wrong)
                if c.right:
                    out.append(f"{where}: the mistake {mistake} ({wrong!r}) is checked as right")
                elif c.mistake != mistake:
                    out.append(f"{where}: {wrong!r} should show {mistake}, shows {c.mistake}")
            for near in p.nearly:
                if engine.check(p, near).verdict != Verdict.NEARLY:
                    out.append(f"{where}: {near!r} should be nearly")
            for s in p.steps:
                if s.ask is not None and not s.ask_key:
                    out.append(f"{where}: step {s.key} asks without an ask_key")
            try:
                back = Problem.from_dict(json.loads(json.dumps(p.to_dict())))
                if not engine.check(back, p.answer).right:
                    out.append(f"{where}: lost its answer through JSON")
            except (TypeError, ValueError) as err:
                out.append(f"{where}: does not survive JSON: {err}")
            if len(out) > 20:
                return out + ["… stopping here"]
    return out


def _fields(text: str) -> set:
    return {name.lower() for _, name, _, _ in string.Formatter().parse(text) if name}


def _dialog_fields(path: str) -> set:
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    return _lines_fields(lines)


def _key_fields(lang_folder: str, key: str) -> set:
    """The fields dialog ``key`` asks for – from teacher.json or its .dialog."""
    return _lines_fields(dialog_lines(lang_folder, key))


def _lines_fields(lines) -> set:
    fields = set()
    for ln in lines:
        fields |= _fields(ln)
    return fields


def dialogs_used(engine: Engine, seeds: int = 30):
    """{dialog key: fields the data offers} for everything a lesson may say
    about this engine's problems."""
    used = {f"topic_{engine.id}": set()}

    def add(key, data):
        used.setdefault(key, set(data))
        used[key] &= set(data)  # the fields every use of it offers

    for lvl in engine.levels:
        for seed in range(seeds):
            p = engine.generate(lvl.id, seed)
            add("q_" + p.question, p.data)
            for s in p.steps:
                add("step_" + s.key, s.data)
                if s.ask_key:
                    add("ask_" + s.ask_key, s.data)
            for h in p.hints:
                add(h.key, h.data)
    return used


def check_dialogs(engines: Iterable[Engine], locale_root: str, langs: List[str], seeds: int = 30,
                  fields: Iterable[str] = ()) -> List[str]:
    """Every dialog the engines' problems need exists in every language, and
    asks only for fields the problems give – its written form
    (``write_<key>``) too. ``mistake_<m>`` dialogs are
    optional (the lesson gives a hint instead), but if one exists it is
    checked too. ``fields``: fields every text has besides the problem's own
    (a Talk's ``fill``, such as ``emergency``)."""
    always = {f.lower() for f in fields}
    out = []
    for e in engines:
        used = dialogs_used(e, seeds)
        mistakes = set()
        for lvl in e.levels:
            for seed in range(seeds):
                mistakes |= set(e.generate(lvl.id, seed).mistakes.values())
        for lang in langs:
            d = lang_dir(locale_root, lang)
            if not d:
                out.append(f"{lang}: no locale folder")
                continue
            if not find_file(d, f"topic_{e.id}.voc"):
                out.append(f"{lang}: topic_{e.id}.voc is missing")
            core = lang_dir(CORE_LOCALE, lang)
            for key, offered in sorted(used.items()):
                if key == "hint_not_it":
                    offered = {*offered, "not_it"}      # the lesson fills it in (Session.hint_for)
                # a dialog teacher-core ships (hint_not_it …) may come from there
                where = d if has_dialog(d, key) else core if core and has_dialog(core, key) else None
                if not where:
                    out.append(f"{lang}: {key}.dialog is missing ({e.id})")
                    continue
                for name in (key, "write_" + key):     # and its written form, if it has one
                    extra = (_key_fields(where, name) - {f.lower() for f in offered} - always) \
                        if has_dialog(where, name) else set()
                    if extra:
                        out.append(f"{lang}: {name}.dialog asks for {sorted(extra)} that {e.id} doesn't give")
            for m in sorted(mistakes):
                if has_dialog(d, f"mistake_{m}"):
                    extra = _key_fields(d, f"mistake_{m}") - {"given", "answer"} - set().union(
                        *(set(e.generate(lvl.id, 0).data) for lvl in e.levels))
                    if extra:
                        out.append(f"{lang}: mistake_{m}.dialog asks for {sorted(extra)}")
    return out


def check_choices(engines: Iterable[Engine], locale_root: str, langs: List[str], seeds: int = 30) -> List[str]:
    """Every named choice the engines' problems offer ("jumps_pepper") has its
    ``opt_<choice>.voc`` in every language, so the plain AnswerReader hears it.
    Numbers and yes/no are left out – they are heard without a voc."""
    names = set()
    for e in engines:
        for lvl in e.levels:
            for seed in range(seeds):
                for c in e.generate(lvl.id, seed).choices or []:
                    if isinstance(c, str) and c not in ("yes", "no") and not c.lstrip("-").isdigit():
                        names.add(c)
    out = []
    for lang in langs:
        d = lang_dir(locale_root, lang)
        for c in sorted(names):
            if not d or not find_file(d, f"opt_{c}.voc"):
                out.append(f"{lang}: opt_{c}.voc is missing")
    return out


def check_concepts(locale_root: str, langs: List[str]) -> List[str]:
    """Every concept a teacher explains has all three levels
    (``concept_<name>_simple/_normal/_technical``) in every language."""
    from .explain import LEVELS
    out = []
    for lang in langs:
        d = lang_dir(locale_root, lang)
        if not d:
            out.append(f"{lang}: no locale folder")
            continue
        keys = set(pack(d))
        for root, _, files in walk(d):
            keys |= {n[:-7] for n in files if n.endswith(".dialog")}
        names = {k[len("concept_"):].rsplit("_", 1)[0] for k in keys
                 if k.startswith("concept_") and k.rsplit("_", 1)[-1] in LEVELS}
        for name in sorted(names):
            for level in LEVELS:
                if f"concept_{name}_{level}" not in keys:
                    out.append(f"{lang}: concept_{name}_{level} is missing")
    return out


def _written(key: str) -> Optional[str]:
    """The spoken key a written form belongs to: write_x -> x, write_calm_x -> calm_x."""
    return key[len("write_"):] if key.startswith("write_") else None


def _written_fields_ok(folder: str, key: str, fields: set, base: set = frozenset()) -> bool:
    """A written form may leave out fields of its spoken line, never add one –
    unless the first language's written form has it too: the board may write
    what the problem's data has and the line doesn't say ({answer} as digits
    where the line says {item}). That the data has it is check_dialogs' job."""
    spoken = _written(key)
    if spoken is None:
        return False
    return fields <= (_key_fields(folder, spoken) | set(base))


def check_locale(locale_root: str, langs: List[str]) -> List[str]:
    """Every language has the same files as the first, with the same fields.

    A written form (``write_<key>``) may use fewer fields than its spoken
    line – the board doesn't need everything that is said – but never a field
    the spoken line doesn't have."""
    out = []
    base = lang_dir(locale_root, langs[0])
    if not base:
        return [f"{langs[0]}: no locale folder"]
    names = sorted(n for n in listdir(base) if not isdir(join(base, n)) and n != PACK)
    keys = sorted(pack(base))
    # the first language's written forms are the measure for the others (what
    # they use beyond their spoken line, the data has: check_dialogs)
    base_written = {k: _key_fields(base, k) for k in keys if _written(k)}
    for lang in langs[1:]:
        d = lang_dir(locale_root, lang)
        if not d:
            out.append(f"{lang}: no locale folder")
            continue
        theirs = pack(d)
        for k in keys:                           # the dialogs in teacher.json, key by key
            if k not in theirs:
                out.append(f"{lang}: {k} is missing in {PACK}")
            elif _written(k):
                if not _written_fields_ok(d, k, _key_fields(d, k), base_written.get(k, set())):
                    out.append(f"{lang}: {k} uses a field {_written(k)} doesn't have")
            elif _key_fields(base, k) != _key_fields(d, k):
                out.append(f"{lang}: {k} has other fields than {langs[0]}")
        for n in names:
            other = join(d, n)
            try:
                if n.endswith(".dialog") and _written(n[:-7]):
                    if not _dialog_fields(other) <= (_key_fields(d, _written(n[:-7])) | _dialog_fields(join(base, n))):
                        out.append(f"{lang}: {n} uses a field {_written(n[:-7])} doesn't have")
                elif n.endswith((".dialog", ".intent")) and _dialog_fields(join(base, n)) != _dialog_fields(other):
                    out.append(f"{lang}: {n} has other fields than {langs[0]}")
            except FileNotFoundError:
                out.append(f"{lang}: {n} is missing")
    return out


def check_curriculum(folder: str, engines: List[Engine]) -> List[str]:
    """The levels and map in a teacher's curriculum folder fit its engines."""
    cur = _curriculum.load(folder, engines)
    return _curriculum.problems(cur, engines)
