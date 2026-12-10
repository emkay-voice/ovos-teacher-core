"""The device's place: where it is, its time zone – and "nobody chose this place".

A teacher that answers for a place (the sky tonight, the sunset, the
out-of-hours line, a time) needs the device's location from mycroft.conf,
and has to refuse when there is none. OpenVoiceOS' default location is
Lawrence, Kansas: on a device nobody has set a location on, that would give
a Danish child an American sky and American phone numbers, so that location
counts as unknown – better "I don't know where you are" (``place_unknown``,
in every language) than an answer for the wrong place.

    place = place_of(self.location)          # or TeacherSkill.place()
    if place is None:
        self.say(renderer.line("place_unknown"))
    now = place.now()
"""
import datetime as dt
from dataclasses import dataclass
from typing import Optional


@dataclass
class Place:
    lat: Optional[float]
    lon: Optional[float]
    tz: dt.tzinfo
    town: str = ""
    country: Optional[str] = None      # ISO code: "DK"
    region: Optional[str] = None       # the state code: "84" (Region Hovedstaden)

    def now(self) -> dt.datetime:
        return dt.datetime.now(self.tz)

    def today(self) -> dt.date:
        return self.now().date()


def is_ovos_default(location: Optional[dict]) -> bool:
    """True for OpenVoiceOS' default location (Lawrence, KS) – nobody chose it."""
    try:
        city = location["city"]
        return city["name"] == "Lawrence" and city["state"]["code"] == "KS"
    except (KeyError, TypeError):
        return False


def time_zone(location: Optional[dict]) -> dt.tzinfo:
    """The location's time zone from its IANA name – on a small device without
    a time-zone database, the offset mycroft.conf has, else the device's own."""
    tz = (location or {}).get("timezone") or {}
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(tz["code"])
    except Exception:  # noqa: BLE001 – no tz database, or no name
        pass
    try:
        return dt.timezone(dt.timedelta(milliseconds=int(tz["offset"])))
    except Exception:  # noqa: BLE001
        return dt.datetime.now().astimezone().tzinfo


def place_of(location: Optional[dict], need_coordinates: bool = False) -> Optional[Place]:
    """The Place of mycroft.conf's ``location`` – None when there is none, when
    it is OpenVoiceOS' default that nobody chose, or (``need_coordinates``)
    when it has no latitude and longitude."""
    if not location or is_ovos_default(location):
        return None
    try:
        lat = float(location["coordinate"]["latitude"])
        lon = float(location["coordinate"]["longitude"])
    except (KeyError, TypeError, ValueError):
        if need_coordinates:
            return None
        lat = lon = None
    city = location.get("city") or {}
    state = city.get("state") or {}
    country = ((state.get("country") or {}).get("code") or "").upper() or None
    region = str(state["code"]) if state.get("code") is not None else None
    if lat is None and not country:
        return None
    return Place(lat, lon, time_zone(location), (city.get("name") or "").strip(), country, region)
