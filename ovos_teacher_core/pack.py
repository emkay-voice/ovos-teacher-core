"""Move a teacher's dialogs into one ``teacher.json`` per language.

    python -m ovos_teacher_core.pack <skill folder> [--keep key ...] [--dry-run]

Every ``.dialog`` file in ``<skill folder>/locale/<lang>/`` (also in a
``dialog/`` sub folder) goes into ``locale/<lang>/teacher.json`` as
``"<name>": [lines]`` and is removed. ``.voc``, ``.intent``, ``.value`` and
``.json`` files stay as normal OVOS files, and so do dialogs named with
``--keep`` (ones OVOS itself reads). teacher-core reads the JSON the same way
as the files – a key not in it is still looked for as a .dialog – so the
skill's code doesn't change. Run it again after adding new .dialog files.
"""
import argparse
import json
import os
from os.path import isdir, join
from typing import Dict, List, Tuple

from .speech import PACK, _read_lines


def pack_language(folder: str, keep=(), dry_run: bool = False) -> Tuple[int, int]:
    """Pack one language folder. Returns (dialogs packed, files before)."""
    found: Dict[str, str] = {}
    files = 0
    for root, _, names in os.walk(folder):
        for n in names:
            files += 1
            if n.endswith(".dialog") and n[:-7] not in keep:
                found[n[:-7]] = join(root, n)
    path = join(folder, PACK)
    table: Dict[str, List[str]] = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            table = json.load(f)
    for key, file in found.items():
        table[key] = _read_lines(file)
    if not dry_run and found:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(table.items())), f, ensure_ascii=False, indent=1)
            f.write("\n")
        for file in found.values():
            os.remove(file)
        for root, dirs, names in os.walk(folder, topdown=False):     # empty dialog/ folders
            if root != folder and not os.listdir(root):
                os.rmdir(root)
    return len(found), files


def pack_skill(skill: str, keep=(), dry_run: bool = False) -> Dict[str, Tuple[int, int]]:
    locale = join(skill, "locale")
    out = {}
    for lang in sorted(os.listdir(locale)):
        if isdir(join(locale, lang)):
            out[lang] = pack_language(join(locale, lang), keep, dry_run)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("skill", help="the skill's folder (with locale/)")
    ap.add_argument("--keep", nargs="*", default=[], help="dialogs to leave as .dialog files")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    for lang, (packed, before) in pack_skill(args.skill, args.keep, args.dry_run).items():
        after = sum(len(n) for _, _, n in os.walk(join(args.skill, "locale", lang)))
        print(f"{lang}: {packed} dialogs into {PACK} – {before} files before, {after} after"
              + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
