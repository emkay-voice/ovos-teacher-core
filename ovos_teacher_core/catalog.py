"""The catalogue: every released teacher, whether it is on this device or not.

The pipeline only hears about the teachers that are loaded – they announce
themselves (pipeline.py). A device that doesn't load every teacher at start,
or doesn't have them all, still wants "teach me about the planets" to find the
teacher that knows it. So teacher-core carries a catalogue, one file per
language, with what every released teacher would announce::

    ovos_teacher_core/catalog/da-DK.json
    {"teachers": {"math": {"skill_id": "ovos-skill-math-teacher.emkay-voice",
                           "package": "ovos-skill-math-teacher",
                           "guarded": false,
                           "subject": ["matematik", "matte", …],
                           "topics": {"fractions": ["brøker", …], …}}, …}}

It is written from the teachers' own locale – ``subject.voc``,
``topic_<engine>.voc`` and ``group_<name>.voc`` – so there is nothing new to
write for a teacher::

    python -m ovos_teacher_core.catalog ../ovos-skill-*-teacher
    python -m ovos_teacher_core.catalog ../ovos-skill-*-teacher --dry-run

``guarded``: a teacher a grown-up sets up and turns on (it has its own
``pipeline_open``), or one that talks about sensitive things (``GUARDED``).
The pipeline never offers to fetch a guarded teacher by voice; it says where
it is turned on instead (see docs/catalog.md).
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from os.path import basename, dirname, isdir, isfile, join
from typing import Dict, List, Optional

CATALOG_DIR = join(dirname(__file__), "catalog")

#: teachers that talk about the body, the brain and children's rights: fetched
#: only on purpose, from the store or the control panel – never by voice
GUARDED = ("body", "brain", "rights")


# ---- reading a teacher -------------------------------------------------------
def _voc(folder: str, name: str) -> List[str]:
    """Every phrase in a .voc file (its templates expanded), in its order."""
    from .pipeline import expand
    from .speech import _read_lines, find_file
    path = find_file(folder, f"{name}.voc")
    if not path:
        return []
    out = []
    for line in _read_lines(path):
        out += [s for s in expand(line) if s not in out]
    return out


def _source(skill_dir: str) -> str:
    path = join(skill_dir, "__init__.py")
    if not isfile(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def _all_source(skill_dir: str) -> str:
    """Every .py file of the skill package (not its tests), for a constant set elsewhere."""
    out = []
    for root, dirs, files in os.walk(skill_dir):
        dirs[:] = [d for d in dirs if d not in ("test", "tests", "build", "tools", "docs", "__pycache__")
                   and not d.startswith(".") and not d.endswith(".egg-info")]
        for n in files:
            if n.endswith(".py"):
                with open(join(root, n), encoding="utf-8") as f:
                    out.append(f.read())
    return "\n".join(out)


def teacher_id_of(skill_dir: str, src: Optional[str] = None) -> Optional[str]:
    """The skill's ``teacher_id``: written out (``teacher_id = "dance"``) or
    through a constant (``teacher_id = learning.TEACHER_ID`` with
    ``TEACHER_ID = "dance"`` in any of its modules)."""
    src = _source(skill_dir) if src is None else src
    m = re.search(r'^\s+teacher_id\s*=\s*["\']([\w-]+)["\']', src, re.M)
    if m:
        return m.group(1)
    m = re.search(r'^\s+teacher_id\s*=\s*(?:[\w.]+\.)?([A-Z_][A-Z0-9_]*)\s*$', src, re.M)
    if not m:
        return None
    c = re.search(rf'^{m.group(1)}\s*(?::\s*str\s*)?=\s*["\']([\w-]+)["\']', _all_source(skill_dir), re.M)
    return c.group(1) if c else None


def _looks_like_teacher(skill_dir: str) -> bool:
    root = join(skill_dir, "locale")
    return isdir(root) and any(isfile(join(root, lang, "subject.voc")) for lang in os.listdir(root))


def _package(skill_dir: str) -> str:
    path = join(skill_dir, "pyproject.toml")
    if isfile(path):
        with open(path, encoding="utf-8") as f:
            m = re.search(r'^name\s*=\s*"([^"]+)"', f.read(), re.M)
        if m:
            return m.group(1)
    return basename(os.path.abspath(skill_dir))


def read_teacher(skill_dir: str) -> Optional[dict]:
    """What a teacher in ``skill_dir`` would announce, in every language, or
    None when the folder isn't a teacher (no ``teacher_id``)."""
    src = _source(skill_dir)
    tid = teacher_id_of(skill_dir, src)
    if not tid:
        if _looks_like_teacher(skill_dir):
            import warnings
            warnings.warn(f"{skill_dir}: it has a subject.voc but no teacher_id was found – "
                          f"write teacher_id = \"…\" (or a constant set to a string) in the skill class")
        return None
    package = _package(skill_dir)
    root = join(skill_dir, "locale")
    langs, skill_id = {}, ""
    for lang in sorted(os.listdir(root)) if isdir(root) else []:
        folder = join(root, lang)
        if not isdir(folder):
            continue
        topics = {}
        for name in sorted(os.listdir(folder)) + sorted(os.listdir(join(folder, "vocab")) if isdir(join(folder, "vocab")) else []):
            if name.endswith(".voc") and name.startswith(("topic_", "group_")):
                key = name[:-4]
                key = key[len("topic_"):] if key.startswith("topic_") else key
                phrases = _voc(folder, name[:-4])
                if phrases:
                    topics[key] = phrases
        subject = _voc(folder, "subject")
        if topics or subject:
            langs[lang] = {"subject": subject, "topics": topics}
        if not skill_id and isfile(join(folder, "skill.json")):
            with open(join(folder, "skill.json"), encoding="utf-8") as f:
                skill_id = json.load(f).get("skill_id", "")
    guarded = tid in GUARDED or bool(re.search(r"def pipeline_open\s*\(", src))
    return {"teacher_id": tid, "skill_id": skill_id or f"{package}.emkay-voice",
            "package": package, "guarded": guarded, "langs": langs}


