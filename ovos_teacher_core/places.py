"""Where a lesson is: one teacher, and an Emkay in every room.

In a house the skills run once, for all of its devices. Emil has a lesson in the
living room while Emma has one in the kitchen – with the same teacher. What
belongs to a conversation is kept per place here: the lesson, what was said to it,
the question asked, the board, what "explain it simpler" is about, and how long
the listener has waited.

A place is the session of the message being handled: on a HiveMind satellite its
own, on a device with its own brain always "default". So there nothing changes.
"""
import queue
import threading
from contextlib import contextmanager
from typing import List, Optional

DEFAULT = "default"
#: places nobody has a lesson in are forgotten when there are more than these
KEEP = 60
#: how far up the stack to look for the message being handled
FRAMES = 30


def _session(message) -> dict:
    session = (getattr(message, "context", None) or {}).get("session")
    return session if isinstance(session, dict) else {}


def key_of(message) -> str:
    """The place a message comes from: its session."""
    return _session(message).get("session_id") or DEFAULT


def names_a_place(message) -> bool:
    return bool(_session(message).get("session_id"))


def name_of(message) -> Optional[str]:
    """What "who is learning here" is kept under (progress.py): the device's name
    in the house (``site_id``), or its session while it lasts when it has none.
    None on a device with its own brain: there it is the device's."""
    key = key_of(message)
    if key == DEFAULT:
        return None
    site = _session(message).get("site_id")
    return site if site and site != "unknown" else f"session:{key}"


#: how sure whoever sent the message has to be of who it is, before a lesson counts:
#: OVOS-USER-ID-1's levels (0 nobody, 2 said a name, 3 and up recognised or confirmed)
SURE = 3


def vouched(message) -> Optional[dict]:
    """What the house says about who is at this Emkay: {"id", "name", "level"}, or
    None when nobody says anything – then who you say you are is taken as it is, as
    on a device with its own brain. The house writes it in the message's context
    (``user_id``, ``user_name``, ``auth_level``) on every message it lets in."""
    ctx = getattr(message, "context", None) or {}
    if "auth_level" not in ctx:
        return None
    try:
        level = int(ctx.get("auth_level") or 0)
    except (TypeError, ValueError):
        level = 0
    return {"id": ctx.get("user_id"), "name": ctx.get("user_name"), "level": level if ctx.get("user_id") else 0}


class Place:
    """What one conversation with the teacher has going."""

    def __init__(self):
        self.session = None              # the lesson running here
        self.last_session = None         # the last one run (school time asks if it was stopped)
        self.asking = None               # (line, board, answer_lang, answer_mode) – the question now asked
        self.explained = None            # (concept, level) – what "explain it simpler" is about
        self.level_pref = None           # the explanation level asked for last
        self.board_shown = False
        self.heard = queue.Queue()
        self.passing = None              # a list while a live step lets sentences through
        self.asked = set()               # lessons kept aside that were asked about here
        self.patience = None             # ovos-patient-listening's state


class Places:
    def __init__(self):
        self._all = {}
        self._lock = threading.RLock()
        self._pinned = threading.local()

    def message(self):
        """The message being handled: the one the thread's lesson started with, or the one on the stack."""
        pinned = getattr(self._pinned, "stack", None)
        if pinned:
            return pinned[-1]
        try:
            from ovos_bus_client.message import dig_for_message
        except ImportError:              # the engines alone, without OpenVoiceOS
            return None
        return dig_for_message(FRAMES)

    @contextmanager
    def at(self, message):
        """Everything done in here, in this thread, is at ``message``'s place."""
        stack = self._pinned.__dict__.setdefault("stack", [])
        stack.append(message)
        try:
            yield self.of(message)
        finally:
            stack.pop()

    def of(self, message) -> Place:
        key = key_of(message)
        with self._lock:
            place = self._all.pop(key, None) or Place()
            self._all[key] = place                      # the one used last is last
            if len(self._all) > KEEP:
                for k in [k for k, p in self._all.items() if p.session is None and k not in (key, DEFAULT)]:
                    if len(self._all) <= KEEP:
                        break
                    del self._all[k]
            return place

    @property
    def here(self) -> Place:
        return self.of(self.message())

    def name(self) -> Optional[str]:
        return name_of(self.message())

    def busy(self) -> List[Place]:
        with self._lock:
            return [p for p in self._all.values() if p.session is not None]


def kept_here(name: str) -> property:
    """An attribute of the teacher that is the place's (``self._session`` is the lesson here)."""
    def get(self):
        return getattr(self._places.here, name)

    def put(self, value):
        setattr(self._places.here, name, value)
    return property(get, put)
