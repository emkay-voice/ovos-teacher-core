"""Learners and their progress, kept on the device as JSON.

One file holds the learners of every teacher on the device, so a child is
the same child in maths and in spelling:

    {"current": "sofie",
     "learners": {"sofie": {"name": "Sofie", "grade": "g3",
       "teachers": {"math": {"times_tables": {
           "level": "tables_3_4",
           "levels": {"tables_2_5_10": {"tried": 12, "right": 11,
                                        "mastered_at": 1765000000, "reviews": 1}},
           "mistakes": {"neighbour_fact": 3}, "mistakes_talked": {},
           "last_seen": 1765090000}}}}}}

Each teacher also leaves a ``sections`` entry per learner – what it has to
say about the learner, already in words – for the shared overview, the staff
room (``report.staffroom_pdf``; the format is in docs/staffroom.md):

    "sofie": {..., "sections": {"math": {"title": "Maths", "topics": [...]}}}

Several teachers share the file. A teacher's Progress has an ``owner`` (its
id); saving keeps what the other teachers wrote since, and writes only the
owner's part (and sections it was handed), so no teacher undoes another's.

In a house with several devices each has its own learner now, by the device's
name: ``"current_by_site": {"kitchen": "emma", "living room": "emil"}``
(places.py). ``current`` is who it is on a device with its own brain. Where nobody
has said who they are, the only learner there is – and with several, it asks.

Nothing leaves the device. The format is plain so My Emkay can sync it later.
"""
import json
import os
import threading
import time
from typing import List, Optional, Tuple

from . import adaptive
from .aside import Asides

#: per-learner settings every teacher shares, set in any teacher's control panel
SHARED_FLAGS = ("calm", "no_faces")

#: the teachers run in one process, and two lessons can end at the same time
_SAVING = threading.RLock()
#: who is learning at a device without a name, while its session lasts: {(file, place): learner key}
_VISITING = {}
#: the learners taken away while the teachers run: {file: [key, …]}. Each teacher has the file in its memory and
#: would write them back, so each lets go of those it hasn't seen yet before it reads or writes
_FORGOTTEN = {}


def _key(name: str) -> str:
    return " ".join(name.strip().lower().split())


def default_path() -> str:
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "ovos-teacher-core", "learners.json")


