# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-teacher-core/main/icon.png' card_color='#1E2735' width='50' height='50' style='vertical-align:bottom'/> ovos-teacher-core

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

## Keeping children safe

**Every teacher built on teacher-core has this, and it can't be turned off** –
not by the teacher, not in the control panel. A teacher gets it without
writing a line of code.

When a child tells something serious – someone hurts them, they are afraid at
home, they are being bullied, they want to hurt themselves – in the middle of
a maths lesson too, the teacher:

- stays **calm and kind**: it was good that you told me, and it's not your fault
- **never asks** about it ("who did it?", "what happened?") and **never
  promises to keep it a secret**
- points to **a grown-up the child feels safe with** – a teacher, a
  pedagogue, someone in the family, or mum or dad *if you feel safe with
  them*. It never takes for granted that the parents are the safe ones
- gives **the children's helpline of the child's country**, said digit by
  digit and shown big on the screen, and **the emergency number**. If the
  child is in danger right now ("he's coming"), the emergency number comes
  first. For self-harm it uses the country's self-harm line where there is one
- **stops the lesson**, with no summary and no goodbye, and doesn't bring it
  up again

The same when someone has swallowed pills or something toxic – get a
grown-up now, the emergency number, and the country's poison line – and for a
child who isn't allowed to eat, won't eat or hates their body
– never a word about food, weight or diets. And a grown-up who tells
something serious (a learner whose grade is "grown-up") hears a grown-up's
answer – someone they trust, their doctor, and a helpline for grown-ups. When
the teacher can't tell, it answers as to a child.

It listens in lessons, quick practice, homework help and the quiz, and
outside a lesson too: "I need help" or "someone hurts me" said to the
assistant gets the same answer, before anything else answers.

**Nothing about it is kept** – not in progress, learner profiles, the staff
room, the PDFs for parents, logs or anything synced later. The grown-up it is
about can be a parent, and parents can see the progress.

The helplines are in [helplines.json](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/helplines.json)
(Denmark, Sweden, Norway, Germany, the Netherlands, France, Spain, Italy,
Portugal, Brazil, the UK and the US), each with its source and the date it was
checked. Other countries get 112 and "tell a grown-up you feel safe with".

