"""The shared control-panel page, put together with a teacher's own.

A teacher writes ``controlpanel.teacher.json`` – the page as usual, with one
block ``{"type": "teacher-core"}`` where the shared blocks (learners, stop,
the shared settings) go – and its own texts in
``locale/<lang>/controlpanel.json``. Then::

    python -m ovos_teacher_core.controlpanel path/to/the-teacher

writes the teacher's ``controlpanel.json`` and adds teacher-core's texts to
each language's ``controlpanel.json`` (the teacher's own texts win). Run it
again after updating teacher-core; the tests can check it is up to date.

A teacher takes only some of the shared blocks, actions and fields by name::

    {"type": "teacher-core", "only": ["learners", "staffroom_all", "answer_questions"],
     "hints": {"answer_questions": "dance.answer_questions.hint"}}
    {"type": "teacher-core", "leave_out": ["demo", "demo_pause", "practice_count", "explain"]}

Blocks: ``learners``, ``actions``, ``settings``. Actions: ``report``,
``staffroom``, ``calm``, ``faces``, ``report_all``, ``staffroom_all``, ``demo``,
``stop``. Fields: ``practice_count``, ``explain``, ``answer_seconds``,
``answer_questions``, ``show_board``, ``demo_pause``.
"""
import json
import sys
from os import listdir
from os.path import dirname, isdir, isfile, join

CORE = dirname(__file__)
#: the shared blocks every teacher's page gets ({"type": "teacher-core"}); teacher-core's
#: own controlpanel.json is its own page, for the teacher pipeline
SHARED = "controlpanel.shared.json"


def _load(path, default=None):
    if not isfile(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _fill_bus(node, bus):
    if isinstance(node, dict):
        return {k: _fill_bus(v, bus) for k, v in node.items()}
    if isinstance(node, list):
        return [_fill_bus(v, bus) for v in node]
    if isinstance(node, str):
        return node.replace("{bus}", bus)
    return node


#: the shared blocks' names, in order – for "only" / "leave_out"
BLOCK_NAMES = {"list": "learners", "actions": "actions", "form": "settings"}


def _item_name(item: dict) -> str:
    """A field's name, or an action's: its label without the prefix ("teacher.report_all" -> "report_all")."""
    if item.get("name"):
        return item["name"]
    return str(item.get("label", "")).split(".", 1)[-1]


def _pick(blocks: list, spec: dict) -> list:
    """The shared blocks a teacher takes: ``only`` (names of blocks, actions
    or fields to keep – a block is kept with just those of its own) or
    ``leave_out`` (names to drop); ``hints`` ({field: text key}) gives a
    shared field the teacher's own hint."""
    only, leave_out = spec.get("only"), set(spec.get("leave_out") or [])
    hints = spec.get("hints") or {}
    out = []
    for b in blocks:
        name = BLOCK_NAMES.get(b.get("type"), b.get("type"))
        if name in leave_out:
            continue
        b = dict(b)
        for key in ("fields", "actions"):
            if key not in b:
                continue
            items = [dict(i) for i in b[key] if _item_name(i) not in leave_out]
            if only is not None and name not in only:
                items = [i for i in items if _item_name(i) in only]
            for i in items:
                if _item_name(i) in hints:
                    i["hint"] = hints[_item_name(i)]
            b[key] = items
        if only is not None and name not in only and not any(b.get(k) for k in ("fields", "actions")):
            continue
        if any(k in b for k in ("fields", "actions")) and not any(b.get(k) for k in ("fields", "actions")):
            continue                     # nothing left in it
        out.append(b)
    return out


def build(teacher_dir: str):
    """(page, {lang: texts}) for a teacher, without writing anything."""
    page = _load(join(teacher_dir, "controlpanel.teacher.json"))
    if page is None:
        raise FileNotFoundError(f"{teacher_dir}: no controlpanel.teacher.json")
    shared = _fill_bus(_load(join(CORE, SHARED))["blocks"], page["bus"])
    blocks = []
    for b in page["blocks"]:
        blocks += _pick(shared, b) if b.get("type") == "teacher-core" else [b]
    page = {**page, "blocks": blocks}
    texts = {}
    locale = join(teacher_dir, "locale")
    for lang in sorted(listdir(locale)) if isdir(locale) else []:
        core = _load(join(CORE, "locale", lang, "controlpanel.json"), None) \
            or _load(join(CORE, "locale", "en-US", "controlpanel.json"), {})
        own = _load(join(locale, lang, "controlpanel.json"), {})
        texts[lang] = {**core, **own}
    return page, texts


#: the keys a page's blocks name their messages with
MESSAGE_KEYS = ("send", "query", "download")


def foreign_messages(page: dict) -> list:
    """The messages on a page that don't start with its "bus" – the control
    panel refuses such a page as a whole (#72)."""
    bus = page.get("bus") or ""
    out = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in MESSAGE_KEYS and isinstance(v, str) and not v.startswith(bus):
                    out.append(v)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(page.get("blocks") or [])
    return out


def write(teacher_dir: str):
    page, texts = build(teacher_dir)
    foreign = foreign_messages(page)
    if foreign:
        raise ValueError(f"{teacher_dir}: not the page's messages (they must start with "
                         f"{page.get('bus')}): {', '.join(sorted(set(foreign)))}")
    with open(join(teacher_dir, "controlpanel.json"), "w", encoding="utf-8") as f:
        json.dump(page, f, ensure_ascii=False, indent=1)
        f.write("\n")
    for lang, t in texts.items():
        with open(join(teacher_dir, "locale", lang, "controlpanel.json"), "w", encoding="utf-8") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)
            f.write("\n")


if __name__ == "__main__":
    for folder in sys.argv[1:] or ["."]:
        write(folder)
        print(f"{folder}: controlpanel.json written")