class Progress(Asides):
    def __init__(self, path: Optional[str] = None, owner: Optional[str] = None):
        self.path = path or default_path()
        self.owner = owner                # this teacher's id: only its part is written
        self._handed = set()              # (learner key, teacher) sections handed over (put_section)
        self._flags_set = set()            # (learner, flag) changed here, not yet saved: calm, no_faces
        self._asides_init()
        self._now_set = set()              # places whose learner was changed here, not yet saved
        self.here = lambda: None           # the place being talked to (TeacherSkill sets it), None: this device
        with _SAVING:
            self.data = self._read() or {"current": None, "learners": {}}
            self._forgot = len(_FORGOTTEN.get(self.path, ()))     # of those, how many are gone from here

    def _read(self) -> Optional[dict]:
        if not os.path.isfile(self.path):
            return None
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) and "learners" in data else None
        except (OSError, ValueError):
            return None

    def reload(self):
        """Take in what the other teachers wrote – the learner dicts in use stay the same."""
        self._let_go()
        disk = self._read()
        if not disk:
            return
        self._reload_now(disk)
        self._reload_asides(disk)
        mine = self.data["learners"]
        for key, theirs in disk.get("learners", {}).items():
            ln = mine.get(key)
            if ln is None:
                mine[key] = theirs
                continue
            for flag in SHARED_FLAGS:
                if self.owner is not None and (key, flag) not in self._flags_set:
                    if theirs.get(flag):              # set in another teacher's control panel
                        ln[flag] = True
                    else:
                        ln.pop(flag, None)
            for part in ("teachers", "sections", "undo"):
                for teacher, value in (theirs.get(part) or {}).items():
                    if self._mine(key, teacher, part):
                        continue
                    ln.setdefault(part, {})[teacher] = value

    def _reload_now(self, disk: dict):
        """Who is learning where: "it's Emma now" said to another teacher counts here too."""
        if self.owner is None:
            return
        if None not in self._now_set and disk.get("current"):
            self.data["current"] = disk["current"]
        sites = {**(disk.get("current_by_site") or {})}
        for place in self._now_set - {None}:
            sites[place] = (self.data.get("current_by_site") or {}).get(place)
        if sites:
            self.data["current_by_site"] = sites

    def _mine(self, key: str, teacher: str, part: str) -> bool:
        if self.owner is None:
            return True                     # no owner: everything in memory is the truth (old way)
        return teacher == self.owner or (part == "sections" and (key, teacher) in self._handed)

    def save(self):
        with _SAVING:
            self._let_go()
            if self.owner is not None:
                self.reload()
            self._write(self._dumps())
            self._flags_set.clear()
            self._now_set.clear()
            self._asides_saved()

    def _write(self, text: str):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, self.path)

    def _dumps(self) -> str:
        for _ in range(20):
            try:
                return json.dumps(self.data, ensure_ascii=False, indent=1)
            except RuntimeError:            # a lesson in another room wrote in it meanwhile
                time.sleep(0.01)
        return json.dumps(self.data, ensure_ascii=False, indent=1)

    # ---- learners ------------------------------------------------------
    def key_of(self, learner: Optional[dict]) -> Optional[str]:
        entry = self._copies.get(id(learner))
        if entry:
            return entry["learner"]
        return next((k for k, ln in self.data["learners"].items() if ln is learner), None)

    def where(self) -> str:
        """The Emkay's name, for a person to read ("" when it has none)."""
        place = self.here() or ""
        return "" if place.startswith("session:") else place

    def current(self) -> Optional[str]:
        """The key of whoever is learning here – at this place in the house, else on the device."""
        place = self.here()
        if place:
            key = _VISITING.get((self.path, place)) or (self.data.get("current_by_site") or {}).get(place)
            if key in self.data["learners"]:
                return key
            if len(self.data["learners"]) > 1:
                return None                  # one of several, and nobody has said who: ask
        return self.data.get("current")

    def _set_current(self, key: str):
        place = self.here()
        if not place:
            self.data["current"] = key
        elif place.startswith("session:"):       # a device without a name: not worth remembering
            _VISITING[(self.path, place)] = key
            while len(_VISITING) > 200:
                _VISITING.pop(next(iter(_VISITING)))
            return
        else:
            self.data.setdefault("current_by_site", {})[place] = key
        self._now_set.add(place)

    def learner(self, name: Optional[str] = None) -> Optional[dict]:
        name = name or self.current()
        return self.data["learners"].get(_key(name)) if name else None

    def names(self) -> List[str]:
        return [l["name"] for l in self.data["learners"].values()]

    def forget(self, name: str) -> bool:
        """Everything the teachers keep about a learner, away for good: every teacher's part, the lessons kept
        aside, and who is learning where. A lesson going on right now is not written either."""
        key = _key(name)
        with _SAVING:
            disk = self._read()
            found = disk is not None and (key in disk["learners"] or
                                          any(e.get("learner") == key for e in (disk.get("aside") or {}).values()))
            _FORGOTTEN.setdefault(self.path, []).append(key)
            found = self._let_go() or found
            if found:
                self._drop(disk := disk or {"learners": {}}, key)
                self._write(json.dumps(disk, ensure_ascii=False, indent=1))
        return found

    @staticmethod
    def _drop(data: dict, key: str) -> bool:
        there = data["learners"].pop(key, None) is not None
        asides = data.get("aside") or {}
        for i in [i for i, e in asides.items() if e.get("learner") == key]:
            del asides[i]
        if not asides:
            data.pop("aside", None)
        if data.get("current") == key:
            data["current"] = None
        sites = data.get("current_by_site") or {}
        for place in [p for p, k in sites.items() if k == key]:
            del sites[place]
        return there

    def _let_go(self) -> bool:
        """Those forgotten since last, by any teacher, out of this one's memory too."""
        there = False
        with _SAVING:
            gone = _FORGOTTEN.get(self.path, [])
            for key in gone[self._forgot:]:
                there = self._drop(self.data, key) or there
                for i in [i for i, e in self._copies.items() if e["learner"] == key]:
                    del self._copies[i]
                self._handed = {h for h in self._handed if h[0] != key}
                self._flags_set = {f for f in self._flags_set if f[0] != key}
                for where in [w for w, k in _VISITING.items() if w[0] == self.path and k == key]:
                    _VISITING.pop(where, None)
            self._forgot = len(gone)
        return there

    def add(self, name: str, grade: str) -> dict:
        self._let_go()                       # the same name again is somebody new
        learner = {"name": " ".join(w.capitalize() for w in name.split()), "grade": grade, "teachers": {}}
        self.data["learners"][_key(name)] = learner
        self._set_current(_key(name))
        return learner

    def switch(self, name: str) -> Optional[dict]:
        """Make a known learner the current one here ("it's Sofie now")."""
        if _key(name) in self.data["learners"]:
            self._set_current(_key(name))
            return self.learner()
        return None

    def set_grade(self, learner: dict, grade: str):
        learner["grade"] = grade

    def set_calm(self, learner: dict, on: bool):
        """Calm mode for this learner: a plain setting – no label, no reason, no diagnosis."""
        self._set_flag(learner, "calm", on)

    def set_faces(self, learner: dict, on: bool):
        """The face's expressions for this learner (faces.py) – on unless turned
        off, for someone who finds them distracting. Kept as ``"no_faces": true``."""
        self._set_flag(learner, "no_faces", not on)

    def _set_flag(self, learner: dict, flag: str, on: bool):
        if on:
            learner[flag] = True
        else:
            learner.pop(flag, None)
        for key, ln in self.data["learners"].items():
            if ln is learner:
                self._flags_set.add((key, flag))

    # ---- the staff room ------------------------------------------------
    def put_section(self, name: str, teacher: str, section: dict) -> dict:
        """What ``teacher`` has to say about learner ``name`` (docs/staffroom.md).
        A learner not known yet is added – the same child in every teacher."""
        self._let_go()
        learner = self.learner(name)
        if learner is None:
            learner = {"name": " ".join(w.capitalize() for w in name.split()),
                       "grade": section.get("grade"), "teachers": {}}
            self.data["learners"][_key(name)] = learner
        learner.setdefault("sections", {})[teacher] = section
        self._handed.add((_key(name), teacher))
        return learner

    # ---- one engine of one teacher --------------------------------------
    def state(self, learner: dict, teacher: str, engine: str) -> dict:
        t = learner.setdefault("teachers", {}).setdefault(teacher, {})
        return t.setdefault(engine, {"level": None, "levels": {}, "mistakes": {}, "mistakes_talked": {}})

    def record(self, learner, teacher, engine, level, result: str, mistake: Optional[str] = None):
        self._note(learner, "record", engine, level, result, mistake)
        st = self.state(learner, teacher, engine)
        lv = st["levels"].setdefault(level, {"tried": 0, "right": 0})
        lv["tried"] += 1
        if adaptive.is_right(result):
            lv["right"] += 1
        if mistake:
            st["mistakes"][mistake] = st["mistakes"].get(mistake, 0) + 1
        st["last_seen"] = self._now()

    def covered(self, learner, teacher, engine):
        """A lesson on this engine went all the way through."""
        self._note(learner, "covered", engine)
        self.state(learner, teacher, engine)["covered_at"] = self._now()

    def talked_about(self, learner, teacher, engine, mistake: str):
        self._note(learner, "talked_about", engine, mistake)
        st = self.state(learner, teacher, engine)
        st["mistakes_talked"][mistake] = st["mistakes"].get(mistake, 0)

    def set_level(self, learner, teacher, engine, level: str, mastered: Optional[str] = None):
        self._note(learner, "set_level", engine, level, mastered)
        st = self.state(learner, teacher, engine)
        st["level"] = level
        if mastered:
            lv = st["levels"].setdefault(mastered, {"tried": 0, "right": 0})
            lv["mastered_at"] = self._now()
            lv["reviews"] = 0
            lv.pop("reviewed_at", None)

    def reviewed(self, learner, teacher, engine, level: str, passed: bool):
        self._note(learner, "reviewed", engine, level, passed)
        lv = self.state(learner, teacher, engine)["levels"].setdefault(level, {"tried": 0, "right": 0})
        if passed:
            lv["reviews"] = lv.get("reviews", 0) + 1
            lv["reviewed_at"] = self._now()
        else:  # not mastered after all: practise it again
            lv.pop("mastered_at", None)
            self.state(learner, teacher, engine)["level"] = level

    def due(self, learner, teacher, now: Optional[float] = None) -> List[Tuple[str, str]]:
        """[(engine, level)] of this teacher's mastered levels due for review."""
        now = now or time.time()
        out = []
        for engine, st in learner.get("teachers", {}).get(teacher, {}).items():
            for level, lv in st["levels"].items():
                if adaptive.review_due(lv, now):
                    out.append((engine, level))
        return out

    def tried(self, learner, teacher, engine) -> int:
        st = learner.get("teachers", {}).get(teacher, {}).get(engine)
        return sum(lv["tried"] for lv in st["levels"].values()) if st else 0


