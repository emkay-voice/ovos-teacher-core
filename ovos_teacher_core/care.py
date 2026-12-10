"""Where to call about health: the country's own doctor, out-of-hours line,
emergency number for illness and injury, and poison line (``care.json``).

The safety layer, and teachers about health, the body or teeth, give the same
numbers from here. The country – and in Denmark the region, because each
region has its own out-of-hours line – comes from the location in
mycroft.conf, never from the language. Every number has the page it was
checked against and the date.

The emergency number for illness isn't always the general one: Norway's
medical emergency number is 113, France's 15 (112 works too). A field that is
null means there is no single national number we could check (poison centres
in Germany, France, Italy and the Netherlands are regional): the teacher then
says it without a number.

OpenVoiceOS' default location is Lawrence, Kansas. On a device nobody has set
a location on, that would give a Danish child an American number, so that
location counts as unknown (:func:`where`): then teacher-core's default
emergency number, and "your doctor" with no number.

Note: Region Hovedstaden (1813) and Region Sjælland (1818) merge into Region
Østdanmark on 1 January 2027 – the numbers have to be checked again then.
"""
import json
from functools import lru_cache
from os.path import dirname, join
from typing import Optional, Tuple

from .place import is_ovos_default  # noqa: F401 – kept here for teachers that import it from care

CARE = join(dirname(__file__), "care.json")
DEFAULT_EMERGENCY = "112"        # works from most mobile phones, also outside Europe


@lru_cache(maxsize=None)
def care() -> dict:
    with open(CARE, encoding="utf-8") as f:
        return json.load(f)


def where(location: Optional[dict]) -> Tuple[Optional[str], Optional[str]]:
    """("DK", "84") from mycroft.conf's location: the country code and the
    region (state) code – (None, None) when there is none, or when it is
    OpenVoiceOS' default that nobody chose (place.py)."""
    from .place import place_of
    p = place_of(location)
    return (p.country, p.region) if p else (None, None)


def lines(country: Optional[str], region: Optional[str] = None) -> dict:
    """The fields the care dialogs are filled with.

    Always ``emergency`` (with ``emergency_source`` / ``emergency_checked``
    when the country is known) and ``known``. ``after_hours`` /
    ``after_hours_number`` when the country (or Danish region) has one line to
    call; ``after_hours_find`` when there is a line but we don't know which (a
    Danish device with no region): "the number is on sundhed.dk".
    ``poison`` / ``poison_number`` when the country has one national poison
    line."""
    entry = care()["countries"].get((country or "").upper())
    if not entry:
        return {"emergency": DEFAULT_EMERGENCY, "known": False}
    out = {"known": True, "country": country.upper(),
           "emergency": entry["emergency"]["number"],
           "emergency_source": entry["emergency"]["source"],
           "emergency_checked": entry["emergency"]["checked"]}
    doctor = entry.get("doctor")
    if doctor:
        out["doctor"] = doctor.get("name") if isinstance(doctor, dict) else doctor
    after = entry.get("after_hours")
    if after and "by_region" in after:
        line = after["by_region"].get(region or "")
        if line:
            after = line
        else:
            out["after_hours"] = after["name"]
            out["after_hours_find"] = after.get("find")
            after = None
    if after:
        out["after_hours"] = after["name"]
        if after.get("number"):
            out.update(after_hours_number=after["number"], after_hours_source=after["source"],
                       after_hours_checked=after["checked"])
    poison = entry.get("poison")
    if poison:
        out.update(poison=poison["name"], poison_number=poison.get("number"),
                   poison_source=poison.get("source"), poison_checked=poison.get("checked"))
        if not out["poison_number"]:
            del out["poison_number"]
    return out
