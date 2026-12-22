# The teacher pipeline

With more and more teachers – maths, reading, language, AI, copyright, code,
religion, rights, brain, body, music, dance – they all want the same
sentences. When every teacher registered its own "teach me {topic}",
Padatious more or less picked one at random, and "school time" or "shall we do
some exercises" had no owner at all.

So teacher-core has a **pipeline plugin**, `ovos-teacher-pipeline`, that sits
before Padatious and decides which teacher gets a learning request.

## Turning it on

It comes with `ovos-teacher-core` (the `opm.pipeline` entry point). Put it in
`intents.pipeline` in `mycroft.conf`:

```json
"intents": {
  "pipeline": [
    "ovos-converse-pipeline-plugin",
    "ovos-teacher-pipeline-high",
    "ovos-padatious-pipeline-plugin-high",
    "…",
    "ovos-teacher-pipeline-medium",
    "ovos-padatious-pipeline-plugin-medium",
    "…",
    "ovos-padatious-pipeline-plugin-low",
    "ovos-teacher-pipeline-low",
    "ovos-fallback-pipeline-plugin-low"
  ]
}
```

When it is there, `TeacherSkill` does not register its own `lesson`,
`explain`, `quick` and `quiz` intents – nothing competes. Without it,
everything works as before, so a teacher still works on a plain OVOS device.
Homework help, "what is a denominator?", progress, the demo and "it's Sofie's
turn" stay the teacher's own intents.

## The teachers tell what they teach

The pipeline knows nothing about subjects. Every teacher announces itself when
it starts, and again when the pipeline asks (`ovos.teacher.pipeline.ping`):

```
ovos.teacher.announce  {"teacher_id": "math", "skill_id": "ovos-skill-math-teacher.emkay-voice",
                        "langs": {"da-DK": {"subject": ["matematik", "matte", "regning"],
                                            "topics": {"fractions": ["brøker", "brøk"], …}}},
                        "grades": {"fractions": ["g3", "g7"], …}}
```

It comes from the teacher's locale – nothing new to write except one file:

- `subject.voc` – the names of the subject, the first is the one said
  ("matematik", "matte", "regning"). **New** – every teacher should have one.
- `topic_<engine>.voc` – the topics, as before.
- `group_<name>.voc` – topic groups, as before.

A teacher that goes (`shutdown`) says `ovos.teacher.gone`.

## One shared way of asking

The ways of asking are teacher-core's own, in every language:
`ovos_teacher_core/locale/<lang>/pipeline.json`. As many phrasings as we could
think of, written as templates – `(a|b)` is one of them, `[x]` is optional:

`remind` holds the ways to ask for a review that are first of all something else: "remind me about …" is
a reminder, and "repeat …" is the parrot's. They only reach a teacher when the topic is all there is –
"remind me about fractions", but not "remind me about the bins at seven".

| Kind | Examples |
|---|---|
| `lesson` | "teach me fractions", "can you teach me about fractions", "I want to learn fractions", "let's have a lesson on fractions" |
| `explain` | "explain fractions to me again", "how do fractions work", "I don't understand fractions" |
| `quick` | "shall we do some fractions exercises", "let's practise fractions", "give me 10 fractions problems", "test me on fractions" |
| `quiz` | "let's have a quiz on capitals", "who is best at times tables" (several learners against each other) |
| `review` | "let's revise the times tables", "brush up on fractions" |
| `school` | "school time", "teach me something", "what shall we learn today", "I'm bored, teach me something" – no topic |

`words` are single words for each kind ("practise", "quiz") and `polite` the
words taken off either end ("please", "hey Emkay"). `examples` are the
sentences a store shows (see below).

## Who gets it

- **high** – the whole sentence is a way of asking, and the topic is one a
  teacher has. **The longest topic phrase wins**: "teach me the times tables"
  goes to maths, "teach me to spell" to reading. A **subject alone** ("teach
  me maths") goes to that teacher, which picks the topic itself – a review
  that is due first, else the topic in the learner's grade practised least.
- **medium** – a learning word and a topic anywhere in the sentence: "I'd like
  some fractions to practise".
- **low** – the whole sentence is a way of asking, but nobody teaches the
  topic ("teach me to juggle"): a teacher says so and names what can be
  learned instead.
- **A teacher that isn't here** – at high, when a teacher in teacher-core's
  catalogue that hasn't announced itself knows the topic better, the pipeline
  loads it, offers to fetch it, or says where it's turned on, and asks the
  question again when the teacher is ready. See [catalog.md](catalog.md).
- **Two teachers equally good** ("teach me tables" – maths, or the reading
  teacher's tables?): the first asks "Do you mean maths or Danish?" and hands it
  to the one chosen.

The match is a bus message to the teacher – `ovos.teacher.<id>.request` with
`{"mode", "topic", "utterance", "count", …}` – and `TeacherSkill` handles it,
so a teacher's own code doesn't change.

## A teacher with its own way

The request goes through the teacher's handlers – `handle_lesson`,
`handle_explain`, `handle_quick`, `handle_quiz` – so a teacher that has its
own (a talk instead of a lesson, a parent's switch in front) gets it the same
way as before. A review and its part of school time go through its own
`handle_lesson` too, with no topic, so it picks one itself.

Two hooks for a teacher behind a parent's switch or level:

- `pipeline_open()` – `False` while the teacher takes no requests. It then
  tells the pipeline it is gone, and takes nothing it is sent. Call
  `self.announce()` when the switch changes.
- `announced_engines()` – the topics the pipeline may send it; only those
  turned on.

## School time

"School time" goes to the first teacher with every teacher's id. It makes a
plan from what is due for review across the staff room – the teachers with the
most reviews due first – and asks: "School time, Sofie! Today: maths and then
reading. Shall we start?" Each teacher teaches its part and hands over to the
next (`plan` and `step` in the request); "stop" ends the day.

## Examples for skill.json

The examples a store shows should say what actually works, so teacher-core
writes them from the shared phrases and the teacher's subject and topics:

```
python -m ovos_teacher_core.examples ../ovos-skill-math-teacher --topics fractions,times_tables --dry-run
python -m ovos_teacher_core.examples ../ovos-skill-math-teacher --topics fractions,times_tables
```

For every `locale/<lang>/skill.json`: "Teach me maths.", "Can you teach me
fractions?", "Shall we do some times tables exercises?", "School time!" … and
after them the skill's own examples that are not learning requests ("It's
Sofie's turn", "How am I doing in maths?").

## A new language

Copy `locale/en-US/pipeline.json`, write the ways a child in that language
asks – not a translation, the way they really say it – and run the tests:
`tests/test_pipeline.py` checks that every kind is there and that the store
examples are understood.
