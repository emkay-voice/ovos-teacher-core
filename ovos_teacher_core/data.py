"""Data with its own licence, kept out of the Apache-2.0 code.

Sentences from Tatoeba, Universal Dependencies treebanks, Open Trivia DB
questions and the like are licensed CC BY or CC BY-SA. They never go into a
teacher's or teacher-core's code. They live in a separate data package (or
data files beside it) with their own LICENSE and credits, which tells
teacher-core where its files are through an entry point::

    # the data package's pyproject.toml
    [project.entry-points."ovos.teacher.data"]
    tatoeba-da = "ovos_teacher_data_tatoeba:DATA"

    # ovos_teacher_data_tatoeba/__init__.py
    DATA = {"path": dirname(__file__) + "/data", "license": "CC BY 2.0 FR",
            "credit": "Sentences from Tatoeba (tatoeba.org)"}

A teacher asks for it by name and works without it (says so) when it is
not installed. docs/DATA.md has the whole rule.
"""
from importlib.metadata import entry_points
from typing import Dict, Optional

GROUP = "ovos.teacher.data"


def available() -> Dict[str, dict]:
    """Every installed data package: {name: {"path", "license", "credit"}}."""
    found = {}
    for ep in entry_points(group=GROUP):
        try:
            found[ep.name] = ep.load()
        except Exception:  # noqa: BLE001 – a broken data package is just not there
            continue
    return found


def get(name: str) -> Optional[dict]:
    return available().get(name)
