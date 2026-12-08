"""Write the examples in a teacher's ``skill.json`` from what actually works.

    python -m ovos_teacher_core.examples <skill folder> [--topics a,b,c] [--kinds lesson,explain,school] [--dry-run] [--count 7]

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
from .speech import CORE_LOCALE, _read_lines, dialog_lines, find_file, lang_dir

NOUNS_CAPITALISED = ("de",)        # languages that write nouns with a capital: "Bring mir Mathe bei"
# a preposition meeting the topic's article: "exercices de les tables" -> "des tables"
CONTRACTIONS = {
    "fr": [(" de les ", " des "), (" de le ", " du "), (" à les ", " aux "), (" à le ", " au ")],
    "it": [(" di il ", " del "), (" di lo ", " dello "), (" di la ", " della "), (" di i ", " dei "),
           (" di gli ", " degli "), (" di le ", " delle ")],
    "es": [(" de el ", " del "), (" a el ", " al ")],
    "ca": [(" de el ", " del "), (" de els ", " dels "), (" a el ", " al ")],
    "gl": [(" de o ", " do "), (" de a ", " da "), (" de os ", " dos "), (" de as ", " das ")],
    "pt": [(" de o ", " do "), (" de a ", " da "), (" de os ", " dos "), (" de as ", " das ")],
}


def _contract(sentence: str, lang: str) -> str:
    for a, b in CONTRACTIONS.get(lang.split("-")[0], []):
        sentence = sentence.replace(a, b)
    return sentence


def _first(folder: str, name: str) -> Optional[str]:
    path = find_file(folder, f"{name}.voc")
    if not path:
        return None
    for line in _read_lines(path):
        options = expand(line)
        if options:
            return options[0]
    return None


def _named(folder: str, key: str) -> Optional[str]:
    """How the teacher says a topic (``topic_<engine>`` dialog, as written –
    "das Einmaleins"), else the first phrase of its voc."""
    lines = dialog_lines(folder, key)
    if lines and "{" not in lines[0]:
        return lines[0]
    return _first(folder, key)


def topics_of(folder: str, engines: List[str] = ()) -> List[str]:
    """The name of each topic: of ``engines`` in that order, or of all of
    them alphabetically."""
    names = list(engines) or sorted(n[6:-4] for n in os.listdir(folder)
                                    if n.startswith("topic_") and n.endswith(".voc"))
    return [t for t in (_named(folder, f"topic_{n}") for n in names) if t]


def subject_of(folder: str, lang: str) -> Optional[str]:
    """The subject's first name in ``subject.voc``, with a capital where the
    language writes nouns so (the ``subject`` dialog says how)."""
    subject = _first(folder, "subject")
    said = dialog_lines(folder, "subject")
    if subject and said and lang.split("-")[0] in NOUNS_CAPITALISED:
        at = said[0].lower().find(subject.lower())
        if at >= 0:                  # "Urheberrecht und Lizenzen" -> "Urheberrecht"
            return said[0][at:at + len(subject)]
        words = subject.split()      # "den körper" -> "den Körper": the noun is last
        return " ".join(words[:-1] + [words[-1][:1].upper() + words[-1][1:]])
    return subject


def _mid_sentence(name: str, lang: str) -> str:
    """A topic's title inside a sentence: "Grænser og samtykke" -> "grænser og
    samtykke"; "ADHD", "Creative Commons" and German nouns stay."""
    if (len(name) > 1 and name[0].isupper() and name[1].islower()
            and lang.split("-")[0] not in NOUNS_CAPITALISED and " " in name
            and not name.split()[1][:1].isupper()):
        return name[0].lower() + name[1:]
    return name


def _capital(sentence: str) -> str:
    for i, c in enumerate(sentence):
        if c.isalpha():
            return sentence[:i] + c.upper() + sentence[i + 1:]
    return sentence


def examples_for(folder: str, lang: str, count: int = 7, keep: List[str] = (),
                 engines: List[str] = (), kinds: List[str] = ()) -> List[str]:
    """The examples for one language folder of a teacher."""
    d = lang_dir(CORE_LOCALE, lang)
    path = join(d, "pipeline.json") if d else None
    if not path or not isfile(path):
        return list(keep)
    with open(path, encoding="utf-8") as f:
        table = json.load(f)
    phrases = Phrases(table)
    subject = subject_of(folder, lang)
    topics = [_mid_sentence(t, lang) for t in topics_of(folder, engines)]
    out, k = [], 0
    for template in table.get("examples", []):
        said = phrases.sentence(template.replace("{topic}", "zzz"))
        if kinds and said and said[0] not in kinds:
            continue                # a teacher that talks has no "exercises"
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
            out.append(_capital(_contract(template.replace("{topic}", topic), lang)))
        else:
            out.append(template)
        if len(out) >= count:
            break
    for e in keep:                  # the skill's own, if the pipeline doesn't do them
        if e not in out and not phrases.sentence(e):
            out.append(e)
    return out


def write(skill: str, count: int = 7, dry_run: bool = False, engines: List[str] = (),
          kinds: List[str] = ()) -> dict:
    root = join(skill, "locale")
    done = {}
    for lang in sorted(os.listdir(root)):
        folder = join(root, lang)
        path = join(folder, "skill.json")
        if not isdir(folder) or not isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        meta["examples"] = examples_for(folder, lang, count, meta.get("examples") or [], engines, kinds)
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
    ap.add_argument("--kinds", default="", help="only these ways of asking: lesson,explain,school "
                                                "(a teacher that talks has no exercises)")
    ap.add_argument("--dry-run", action="store_true", help="show them, write nothing")
    args = ap.parse_args(argv)
    engines = [e.strip() for e in args.topics.split(",") if e.strip()]
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for lang, examples in write(args.skill, args.count, args.dry_run, engines, kinds).items():
        print(f"{lang}:")
        for e in examples:
            print(f"  {e}")


if __name__ == "__main__":
    main()
