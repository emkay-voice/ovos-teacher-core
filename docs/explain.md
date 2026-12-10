# Explaining at three levels – "explain it simpler", "more technical"

The same teacher is asked what something is by a six-year-old, a
twelve-year-old and a grown-up who wants the detail. So a concept can be
explained three ways, and the learner moves between them:

| Level | Key | What |
|---|---|---|
| simple | `concept_<name>_simple` | a picture in your head – current is water in a pipe |
| normal | `concept_<name>_normal` | the words and the rule |
| technical | `concept_<name>_technical` | more of the subject, more numbers |

`concept_title_<name>` is written at the top of the board, and
`concept_<name>.voc` holds what is asked ("what is voltage").

The level to start at follows the learner's grade: simple up to grade 4,
technical from grade 10 and for grown-ups, normal in between. "Explain it
simpler" and "more technical" move one level, in every language
(teacher-core's `explain_simpler.voc` / `explain_technical.voc` and intents),
and say so at either end ("that was the simplest explanation I have"). The
level asked for last is used for the rest of the conversation; it isn't saved.

## In a teacher

```python
class ScienceTeacherSkill(TeacherSkill):
    explain_levels = True                                  # the intents and the session command
    concept_for_engine = {"ohms_law": "ohms_law"}          # what "simpler" means in that lesson
    concept_drawings = {"ohms_law": {"kind": "picture", "name": "water_pipe"}}

    def handle_what_is(self, message):
        self.explain_concept("ohms_law")                   # at the learner's level
```

- `explain_concept(name, level=None)` runs an `explain.Explain` session: the
  text sentence by sentence, each written on the board as it is said, with
  the drawing. Subclass `Explain` and override `after()` to offer an example
  or an experiment afterwards.
- "Simpler" / "more technical" work **on their own** (about the concept named,
  or the one explained last), **in an explanation**, and **in the middle of
  any lesson** – there the explanation of the lesson's concept is said at
  the new level, then "now, back to what we were doing" and the question
  again.
- `testing.check_concepts(locale, langs)` checks that every concept has all
  three levels in every language.

## A teacher's own commands in a session

"Simpler" in a lesson works through a hook every teacher can use for its
own commands – the language teacher's "say it slower", the reading teacher's
"spell it":

```python
def session_command(self, utterance):
    if self.voc_match(utterance, "slower"):
        self.say(self.slowly(self._asking[0]))
        self.resume(back=None)          # the question again, with its board
        return True                     # used up: the lesson waits where it was
    return super().session_command(utterance)
```

teacher-core's own commands (hint, say it again, stop …) win when they are
all that was said. When a teacher's phrase only contains one – "explain it
simpler" holds "explain it" (I don't know) – the teacher's should win only
when it is longer: `self.core_command(utterance)` gives `(name, length)`.
