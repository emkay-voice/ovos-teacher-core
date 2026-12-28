"""Lessons kept aside until we know whose they were (emkay-voice/emkay#461).

On an Emkay everybody uses, anyone can say "it's Emma now". The lesson is then
given at Emma's level, but it changes nothing of hers: it is given to a copy of
her, and what would have been written is noted here instead. When we know it was
her – she says so where she is known, or a parent does – it is written after all,
as if it had been then. Else it is thrown away.

In the learners file, beside the learners:

    "aside": {"k3f9": {"learner": "emma", "teacher": "math", "at": 1798400000, "where": "kitchen",
                       "from": {"times_tables": "tables_3_4"},
                       "log": [["record", "times_tables", "tables_3_4", "right", null], …]}}

A confirmed lesson can be taken out again too ("that was Emil"): each learner has
what a teacher's part was before its last lesson, in ``"undo"``.
"""
import copy
import secrets
import time
from typing import List, Optional

#: forgotten when nobody has said yes or no for this long
KEEP_DAYS = 30
#: and never more than this many of one learner's
KEEP_LESSONS = 40


class Asides:
    """Mixed into Progress. Its methods that write call ``_note`` first, and
    use ``_now()`` for the time."""

    def _asides_init(self):
        self._copies = {}           # id(copy) -> its entry, while the lesson runs
        self._aside_new = set()     # put aside here, not saved yet
        self._aside_gone = set()    # accepted or thrown away here, not saved yet
        self._befores = {}          # (learner key, teacher) -> its part before the lesson running now
        self._when = None           # the time of the lesson being written after all

    def _now(self) -> int:
        return int(self._when or time.time())

    # ---- while the lesson runs -------------------------------------------------
    def set_aside(self, learner: dict, teacher: str) -> dict:
        """A copy of ``learner`` for a lesson that isn't confirmed."""
        if self.is_aside(learner):
            return learner
        key = self.key_of(learner)
        stand_in = copy.deepcopy(learner)
        for k, entry in list(self._copies.items()):      # made for a lesson that never came
            if not entry["running"] and time.monotonic() - entry["made"] > 600:
                del self._copies[k]
        self._copies[id(stand_in)] = {"learner": key, "teacher": teacher, "at": self._now(), "where": self.where(),
                                      "from": {}, "log": [], "id": secrets.token_hex(4), "copy": stand_in, "running": False,
                                      "made": time.monotonic()}
        return stand_in

    def is_aside(self, learner: Optional[dict]) -> bool:
        return id(learner) in self._copies

    def _note(self, learner: dict, what: str, engine: str, *args):
        entry = self._copies.get(id(learner))
        if entry is None or not self._keeps(what):
            return
        if engine not in entry["from"]:
            st = (self.data["learners"].get(entry["learner"]) or {}).get("teachers", {}).get(entry["teacher"], {})
            entry["from"][engine] = (st.get(engine) or {}).get("level")
        entry["log"].append([what, engine, *args])

    def _keeps(self, what: str) -> bool:
        return True

    def aside_done(self, learner: dict) -> Optional[dict]:
        """The lesson is over: keep it. None when there was nothing in it."""
        entry = self._copies.pop(id(learner), None)
        if entry is None or not entry["log"]:
            return None
        kept = {k: entry[k] for k in ("learner", "teacher", "at", "where", "from", "log")}
        self.data.setdefault("aside", {})[entry["id"]] = kept
        self._aside_new.add(entry["id"])
        self._forget_old()
        return kept

    def _forget_old(self):
        asides, old = self.data.get("aside") or {}, time.time() - KEEP_DAYS * 86400
        mine = {}
        for i, e in sorted(asides.items(), key=lambda x: -x[1].get("at", 0)):
            mine[e["learner"]] = mine.get(e["learner"], 0) + 1
            if e.get("at", 0) < old or mine[e["learner"]] > KEEP_LESSONS:
                self._aside_away(i)

    def _aside_away(self, i: str) -> Optional[dict]:
        entry = (self.data.get("aside") or {}).pop(i, None)
        if entry is not None:
            self._aside_gone.add(i)
            self._aside_new.discard(i)
        return entry

    # ---- afterwards --------------------------------------------------------------
    def asides(self, learner: Optional[dict] = None, teacher: Optional[str] = None) -> List[dict]:
        """The lessons kept aside, the newest first: {"id", "learner", "name",
        "teacher", "at", "where", "right", "total"} – ``total`` 0 when only the
        topic is kept."""
        key = self.key_of(learner) if learner is not None else None
        out = []
        for i, e in (self.data.get("aside") or {}).items():
            who = self.data["learners"].get(e["learner"])
            if who is None or (key and e["learner"] != key) or (teacher and e["teacher"] != teacher):
                continue
            answers = [x for x in e["log"] if x[0] == "record"]
            out.append({"id": i, "learner": e["learner"], "name": who["name"], "teacher": e["teacher"], "at": e["at"],
                        "where": e.get("where") or "", "total": len(answers),
                        "right": sum(x[3].startswith("right") for x in answers)})
        return sorted(out, key=lambda x: -x["at"])

    def accept(self, i: str) -> Optional[dict]:
        """It was her: write the lesson now, dated when it was. The learner, or None."""
        entry = (self.data.get("aside") or {}).get(i)
        learner = self.data["learners"].get(entry["learner"]) if entry else None
        if learner is None or (self.owner is not None and entry["teacher"] != self.owner):
            return None                             # a teacher writes only its own part
        self._aside_away(i)
        self.before_lesson(learner, entry["teacher"])
        self._when = entry["at"]
        try:
            for what, engine, *args in entry["log"]:
                if what == "set_level" and not self._still_there(learner, entry, engine):
                    # she has moved on since: the lesson counts, her level stays. A step
                    # that was mastered is, whatever came after it
                    if len(args) < 2 or not args[1]:
                        continue
                    level = self.state(learner, entry["teacher"], engine)["level"]
                    self.set_level(learner, entry["teacher"], engine, level, args[1])
                    continue
                getattr(self, what)(learner, entry["teacher"], engine, *args)
                if what == "set_level":
                    entry["from"][engine] = args[0]
                elif what == "record":
                    st = self.state(learner, entry["teacher"], engine)
                    if not st.get("level"):
                        st["level"] = entry["from"][engine] = args[0]
        finally:
            self._when = None
        self.after_lesson(learner, entry["teacher"], entry.get("where"), entry["at"])
        return learner

    def _still_there(self, learner, entry, engine) -> bool:
        return self.state(learner, entry["teacher"], engine).get("level") == entry["from"].get(engine)

    def drop(self, i: str) -> bool:
        """It wasn't: throw it away."""
        return self._aside_away(i) is not None

    # ---- a lesson that counted, and shouldn't have ----------------------------------
    def before_lesson(self, learner: dict, teacher: str):
        """What her part was, so the lesson can be taken out again."""
        if self.is_aside(learner):
            self._copies[id(learner)]["running"] = True
            return
        self._befores[(self.key_of(learner), teacher)] = copy.deepcopy((learner.get("teachers") or {}).get(teacher) or {})

    def after_lesson(self, learner: dict, teacher: str, where=None, at: Optional[int] = None) -> bool:
        """The lesson is over. True when it was put aside."""
        if self.is_aside(learner):
            return self.aside_done(learner) is not None
        before = self._befores.pop((self.key_of(learner), teacher), None)
        if before is not None and before != ((learner.get("teachers") or {}).get(teacher) or {}):
            learner.setdefault("undo", {})[teacher] = {"at": at or self._now(), "where": where or self.where(),
                                                       "part": before}
        return False

    def undo(self, learner: dict, teacher: str) -> bool:
        """"That was Emil": the teacher's last lesson with this learner out again.
        Only the last, and only once."""
        last = (learner.get("undo") or {}).get(teacher)
        if not last or "part" not in last:
            return False
        learner.setdefault("teachers", {})[teacher] = last["part"]
        learner["undo"][teacher] = {}
        return True

    # ---- the shared file ----------------------------------------------------------
    def _reload_asides(self, disk: dict):
        theirs, mine = disk.get("aside") or {}, self.data.get("aside") or {}
        merged = {i: e for i, e in theirs.items() if i not in self._aside_gone}
        merged.update({i: e for i, e in mine.items() if i in self._aside_new})
        if merged:
            self.data["aside"] = merged
        else:
            self.data.pop("aside", None)

    def _asides_saved(self):
        self._aside_new.clear()
        self._aside_gone.clear()