> **Not reviewed yet.** The texts and the phrases that recognise a serious
> sentence are machine made, in every language. They must be written or
> reviewed by people who work with children – for example Børns Vilkår or
> Red Barnet – and until then each language says `"reviewed": false`. A
> teacher about sensitive subjects (children's rights, the body) should not
> go into a store before that.

All of it, and how a serious sentence is recognised, is in
[docs/safety.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/safety.md).

## Calm mode, and a break for everyone

Some children need the teachers calmer and more predictable – children with
autism or ADHD, many children without a diagnosis, a tired child at the end
of the day. A parent turns **calm mode** on per learner in the control panel:
short sentences with the same words each time, quiet praise, the plan said
first ("First: I show you one. Then: we do one together. Then: you do 6."),
how many are left, a warning before the end, the steps on the screen and more
time to answer. It is stored as `"calm": true` and nothing else – no label,
no reason, no diagnosis.

**"I need a break"** works for every child, calm mode or not: the lesson
waits quietly and goes on where it stopped. See [docs/calm.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/calm.md).

**The face reacts** at a lesson's moments – `happy` at a right answer,
`proud` at a run or a finished lesson, `pondering` along with a wrong one
(never `sad`), `look-up` at a hint – one `ovos.face.expression` message that
a GUI without faces simply ignores. Calm mode keeps it to `happy`, the safety
layer shows none, and it can be turned off per learner. A teacher adds its
own with `FACES` or `self.face("loving", 3)`. See [docs/faces.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/faces.md).

## Which teacher answers "teach me …"

With many teachers on one device, teacher-core's **teacher pipeline** decides
who gets "teach me fractions", "shall we do some times tables" and "school
time", in every language – the teacher of that topic, or a question when two
fit. "School time" makes a plan across all the teachers. See
[docs/pipeline.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/pipeline.md).

The pipeline also knows the teachers that **aren't** on the device, from a
catalogue that comes with teacher-core. When only such a teacher knows the
topic, it says so: a teacher that is installed but not loaded yet takes a
moment ("the first time takes a little while"), one that isn't installed is
offered and fetched on yes – asking to go online first if the device is local
only – and the question is asked again when the teacher is ready. Teachers
about the body, the brain and children's rights are never fetched by voice.
See [docs/catalog.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/catalog.md).

## Without the control panel

The settings are in `~/.config/mycroft/mycroft.conf`, under `intents` → `ovos-teacher-pipeline`:

| Setting | Default | What it does |
|---|---|---|
| `suggest` | `true` | When Wikipedia or another skill has answered a question a teacher knows more about, offer that teacher – at most once a day per topic |
| `catalog` | `true` | When only a teacher that isn't installed knows what you asked, say so and offer to fetch it |
| `wait_reply` | `1.0` | Seconds to wait for a teacher to answer |

For example, only the teachers you have, and only when you ask for them:

```json
{
  "intents": {
    "ovos-teacher-pipeline": {
      "suggest": false,
      "catalog": false
    }
  }
}
```

If `mycroft.conf` already has a `intents` part, put the plugin's part inside it. Restart OpenVoiceOS
afterwards.

Each teacher has its own settings – how many problems, how long to think, write on the screen – in its own file: see
its README, like [the maths teacher's](https://github.com/emkay-voice/ovos-skill-math-teacher#without-the-control-panel).

## What is in it

| Part | What |
|---|---|
| [engine.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/engine.py) | The engine contract: an engine makes one kind of problem – with its knobs, its levels, worked steps, hints and typical mistakes – and checks an answer: right, wrong or nearly |
| [grades.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/grades.py) | One grade ladder for every country, by age: pre-school (3) to grade 10 (16), and a step for adults |
| [curriculum.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/curriculum.py) | Levels and curriculum maps in YAML: grade → goals → levels, with practical and oral goals marked |
| [lesson.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/lesson.py) | The lesson, quick practice, review, homework help, the quiz, the demo, and a talk where nobody is right or wrong ([docs/talk.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/talk.md)) – text in, text out |
| [adaptive.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/adaptive.py) | Placement, up and down the levels, mastery, review after 1, 3, 7 and 21 days, mistake patterns |
| [progress.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/progress.py) | Learners on the device, shared by all teachers ("it's Sofie's turn") |
| [report.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/report.py) | What a learner has been through: said in a few sentences, shown on the screen, and as a PDF for the parents – one teacher, or the staff room: every teacher in one PDF ([docs/staffroom.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/staffroom.md)) |
| [safety.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/safety.py) | Keeping children safe: when a child tells something serious, every teacher answers calmly, points to a safe grown-up and the country's helpline, stops the lesson and keeps nothing ([docs/safety.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/safety.md)) |
| Calm mode | Per learner, without a diagnosis: short lines, the same words, the plan said and shown, how many are left, more time – and "I need a break" for everyone ([docs/calm.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/calm.md)) |
| [explain.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/explain.py) | A concept explained at three levels – simple, normal, technical – starting at the learner's grade, and "explain it simpler" / "more technical" in every language, also in the middle of a lesson ([docs/explain.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/explain.md)) |
| [answer.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/answer.py) | A teacher that mostly answers: an answer said line by line with its board, the same from an intent and from common query, with a follow-up – no learner needed ([docs/answers.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/answers.md)) |
| [place.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/place.py) | The device's place and time zone – and "nobody chose this place" (OpenVoiceOS' default, Lawrence KS) – with "I don't know where you are" in every language |
| [pipeline.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/pipeline.py) | The teacher pipeline: one place that decides which teacher gets "teach me fractions", "shall we do some times tables", "school time" – in every language, before Padatious ([docs/pipeline.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/pipeline.md)) |
| [catalog.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/catalog.py) | The catalogue of released teachers – subject and topics per language, written from their own locale with `python -m ovos_teacher_core.catalog ../ovos-skill-*-teacher` – so the pipeline knows who knows what isn't on the device ([docs/catalog.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/catalog.md)) |
| [examples.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/examples.py) | `python -m ovos_teacher_core.examples <skill>`: the examples in a teacher's `skill.json`, from what the pipeline understands |
| [pack.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/pack.py) | `python -m ovos_teacher_core.pack <skill>`: a teacher's dialogs into one `teacher.json` per language – a few hundred files instead of thousands, for Emkay in the browser |
| [spelling.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/spelling.py) | Spelling a word letter by letter with the letter names of its language, and hearing a word spelled |
| [board.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/board.py) | The board: everything said is written on the screen as it is said – the problem at the top, the working under it |
| [speech.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/speech.py) | Dialogs and vocab in OpenVoiceOS' own format; the teacher decides how values are said and answers heard |
| [skill.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/skill.py) | `TeacherSkill`, the OpenVoiceOS skill a teacher builds on |
| [controlpanel.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/controlpanel.py) | The shared control-panel page (learners, stop, settings), put together with the teacher's own |
| [testing.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/testing.py) | Test helpers: engines over many seeds, dialogs in every language, curriculum maps |
| [places.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/places.py) | One lesson at each Emkay in a house: what belongs to the place and not to the teacher |
| [aside.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/aside.py) | Lessons kept aside until we know whose they were, and the last one out again ([docs/who.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/who.md)) |
| [data.py](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/data.py) | Finding data packages that have their own licence |

## Make a teacher

[docs/new-teacher.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/new-teacher.md) walks through it, with
[examples/capitals](https://github.com/emkay-voice/ovos-teacher-core/blob/main/examples/capitals) – a whole, small teacher of European
capitals – to copy.

The teachers talk to whoever is there – a child, a grown-up or a family – and
[docs/words.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/words.md)
says which words they use for it.

## Learners and privacy

Learners and their progress are kept in one JSON file on the device
(`~/.local/share/ovos-teacher-core/learners.json`), shared by every teacher, so
a child is the same child in maths and in spelling. Nothing is sent anywhere.
The format is plain, so My Emkay can sync it between a family's devices later.
Each teacher also leaves its part of the overview there – the staff room – and
a teacher that is no skill (Code Teacher in Emkay Blocks) can hand its part
over on the bus ([docs/staffroom.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/staffroom.md)).

**In a house with an Emkay in every room** one teacher serves them all. Each
Emkay has its own lesson, its own board and its own learner: *"it's Emma now"* in
the kitchen is for the kitchen, an answer goes to the lesson where it was said,
and "stop" stops the lesson there. The learners are the house's, so Emma is the
same Emma in every room. Where nobody has said who they are, and there are
several, the teacher asks. On a device with its own brain nothing is different.

**Is it really Emma?** When the house says it isn't sure, a lesson is given at
Emma's level and kept aside: it changes nothing of hers until she says it was her
([docs/who.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/who.md)).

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

The shared texts (praise, correction, hints, switching learner, the safety
layer, calm mode) are in [locale/](https://github.com/emkay-voice/ovos-teacher-core/blob/main/ovos_teacher_core/locale): what is said in
one `teacher.json` per language, and what is heard as OpenVoiceOS `.voc` and
`.intent` files, plus the teacher pipeline's ways of asking in `pipeline.json`.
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
credits. See [docs/DATA.md](https://github.com/emkay-voice/ovos-teacher-core/blob/main/docs/DATA.md).

## Category
**Education**

## Tags
#education #teacher #learning #family

## Questions and ideas

Ask, share an idea or show what you made in [Teachers](https://github.com/orgs/emkay-voice/discussions/categories/teachers) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-teacher-core/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
