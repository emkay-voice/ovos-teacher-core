# A teacher that mostly answers

Some teachers are first of all answerers. "What can I see in the sky
tonight?", "is 38.2 a fever?", "how long does an egg boil?" – most people
only ever ask, and the lessons are an extra. teacher-core has what such a
teacher needs, and none of it needs a learner: only a lesson does.

## An answer, said line by line with its board

```python
from ovos_teacher_core.answer import Answer

def tonight(self):
    r = self._teacher().renderer
    a = Answer(r.pair("title_tonight")[1], place=self.place().town,
               drawing={"kind": "svg", "svg": moon_svg})
    a.add(r.pair("moon_tonight", {"rises": moonrise}))          # a datetime: said "21 40", written "21.40"
    a.add(r.pair("planets_tonight", {"planets": ...}))
    a.offer, a.then = "offer_map", "map"                         # "shall I show it on the star map?"
    return a

def handle_tonight(self, message):          # an intent
    self.say_answer(self.tonight())

def answer_question(self, utterance):       # OVOS' common query
    return self.tonight() if self.about_the_sky(utterance) else None

def then_map(self, data):                   # "yes" to the offer, from either
    self.say_answer(self.star_map())
```

`say_answer` says each line with the board showing it, then asks the offer;
"yes" calls `then_<name>(data)`. An `Answer` returned from `answer_question`
goes through common query and is said, shown and followed up the same way.
A plain dict from `answer_question` can carry a `board` that is shown while
the answer is said. No board without a screen, or when the setting is off.

More an answer can say:

```python
a.lesson = "fractions"                   # "shall we practise fractions?" – then_lesson starts it
a.add(r.pair("care_emergency"), drawing={"kind": "number", "number": "112"})   # this line's own drawing
a.concept, a.level = "voltage", "simple" # "explain it simpler" is about it afterwards
```

- **`lesson`**: an answer with no offer of its own asks `qa_offer_lesson`
  with the topic's name, and "yes" runs `then_lesson` – a learner is asked
  for only then. A teacher that talks instead of teaching can write its own
  `then_lesson`.
- **A drawing per line**: shown while that line is said; lines without one
  show the answer's `drawing`.
- **`concept` / `level`**: remembered when the answer is said (only when
  ours was chosen in common query), so "explain it simpler" and "more
  technical" are about it. `level` defaults to the learner's.
- **Calm mode**: the renderer from `self._teacher()` is calm when the
  device's current learner has calm mode, so an answer built from keys gets
  the calm lines and always the same words – nobody is asked who it is.

## The device's place

```python
place = self.place()                 # place.Place, or None
if place is None:
    self.say(r.line("place_unknown"))   # "I don't know where you are – set your town …", every language
```

`place.place_of(location)` gives latitude, longitude, a time zone (from its
IANA name, or the offset on a small device without a time-zone database),
the town, the country code and the region code. It is `None` when there is
no location, or when it is OpenVoiceOS' default (Lawrence, Kansas) that
nobody chose – better "I don't know where you are" than an answer for the
wrong place. `need_coordinates=True` also wants latitude and longitude.

## Times, dates and durations

Hand the Renderer a `datetime`, `date` or `timedelta` as a field, and it is
said and written the language's way, with teacher-core's own words:

| Value | Said (da) | Written (da) | Said (en) |
|---|---|---|---|
| `datetime` 15:35 | "15 35" | "15.35" | "3:35 PM" |
| `date` today / tomorrow | "i dag" / "i morgen" | | "today" / "tomorrow" |
| `date` this week | "mandag" | | "Monday" |
| `date` later | "torsdag den fireogtyvende december" | "torsdag den 24. december" | "Thursday, December twenty-fourth" |
| `FullDate(date)` | always the whole date, never "tomorrow" | | |
| `FullDate(date, year=False, weekday=False)` | "fjerde april" | "4. april" | "April fourth" |
| `timedelta` | "7 timer og 10 minutter" | | "7 hours and 10 minutes" |

`FullDate`'s `year` is None (said when it isn't this year), False (never –
for a sentence that names the year itself: "In {year}, Easter Sunday is on
{date}") or True (always). `weekday=False` leaves the weekday out
(`date_plain`). Without the weekday, the date brings the article the language
puts before a date, where it has one – so a teacher's own text leaves it out:

| | `date_plain` | | `date_plain` |
|---|---|---|---|
| da | "4. april" (said "fjerde april") | nb | "den 4. april" |
| en | "April 4" (said "April fourth") | sv | "den 4 april" |
| de | "4. April" | nl | "4 april" |
| ca | "el 4 d'abril" | es | "el 4 de abril" |
| fr | "le 4 avril" | gl | "o 4 de abril" |
| it | "il 4 aprile" | pt | "4 de abril" |
| eu | "apirilaren 4a" | | |

"Today" is `renderer.today()` – set `renderer.clock` to a function giving
the place's own date.

The words are teacher-core's own in the 14 Emkay languages (from the Space
Teacher). In a language teacher-core has no words for, OpenVoiceOS'
[ovos-date-parser](https://github.com/OpenVoiceOS/ovos-date-parser)
(`nice_time`, `nice_date`, `nice_duration`) is used when it is installed – it
covers many more languages. It isn't the first choice in the 14, because it
says clock times the 12-hour way ("fem over halv fire"), leaves the month out
of a date this month and the "and" out of a duration, and its versions have
to match ovos-number-parser's exactly to import at all.

## A picture or a drawing beside the text

The board's `drawing` can be:

- `{"kind": "picture", "path": "/…/pictures/moon.jpg", "credit": "Picture: NASA"}`
  – a picture from the teacher's own folder, fitted beside the text, with its
  credit under it. No credit, no picture.
- `{"kind": "svg", "svg": "<svg …>"}` – the teacher's own drawing in the same
  place (the Moon in its phase, a chart).
- `{"kind": "full", "svg": "<svg …>"}` – the whole screen and no text (the
  starry sky as a calm screen).

The board, colours and fonts stay teacher-core's.

## Around a talk, and a screen that repeats

- `start_talk(learner, topic, **talk_args)` runs a `Talk` with
  `before_talk(topic)` before it (a picture and a sentence about it) and
  `after_talk(topic)` after one that went all the way through.
- `show_repeating(make_board, every=300, for_at_most=3*3600)` draws a screen
  now and again every `every` seconds – the turning starry sky, a clock –
  until "stop", which ends it like it ends a session.

## Words for questions

"What is …", "how do you …", "how many …", "why …" and "tell me about …"
are teacher-core's own in every language (`question_what.voc`,
`question_how.voc`, `question_how_much.voc`, `question_why.voc`,
`question_tell.voc`), so a teacher that answers questions doesn't copy them:

```python
def answer_question(self, utterance):
    if self.asks(utterance, "what") and self.topic_in(utterance) == "waltz":
        ...
    kind = self.question_kind(utterance)     # "how_much" for "how many beats …" – the longest phrase wins
```

A teacher's own `question_<kind>.voc` wins, as with every voc.