def released(package: str) -> bool:
    """Whether a package has a release on PyPI – only those go in the catalogue."""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/json", timeout=15) as r:
            return bool(json.load(r).get("releases"))
    except Exception:
        return False


def build(skill_dirs: List[str], check_pypi: bool = True) -> Dict[str, dict]:
    """``{lang: {"teachers": {tid: entry}}}`` for the teachers in ``skill_dirs``."""
    out: Dict[str, dict] = {}
    for d in sorted(skill_dirs):
        t = read_teacher(d)
        if not t:
            continue
        if check_pypi and not released(t["package"]):
            print(f"  {t['teacher_id']}: {t['package']} has no release on PyPI – left out")
            continue
        for lang, table in t["langs"].items():
            out.setdefault(lang, {"teachers": {}})["teachers"][t["teacher_id"]] = {
                "skill_id": t["skill_id"], "package": t["package"], "guarded": t["guarded"],
                "subject": table["subject"], "topics": table["topics"]}
    return out


def write(catalog: Dict[str, dict], folder: str = CATALOG_DIR):
    """One file per language; a language no teacher speaks any more is removed."""
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        if name.endswith(".json") and name[:-5] not in catalog:
            os.remove(join(folder, name))
    for lang, table in catalog.items():
        with open(join(folder, f"{lang}.json"), "w", encoding="utf-8") as f:
            json.dump(table, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")


# ---- reading the catalogue ---------------------------------------------------
def load(lang: str, folder: str = CATALOG_DIR) -> Dict[str, dict]:
    """The catalogue's teachers in a language (the same language in another
    country if need be): ``{tid: entry}``; empty when there is none."""
    from .speech import lang_dir
    if not isdir(folder):
        return {}
    lang = (lang or "").lower()
    names = sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json"))
    pick = next((n for n in names if n.lower() == lang), None) or \
        next((n for n in names if n.lower().split("-")[0] == lang.split("-")[0]), None)
    if not pick:
        return {}
    with open(join(folder, f"{pick}.json"), encoding="utf-8") as f:
        return (json.load(f) or {}).get("teachers", {})


def main(argv=None):
    p = argparse.ArgumentParser(description="Write teacher-core's catalogue of teachers from their locale.")
    p.add_argument("skills", nargs="+", help="the teachers' folders, e.g. ../ovos-skill-*-teacher")
    p.add_argument("--dry-run", action="store_true", help="say what would be written, write nothing")
    p.add_argument("--no-pypi", action="store_true", help="don't check that each teacher is released")
    a = p.parse_args(argv)
    catalog = build([d for d in a.skills if isdir(d)], check_pypi=not a.no_pypi)
    for lang in sorted(catalog):
        tids = sorted(catalog[lang]["teachers"])
        print(f"{lang}: {len(tids)} teachers – {', '.join(tids)}")
    if not a.dry_run:
        write(catalog)
        print(f"written to {CATALOG_DIR}")


if __name__ == "__main__":
    sys.exit(main())