class TopicsProgress(Progress):
    """Keeps only that a topic has been gone through – never an answer, a
    score, a level or a mistake. For teachers where what a child answers
    could say something about them (rights, religion, the body, the brain).

    Within a session the levels move as usual, but that state lives in memory
    only; the learners file gets ``{"<topic>": {"covered_at": …}}`` and nothing
    else. A teacher uses it with ``make_progress``::

        def make_progress(self, path, owner):
            return TopicsProgress(path, owner=owner)
    """

    def __init__(self, path: Optional[str] = None, owner: Optional[str] = None):
        super().__init__(path, owner)
        self._mem = {}

    def state(self, learner: dict, teacher: str, engine: str) -> dict:
        key = (id(learner), teacher, engine)
        return self._mem.setdefault(key, {"level": None, "levels": {}, "mistakes": {}, "mistakes_talked": {}})

    def _keeps(self, what: str) -> bool:
        return what == "covered"       # never an answer, not in a lesson kept aside either

    def covered(self, learner, teacher, engine):
        self._note(learner, "covered", engine)
        learner.setdefault("teachers", {}).setdefault(teacher, {})[engine] = {"covered_at": self._now()}

    def due(self, learner, teacher, now: Optional[float] = None) -> List[Tuple[str, str]]:
        return []                      # nothing mastered is kept, so nothing is due

    def tried(self, learner, teacher, engine) -> int:
        st = self._mem.get((id(learner), teacher, engine))
        return sum(lv["tried"] for lv in st["levels"].values()) if st else 0
