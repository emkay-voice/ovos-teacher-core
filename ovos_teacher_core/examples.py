"""Write the examples in a teacher's ``skill.json`` from what actually works.

    python -m ovos_teacher_core.examples <skill folder> [--topics a,b,c] [--dry-run] [--count 7]

With the teacher pipeline (pipeline.py) the ways of asking are teacher-core's
own, in every language, so the examples a store shows are made from those and
the teacher's subject and topics: "Teach me maths.", "Shall we do some
fractions exercises?", "School time!". For every ``locale/<lang>/skill.json``:

- the subject (first line of ``subject.voc``) and topics (first line of each
  ``topic_<engine>.voc``) go into the shared ``examples`` of
  ``locale/<lang>/pipeline.json``;
- the skill's own examples that are not a learning request ("It's Sofie's
  turn", "How am I doing in maths?") are kept after them.
"""
import argparse
import json
import os
from os.path import isdir, isfile, join
from typing import List, Optional

from .pipeline import Phrases, expand
from .speech import CORE_LOCALE, _read_lines, find_file, lang_dir


def _first(folder: str, name: str) -> Optional[str]:
    path = find_file(folder, f"{name}.voc")
    if not path:
        return None
    for line in _read_lines(path):
        options = expand(line)
        if options:
            return options[0]
    return None


def topics_of(folder: str, engines: List[str] = ()) -> List[str]:
    """The first phrase of each ``topic_<engine>.voc``: of ``engines`` in that
    order, or of all of them alphabetically."""
    names = list(engines) or sorted(n[6:-4] for n in os.listdir(folder)
                                    if n.startswith("topic_") and n.endswith(".voc"))
    return [t for t in (_first(folder, f"topic_{n}") for n in names) if t]


def examples_for(folder: str, lang: str, count: int = 7, keep: List[str] = (),
                 engines: List[str] = ()) -> List[str]:
    """The examples for one language folder of a teacher."""
    d = lang_dir(CORE_LOCALE, lang)
    path = join(d, "pipeline.json") if d else None
    if not path or not isfile(path):
        return list(keep)
    with open(path, encoding="utf-8") as f:
        table = json.load(f)
    phrases = Phrases(table)
    subject = _first(folder, "subject")
    topics = topics_of(folder, engines)
    out, k = [], 0
    for template in table.get("examples", []):
        if "{topic}" in template:
            # the subject in the first one, then a different topic in each
            if subject and not any(subject in e for e in out):
                topic = subject
            elif topics:
                topic, k = topics[k % len(topics)], k + 1
            elif subject:
                topic = subject
            else:
                continue
            out.append(template.replace("{topic}", topic))
        else:
            out.append(template)
        if len(out) >= count:
            break
    for e in keep:                  # the skill's own, if the pipeline doesn't do them
        if e not in out and not phrases.sentence(e):
            out.append(e)
    return out


def write(skill: str, count: int = 7, dry_run: bool = False, engines: List[str] = ()) -> dict:
    root = join(skill, "locale")
    done = {}
    for lang in sorted(os.listdir(root)):
        folder = join(root, lang)
        path = join(folder, "skill.json")
        if not isdir(folder) or not isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        meta["examples"] = examples_for(folder, lang, count, meta.get("examples") or [], engines)
        done[lang] = meta["examples"]
        if not dry_run:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
                f.write("\n")
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("skill", help="the teacher skill's folder")
    ap.add_argument("--count", type=int, default=7, help="examples made from the shared phrases (default 7)")
    ap.add_argument("--topics", default="", help="engines to show, in order: fractions,times_tables")
    ap.add_argument("--dry-run", action="store_true", help="show them, write nothing")
    args = ap.parse_args(argv)
    engines = [e.strip() for e in args.topics.split(",") if e.strip()]
    for lang, examples in write(args.skill, args.count, args.dry_run, engines).items():
        print(f"{lang}:")
        for e in examples:
            print(f"  {e}")


if __name__ == "__main__":
    main()
