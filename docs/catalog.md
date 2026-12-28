# The catalogue – who knows what isn't here

Not every teacher can be on every device from the start: each one costs start
time and memory, and on a small device that adds up. Still, "teach me about the
planets" should get a good answer when the teacher that knows it isn't there.
The assistant should know what it doesn't know – but who does.

So teacher-core carries a **catalogue** of the released teachers, and the
[teacher pipeline](pipeline.md) uses it when only a teacher that hasn't
announced itself knows the topic.

## What is in it

One file per language, `ovos_teacher_core/catalog/<lang>.json`, with what each
released teacher would announce:

```json
{"teachers": {"math": {"skill_id": "ovos-skill-math-teacher.emkay-voice",
                       "package": "ovos-skill-math-teacher",
                       "guarded": false,
                       "subject": ["matematik", "matte", "regning"],
                       "topics": {"fractions": ["brøker", "brøk"], "…": []}}}}
```

It is written from the teachers' own locale – `subject.voc`, `topic_<engine>.voc`
and `group_<name>.voc` – so a teacher has nothing new to write:

```
python -m ovos_teacher_core.catalog ../ovos-skill-*-teacher --dry-run
python -m ovos_teacher_core.catalog ../ovos-skill-*-teacher
```

Only teachers with a release on PyPI go in (`--no-pypi` skips the check). Run it
again when a teacher is released or gets new topics, and release teacher-core.
About 25 KB per language, read only for the language in use.

**Guarded** teachers – the ones about the body, the brain and children's rights
(`GUARDED` in `catalog.py`), and any teacher with its own `pipeline_open()` (a
grown-up's switch) – are never fetched by voice.

## What happens

Only at the pipeline's **high** level, and only when a teacher that isn't here
has a *longer* topic phrase than any teacher that is. A teacher that has
announced itself always wins a tie.

Offering to fetch a teacher is more than sending a question to one that is
here, so only a sentence that is surely about learning brings one in: practice,
a quiz or a review ("test me on fractions"), or a lesson phrase with a learning
word in it ("teach me", "learn", "lesson"). Not an explanation – "how does the
heart work?" is left to Wikipedia – and not the loose lesson phrases on their
own ("let's make food", "time for fractions").

The pipeline handles it itself (`ovos-teacher-pipeline.missing`):

1. **Guarded** – it says where the teacher is turned on: *"There is a teacher
   for that – about the body. It's set up and turned on in the control panel –
   children should do that together with a grown-up."* The one asking may well
   be a grown-up, so it never says "ask a grown-up" ([words.md](words.md)).
2. **Installed but not loaded** – it asks the device: `ovos.teacher.load`
   `{"teacher_id", "skill_id", "package"}`. A device that loads teachers when
   they are first needed (Emkay) answers `ovos.teacher.load.response`
   `{"status": "loading"}` right away and loads it. The pipeline says the first
   answer takes a while – *"One moment – I'm getting the teacher ready: maths.
   The first time takes a little while."* – and when the teacher announces
   itself, the question is asked again (`recognizer_loop:utterance`), so nobody
   has to say it twice.
3. **Loaded but turned off** – a loaded teacher answers `{"status": "loaded"}`
   itself (`TeacherSkill`); it hasn't announced, so it is turned off, and the
   pipeline says it's turned on in the control panel.
4. **Not installed** – it offers it and listens: *"I have a teacher for that –
   astronomy – but it isn't fetched yet. Shall I fetch it?"* On yes it installs
   the package the OVOS way, `ovos.pip.install {"packages": [package]}`, says it
   takes a little while, and the question is asked again when the teacher has
   announced itself. If the install fails (`ovos.pip.install.failed`, or nothing
   in four minutes) it says so, and that the internet may be missing. No, or
   anything else, drops the offer.
5. **Local only** – before offering, it asks `ovos.local_only.status` (the same
   as ovos-skill-guardian and ovos-PHAL-plugin-netpolicy). If the device is
   local only, the offer says the teacher has to be fetched from the internet
   and asks to go online for a moment. On yes: `ovos.local_only
   {"enabled": false}`, the install, and `{"enabled": true}` again afterwards –
   *"Now I'm local only again."* If it can't go online, it says so.

A device where nothing answers `ovos.teacher.load` or `ovos.local_only.status`
(within `wait_reply`, 1 s) is treated as having neither: the teacher is offered.

## After another skill's answer

When common query answers a question with another skill – Wikipedia, Wikidata
– and the question is on a teacher's topic, the pipeline offers that teacher
when the answer is done (`ovos.intent.matched` with `question:action…` –
`action…` in newer ovos-core – then
`ovos.utterance.handled`):

- **Here**: *"Would you like the teacher – AI – to explain it more deeply and
  show it on the board?"* Yes sends it an `explain` request on that topic.
- **Installed, not loaded**: the same question. Yes loads it (*"One moment
  …"*) and it explains.
- **Not installed**: *"There's a teacher who can explain it more deeply and
  show it on the board – AI. It isn't fetched yet. Shall I fetch it?"* (local
  only: it asks to go online). Yes fetches it, and it explains.

To tell "installed" from "not installed" without loading anything, the
pipeline asks `ovos.teacher.load` with `"check": true`: a device that puts
teachers off answers `{"status": "installed"}` and loads nothing.

So it doesn't nag:

- only after a common query answer, and never after a teacher's own (it offers
  practice itself)
- at most once per teacher and topic a day (`SUGGEST_AGAIN`), and never while
  another offer is open
- a guarded teacher only when it is here and turned on
- a topic phrase of at least four letters (`MIN_SUGGEST_TOPIC`): "what is
  healthy food" doesn't bring the cooking teacher in on "food"
- golden questions both ways in `tests/test_catalog.py`

Turned off on teacher-core's own page in the control panel (**Teachers**, under
Learning), or with `"suggest": false` in the pipeline's config.

## Settings

In the pipeline's config (`intents.ovos-teacher-pipeline`). teacher-core's own
control-panel page, **Teachers** (`ovos_teacher_core/controlpanel.json`),
saves `suggest` and `catalog` there and sends `ovos.teacher.pipeline.config`,
so they are in use at once. The panel finds the page because teacher-core
brings a pipeline plugin (ovos-control-panel 0.0.1a111 or later); the
shared blocks for a teacher's own page are in `controlpanel.shared.json`.

| Key | Default | |
|---|---|---|
| `catalog` | `true` | use the catalogue |
| `wait_reply` | `1.0` | seconds the device has to answer `ovos.teacher.load` and `ovos.local_only.status` |
| `suggest` | `true` | offer a teacher after another skill answered a question on its topic |

## The texts

`catalog_*` in `teacher.json`, in all 14 languages: `catalog_guarded`,
`catalog_loading`, `catalog_off`, `catalog_offer`, `catalog_offer_offline`,
`catalog_declined`, `catalog_cant_go_online`, `catalog_fetching`,
`catalog_fetch_failed`, `catalog_offline_again`, `catalog_suggest`, `catalog_suggest_fetch`, `catalog_suggest_fetch_offline`. `{subject}` is the subject's
first name in `subject.voc`, always after a dash so it fits "maths" as well as
"about the body".
