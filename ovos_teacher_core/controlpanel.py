"""The shared control-panel page, put together with a teacher's own.

A teacher writes ``controlpanel.teacher.json`` – the page as usual, with one
block ``{"type": "teacher-core"}`` where the shared blocks (learners, stop,
the shared settings) go – and its own texts in
``locale/<lang>/controlpanel.json``. Then::

    python -m ovos_teacher_core.controlpanel path/to/the-teacher

writes the teacher's ``controlpanel.json`` and adds teacher-core's texts to
each language's ``controlpanel.json`` (the teacher's own texts win). Run it
again after updating teacher-core; the tests can check it is up to date.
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


def build(teacher_dir: str):
    """(page, {lang: texts}) for a teacher, without writing anything."""
    page = _load(join(teacher_dir, "controlpanel.teacher.json"))
    if page is None:
        raise FileNotFoundError(f"{teacher_dir}: no controlpanel.teacher.json")
    shared = _fill_bus(_load(join(CORE, SHARED))["blocks"], page["bus"])
    blocks = []
    for b in page["blocks"]:
        blocks += shared if b.get("type") == "teacher-core" else [b]
    page = {**page, "blocks": blocks}
    texts = {}
    locale = join(teacher_dir, "locale")
    for lang in sorted(listdir(locale)) if isdir(locale) else []:
        core = _load(join(CORE, "locale", lang, "controlpanel.json"), None) \
            or _load(join(CORE, "locale", "en-US", "controlpanel.json"), {})
        own = _load(join(locale, lang, "controlpanel.json"), {})
        texts[lang] = {**core, **own}
    return page, texts


def write(teacher_dir: str):
    page, texts = build(teacher_dir)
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
