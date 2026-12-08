# <img src='icon.png' card_color='#1E2735' width='50' height='50' style='vertical-align:bottom'/> ovos-teacher-core

> **Concept** – an idea being tried out: built, but not yet used day to day.
> It may change a lot, or be dropped. Not in the Emkay store yet.

A shared library for [OpenVoiceOS](https://openvoiceos.org) teacher skills.
It holds everything a teacher needs that is not the school subject itself, so a
new teacher is **engines plus content**. Made for
[Emkay](https://github.com/emkay-voice/emkay), works on any OpenVoiceOS. It is
light, pure Python, so it also runs in Emkay Light.

The first teacher built on it is the
[maths teacher](https://github.com/emkay-voice/ovos-skill-math-teacher).
Teachers for Danish, English and other languages, geography and a science quiz
are meant to follow.

## How Emkay teaches

Every teacher teaches the same way:

- **I show you** – Emkay solves one out loud, step by step.
- **We do one together** – Emkay asks the small questions on the way.
- **You practise** – a handful on your own, with hints, praise, and an
  explanation of the mistake when it goes wrong.

Besides the lesson there is **quick practice** ("give me ten"), **homework
help** (the learner says a problem, Emkay explains it) and a **quiz** where
several children take turns, each at their own level. "Hint", "say it again",
"I don't know" and "stop" work everywhere.

The teacher is patient. Children think at their own pace, so after a question
it waits a full minute (a setting, up to five). During a lesson it asks the
listener for OVOS' hybrid listening (`recognizer_loop:state.set`, as
ovos-dinkum-listener has it): after a question the listener listens on
without the wake word, and the teacher keeps that open by staying active
while it waits – so a late answer is heard, with no listening sound and no
wake word. Afterwards the mode is put back. A listener without the modes
gets the microphone opened again now and then instead. The listening comes
from [ovos-patient-listening](https://github.com/emkay-voice/ovos-patient-listening),
which the board games and quizzes use too. A long silence
gets a kind word ("take your time") and the question again, then a gentle
"are you still there?" – only after that does the lesson pause.

To see that it all looks and sounds right – or to film it – there is a
**demo**: "show me all the maths examples" goes through every topic with one
worked example, "show me examples of percentages" goes through one topic at
every level, from the easiest to the hardest. The sentences are the
teacher's own (`demo.intent`) and name its subject, so several teachers – or
other skills with a demo – don't answer each other's. Nobody is asked anything and nothing is saved;
"stop" ends it. It can also be started from the control panel.

While the teacher talks, what it says is written on the screen – the problem
big at the top, the working under it, the line being said lit up. Hearing and
reading go well together.

## What is in it

| Part | What |
|---|---|
| [engine.py](ovos_teacher_core/engine.py) | The engine contract: an engine makes one kind of problem – with its knobs, its levels, worked steps, hints and typical mistakes – and checks an answer: right, wrong or nearly |
| [grades.py](ovos_teacher_core/grades.py) | One grade ladder for every country, by age: pre-school (3) to grade 10 (16), and a step for adults |
| [curriculum.py](ovos_teacher_core/curriculum.py) | Levels and curriculum maps in YAML: grade → goals → levels, with practical and oral goals marked |
| [lesson.py](ovos_teacher_core/lesson.py) | The lesson, quick practice, review, homework help, the quiz, the demo, and a talk where nobody is right or wrong ([docs/talk.md](docs/talk.md)) – text in, text out |
| [adaptive.py](ovos_teacher_core/adaptive.py) | Placement, up and down the levels, mastery, review after 1, 3, 7 and 21 days, mistake patterns |
| [progress.py](ovos_teacher_core/progress.py) | Learners on the device, shared by all teachers ("it's Sofie's turn") |
| [report.py](ovos_teacher_core/report.py) | What a learner has been through: said in a few sentences, shown on the screen, and as a PDF for the parents – one teacher, or the staff room: every teacher in one PDF ([docs/staffroom.md](docs/staffroom.md)) |
| [safety.py](ovos_teacher_core/safety.py) | Keeping children safe: when a child tells something serious, every teacher answers calmly, points to a safe grown-up and the country's helpline, stops the lesson and keeps nothing ([docs/safety.md](docs/safety.md)) |
| Calm mode | Per learner, without a diagnosis: short lines, the same words, the plan said and shown, how many are left, more time – and "I need a break" for everyone ([docs/calm.md](docs/calm.md)) |
| [pipeline.py](ovos_teacher_core/pipeline.py) | The teacher pipeline: one place that decides which teacher gets "teach me fractions", "shall we do some times tables", "school time" – in every language, before Padatious ([docs/pipeline.md](docs/pipeline.md)) |
| [examples.py](ovos_teacher_core/examples.py) | `python -m ovos_teacher_core.examples <skill>`: the examples in a teacher's `skill.json`, from what the pipeline understands |
| [pack.py](ovos_teacher_core/pack.py) | `python -m ovos_teacher_core.pack <skill>`: a teacher's dialogs into one `teacher.json` per language – a few hundred files instead of thousands, for Emkay in the browser |
| [spelling.py](ovos_teacher_core/spelling.py) | Spelling a word letter by letter with the letter names of its language, and hearing a word spelled |
| [board.py](ovos_teacher_core/board.py) | The board: everything said is written on the screen as it is said – the problem at the top, the working under it |
| [speech.py](ovos_teacher_core/speech.py) | Dialogs and vocab in OpenVoiceOS' own format; the teacher decides how values are said and answers heard |
| [skill.py](ovos_teacher_core/skill.py) | `TeacherSkill`, the OpenVoiceOS skill a teacher builds on |
| [controlpanel.py](ovos_teacher_core/controlpanel.py) | The shared control-panel page (learners, stop, settings), put together with the teacher's own |
| [testing.py](ovos_teacher_core/testing.py) | Test helpers: engines over many seeds, dialogs in every language, curriculum maps |
| [data.py](ovos_teacher_core/data.py) | Finding data packages that have their own licence |

## Make a teacher

[docs/new-teacher.md](docs/new-teacher.md) walks through it, with
[examples/capitals](examples/capitals) – a whole, small teacher of European
capitals – to copy.

## Learners and privacy

Learners and their progress are kept in one JSON file on the device
(`~/.local/share/ovos-teacher-core/learners.json`), shared by every teacher, so
a child is the same child in maths and in spelling. Nothing is sent anywhere.
The format is plain, so My Emkay can sync it between a family's devices later.
Each teacher also leaves its part of the overview there – the staff room – and
a teacher that is no skill (Code Teacher in Emkay Blocks) can hand its part
over on the bus ([docs/staffroom.md](docs/staffroom.md)).

**Questions asked of the assistant** – "what is a denominator?", "what is 47
times 23?" – are answered by the teacher through OVOS' common query, beside
Wikipedia and the calculator, and the teacher wins on its own subject: a
short answer, then "shall I show you how to work it out?". It can be switched
off in the control panel.

"How am I doing in maths?" gets a few sentences – steps mastered, what the
child is good at, what to practise and go over again, the grade's goals
reached – and the overview on the screen. In the control panel each learner
can be downloaded as a PDF (or all of them in one): every topic with its step,
problems, share right and when it was last practised, and the curriculum
goals of the grade reached, on the way or not yet. The PDF is written by
teacher-core itself, so nothing needs installing, and it is made on the device.

## Languages

The shared dialogs (praise, correction, hints, switching learner) are plain
OpenVoiceOS `.dialog`, `.voc` and `.intent` files in
[locale/](ovos_teacher_core/locale), so they translate like any other skill's.
They are in every Emkay language: English and Danish written by hand, and
Catalan, Basque, Galician, German, Spanish, French, Italian, Dutch, Norwegian,
Portuguese (Portugal and Brazil) and Swedish **machine translated** – only
loosely read through, so corrections from native speakers are very welcome.
The shared control-panel page is in all of them too. A teacher's own texts
live in the teacher, and come first.

## Data and licences

The code is Apache-2.0. Data under other licences (CC BY or CC BY-SA – Tatoeba
sentences, Universal Dependencies treebanks, Open Trivia DB questions) never
goes into it: it lives in separate data packages with their own licence and
credits. See [docs/DATA.md](docs/DATA.md).

## Category
**Education**

## Tags
#education #teacher #learning #kids

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
