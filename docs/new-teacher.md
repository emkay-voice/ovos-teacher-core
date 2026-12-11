# How to make a new teacher

A teacher is **engines plus content**. teacher-core does the teaching: the
lesson (*I show you, we do one together, you practise*), quick practice,
homework help, the quiz, moving up and down the levels, reviews, learners and
the shared words. A teacher brings the subject: what problems look like, how
they are worked out, and how they are said in each language.

[examples/capitals](../examples/capitals) is a whole, working teacher in a few
files. Copy it and change it; this page walks through it.

## 1. The idea first

Write down what a child should be able to do, grade by grade, on the shared
grade ladder (pre-school `p3`, `p4`, the year before grade 1 `k`, then `g1` to
`g10`, and `a` for adults – 17 and up, or anyone who says "I'm an adult"; an
engine can be for adults only with `grade_from = "a"`). For each thing, ask: *what would one problem be, and how do you work it
out?* That answer is an engine.

## 2. An engine per kind of problem

```python
class Capitals(Engine):
    id = "capitals"
    grade_from, grade_to = "g3", "g6"
    params = [Param("countries", "list", choices=list(CAPITALS))]

    def make(self, params, rng):
        country = rng.choice(params["countries"])
        p = Problem(question="capital", data={"country": country, "capital": CAPITALS[country]},
                    answer=CAPITALS[country], kind=TEXT,
                    steps=[Step("capital_is", {...})],
                    hints=[Step("hint_capital_letter", {...})])
        p.add_mistake(CAPITALS[NEIGHBOURS[country]], "neighbours_capital")
        return p
```

- **No words, no language.** An engine returns ids and numbers (`"norway"`,
  `47`, `[3, "x", "+", 4]`), never a sentence. The teacher's dialogs say them.
- **Knobs a teacher would use** (`params`): number range, digits, which
  countries – not "difficulty 7".
- **Use only `rng`** for chance, so the same seed gives the same problem.
- **Steps are the worked solution.** A step with `ask` / `ask_key` becomes a
  small question when it is done together.
- **Hints** go from a nudge to nearly the answer. A hint's key is a dialog name
  (`hint_…`, or `step_…` to reuse a step).
- **Typical mistakes** (`add_mistake`) let the teacher say *why* an answer is
  wrong. `nearly=True` makes it count as "nearly".
- Answers can be a number, a text, a choice or an order. Override `near()` for
  your own idea of "nearly", or `check()` if answers need more.

## 3. Levels and the curriculum map, in YAML

```yaml
# curriculum/levels/capitals.yaml – easy to hard, each with its grade
- id: nordic
  grade: g3
  params: {countries: [denmark, norway, sweden, finland, iceland]}
```

```yaml
# curriculum/map.yaml – grade -> goals -> levels
g5:
  - goal: european_capitals
    practise: [capitals/europe]
  - goal: find_on_a_map
    kind: practical            # or oral: can't be practised with problems
    activity: activity_map     # a dialog with an everyday task instead
```

The map is your own reading of the curricula; say so in the README.

**Without a screen.** An engine says how well it works by voice
(`voice_fit`: `VOICE`, `BOTH` or `SCREEN`). A level that can only be done with
the picture – reading the biggest slice of a pie chart, finishing half a
figure – gets `screen: true`:

```yaml
- id: biggest_slice
  grade: g3
  screen: true
  params: {forms: [biggest]}
```

When "Write on the screen" is off in the control panel (a device without a
screen), teacher-core leaves those levels out: a lesson goes to the nearest
level that works by voice and says so once, levelling up skips them, and a
topic with nothing left ("SCREEN" or every level marked) is not chosen and is
answered with "that needs a screen". `engine.usable_levels(screen)` and
`skill.can_teach(eid)` tell you what is left.

## 4. The texts, as OpenVoiceOS resource files

In `locale/<lang>/` (for example `en-US`, `da-DK`):

Write them for whoever is there – a child, a grown-up or a family – by
[words.md](words.md): talk to "you", say "learner" when you must, and
"child" only where it is true.

| File | What |
|---|---|
| `lesson.intent` | "teach me {topic}", "teach me capitals" … – also `explain.intent` ("explain {topic} to me again"), `quick.intent`, `quiz.intent`, `homework.intent`, `homework_help.intent` ("help me with my homework" – the teacher asks what the problem is), `concept.intent` ("what does {concept} mean"), `progress.intent` if you want them |
| `demo.intent` | "show me all the capitals examples", "show me examples of {topic}" – the demo. Always name your subject: "show me all the examples" alone would be heard by every teacher, and by any other skill with a demo |
| `intro_<engine>.dialog` | optional: what this is and how it is done, said before the first example |
| `group_<name>.voc`, `which_<name>.dialog` | optional: a word that covers several engines ("plus": in your head or in columns) and the question that asks which – with `topic_groups` in the skill |
| `topic_<engine>.voc` / `.dialog` | the words for the topic, and its name |
| `q_<question>.dialog` | the question, with `{fields}` from the problem's data |
| `step_<key>.dialog`, `ask_<ask_key>.dialog` | the worked steps, and their small questions |
| `hint_<…>.dialog`, `mistake_<…>.dialog` | the hints, and what to say about each typical mistake |
| `answer_<question>.dialog` | optional: how to say the answer ("x is 5") |
| `controlpanel.json` | the texts of your part of the control-panel page |

Everything said is also written on the screen while it is said – the board
(the problem at the top, the working under it). By default a line is written
as it is said, with values written by your `write_value`. Give a dialog a
written form of its own with `write_<key>.dialog` – `write_step_teen_ones.dialog`
can be just `{big_ones} + {small} = {ones}`.

Your dialogs come first, so you can override any shared one (`right`, `nearly`
…). Start with one or two languages; when the idea works, translate the rest –
the files are plain OpenVoiceOS files, so OVOS Localize handles them.

## 5. The skill

```python
class CapitalsTeacherSkill(TeacherSkill):
    teacher_id = "capitals"          # its name in the learners file

    def make_engines(self):
        return [Capitals()]

    def say_value(self, value, field, lang):   # "norway" -> "Norge"
        ...

    def parse_answer(self, utterance, problem, lang):   # "det er Oslo" -> "oslo"
        ...
```

- `say_value` decides how every value is said. Return `None` to say it as it is
  written.
- `parse_answer` turns what was heard into an answer the engine can check. The
  default understands numbers (digits and words) and otherwise passes the words on.
- `homework_problem(utterance)` – return `(engine_id, Problem)` to help with a
  problem the learner brings. The learner is first asked whether to work it out
  together – the steps as small questions, so they find the answer themselves –
  or be shown how.
- `concept(utterance)` – return `(concept, engine_id)` for a word the learner
  asks about ("what is a capital?"). teacher-core says `concept_<concept>.dialog`
  and offers an example from the engine at the learner's level. Homework help
  tries a problem first, then a word, and asks again if it is neither.
- Both also answer **questions asked of the whole assistant**, through OVOS'
  common query, beside Wikipedia and the calculator: a short answer (the
  `answer_<question>` dialog, else `qa_answer`, or the word's
  `concept_<name>`), then an offer to show how. teacher-core does this for
  you. Parents can switch it off ("Answer questions").
- `answer_question(utterance)` – the hook for **other** questions the teacher
  knows the answer to ("hvordan udtales squirrel?", "hvad hedder egern på
  engelsk?"). Return `None` to leave the question to other skills, or a dict:
  `answer` (what is said – it may mix languages, below), `conf` (0–1: high only
  when the teacher really knows; Wikipedia and the calculator answer the rest),
  and optionally `offer` – a dialog key asked as yes/no afterwards ("Skal jeg
  sætte det på din gloseliste?"), with `offer_data` – and whatever else
  `after_answer(data)` needs: that is called when the answer to the offer is
  yes. Keep the dict to plain JSON; it travels on the bus. By then "yes" is
  the newest sentence, so `data` also gets the question's `utterance_id`,
  `utterance` and `session_id` (when the message had them).

### Speaking more than one language

`self.say(text, lang=None)` speaks like `speak`, but a line may mix
languages. Each part is sent as its own `speak` message with `data.lang`, so
the TTS picks a voice for that language:

```python
from ovos_teacher_core.speech import in_lang

self.say(f"Hund hedder {in_lang('dog', 'en-US')} på engelsk.")   # da-DK, en-US, da-DK
self.say(["Hvad hedder", ("Hund", "de-DE"), "på dansk?"])         # parts as a list
```

The marks (`<lang=en-US>dog</lang>`) work in dialogs and values too: a
`say_value` can return `in_lang(word, target)`. The board shows the line
without them. Lessons say every line through `say`.

### Answers in another language, or written

In a lesson, `Session.ask(line, problem, answer_lang=…, answer_mode=…)`;
outside one, `self.ask(prompt, answer_lang=…, answer_mode=…)` (like
`get_response`):

- `answer_lang` – the answer is expected in another language than the
  teacher's. It is sent as `request_lang` for the next answer (OVOS-SESSION-1),
  so a listener that can hears it in that language.
- `answer_mode` – `"speech"` (the default), `"text"` (written: spelling,
  special letters) or `"either"`. A device with a keyboard can open its text
  field; others ignore it. The written answer comes back as an ordinary
  utterance.

Both go in the data of the last `speak` (the one with `expect_response`), in
the message context (so the listener's `mycroft.mic.listen` carries them),
and as an `ovos.teacher.expect_answer` event `{skill_id, request_lang,
answer_mode}` for a screen. Nothing is sent when the answer is spoken in the
teacher's own language.
- `REPLACES = ("ovos-skill-calculator.emkay-voice",)` – skills the teacher does
  the job of. They are switched off while the teacher runs (OVOS'
  `skillmanager.deactivate`) and on again when the setting `replace_skills`
  is turned off or the teacher goes, so "what is 47 times 23?" reaches the
  teacher. Add a `replace_skills` checkbox to your own control-panel form.
- `write_value(value, field, lang)` – how a value is written on the board
  (`47`, `−6`, `3x + 4 = 19`). Return `None` to write it as it is.
- `draw_board(board)` – draw the board your own way, as an SVG picture. The
  board carries the problem's `drawing` data and how far the working has come
  (`step`, `ask_step`, `solving`), so the working can be drawn the way it is
  written by hand – the maths teacher sets sums out in columns with the carry
  above. By default teacher-core writes the lines in Emkay's colours.

### Spelling a word

`ovos_teacher_core.spelling` spells with the letter names of the word's
language (`locale/<lang>/letter_names.json` – æ, ø, å, ß, é, ñ … included):

```python
from ovos_teacher_core import spelling

spelling.say("berry", "en-US")                       # "bee, ee, double ar, why"
spelling.say("dog", "en-US", voice_lang="da-DK")     # marked for the English voice
spelling.heard("ess oh el", "en-US")                 # "sol" – also "s, o, l" and typed "sol"
```

In a lesson, `self.spell(word, lang=None, slow=False)` says it, and the board
shows the word one box a letter; `slow` says one letter at a time, each lit
up as it is said. `spelling.heard` turns a child's spelling back into the
word, for `check()`. The letter names are machine made; `spelling.checked(lang)`
is false until someone who speaks the language has read them
(`"_checked": true` in the file).

### A live step: let the next sentence go to the assistant

Sometimes the best way to show something is on the assistant itself: the
child says something, the real pipeline handles it, and the lesson talks
about what happened. In a session:

```python
got = yield from self.live(self.r.pair("say_something"), until=["emkay.xray.turn"], timeout=30)
# got: {"event": "emkay.xray.turn", "data": {...}, "utterance": "what time is it"} – None after the timeout
```

The microphone opens, `converse` lets that sentence through to the pipeline,
and the lesson goes on when one of the `until` events comes (default
`ovos.utterance.handled`). "Stop" said then stops the lesson the usual way.

### The working after a right answer, and hints that know the answer

- `explain_after_right = True` on an engine (or `Problem(..., explain_after_right=True)`
  for one problem) says the steps after a right answer too – in a lesson, when
  doing one together, and in the quiz. "What is in common, and what is
  different" is worth hearing also when you knew it.
- On a choice problem, `Step("hint_not_it")` (or any hint with a `not_it`
  field) is filled with a wrong choice that isn't the one just said, nor one
  already taken away: "It isn't Easter."
- Or the engine makes its hints itself: `hint(problem, given, n)` returning a
  `Step` (or None), with `max_hints` saying how many it may give.

### One teacher.json per language

Everything a teacher *says* can live in one file per language,
`locale/<lang>/teacher.json` – `{"<dialog name>": ["line", "line"], …}` –
instead of one `.dialog` file per key. In Emkay every file is unpacked into
the browser at every start, and thousands of small files make that slow; the
maths teacher went from about 2,400 files per language to 285.

```
python -m ovos_teacher_core.pack <skill folder>            # moves every .dialog into teacher.json
python -m ovos_teacher_core.pack <skill folder> --dry-run  # only counts
python -m ovos_teacher_core.pack <skill folder> --keep some_dialog   # leaves that one as a file
```

`.voc`, `.intent`, `.value` and `.json` files stay normal OVOS files. The
skill's code doesn't change: the Renderer reads the JSON with the same random
choice between lines, and a key not in it is still looked for as a `.dialog`
file – so new dialogs can be added as files and packed later. `check_locale`
and `check_dialogs` read the JSON too. teacher-core's own texts are packed the
same way. OVOS Localize can translate the JSON.

### Small helpers

- An answer from `answer_question()` that names an `engine` offers a lesson in
  that topic ("Shall we practise public domain a bit?") and starts it on yes –
  no `after_answer` override needed. `"lesson": False` turns it off.
- `speech.found(utterance, {name: phrases})`, or `self.t.reader.found(utterance,
  ["opt_gratis", "opt_free"])`, finds every phrase of several vocs with where
  it was said; where they overlap the longest wins ("free of charge" is gratis,
  not free). For a multiple-choice `parse_answer`.
- `renderer.value("countries", "dk")` reads `locale/<lang>/countries.value`
  (`key,value` lines), with en-US for keys the language lacks.
- `grade_in()` hears school years said as ordinals – "første klasse", "fourth
  grade", "cuarto de la ESO" (`grade_ordinals.json`).

### Keeping only what was gone through

A teacher where what a child answers could say something about them (rights,
religion, the body, the brain) keeps only that a topic was gone through:

```python
from ovos_teacher_core.progress import TopicsProgress

def make_progress(self, path, owner):
    return TopicsProgress(path, owner=owner)
```

Within a session the levels move as usual, in memory only; the learners file
gets `{"<topic>": {"covered_at": …}}` and nothing else, and the staff room
lists it as "Gone through".

### Explaining at three levels, and your own commands in a lesson

Set `explain_levels = True` and give each concept `concept_<name>_simple`,
`_normal` and `_technical`: the explanation starts at the learner's grade,
and "explain it simpler" / "more technical" work everywhere, also in the
middle of a lesson. A teacher's own command in a lesson ("say it slower")
goes in `session_command(utterance)`. See [explain.md](explain.md).

### Topics without engines

A teacher that teaches its own way – the dance teacher's dances, the music
teacher's songs – needs no engines. Give its topics instead:

```python
from ovos_teacher_core.engine import Topic

def make_engines(self):
    return []

def make_topics(self):
    return [Topic("waltz", "g3", "a"), Topic("polka", "g1", "a")]

def handle_lesson(self, message):        # the teacher's own way of teaching a topic
    ...
```

The topics are announced to the pipeline, found by the catalogue, picked
for school time (`choose()` takes the one in the learner's grade gone
through longest ago) and named in "I can teach you …". What needs an engine
– quick practice, the quiz, the demo, the worked examples – does nothing or
goes to your `handle_lesson`. `teacher_id` may be a constant
(`teacher_id = learning.TEACHER_ID`); the catalogue follows it, and warns
about a folder with a `subject.voc` but no `teacher_id`.

### A teacher that mostly answers

If most people will only ask your teacher things ("what can I see in the
sky tonight?"), build the replies as `answer.Answer`s and return them from
`answer_question` too: said line by line with the board, the same from an
intent and common query, with a follow-up. Times, dates and durations are
said the language's way when you pass datetimes, dates and timedeltas;
`self.place()` is the device's place, or None. See [answers.md](answers.md).

### Named choices

A `CHOICE` problem with named choices ("does the pepper jump, do both jump,
or does nothing happen?" – `jumps_pepper`, `jumps_both`, `nothing`) needs
no `parse_answer` of its own: give each choice an `opt_<choice>.voc` with
the ways of saying it, and the plain `AnswerReader` hears it – the longest
phrase wins, then "the first / second / third one", then your
`parse_answer`. `testing.check_choices(engines, locale, langs)` finds a
choice without its voc.

### Keeping children safe

Every teacher has the safety layer, and it can't be turned off. When a child
tells something serious – someone hurts them, they're afraid at home,
bullied, or want to hurt themselves – the lesson stops, the teacher answers
calmly, points to a grown-up the child feels safe with and to the helpline,
and nothing about it is kept. Nothing to do for a new teacher; read
[safety.md](safety.md) before writing a teacher about sensitive subjects.

It is part of what an Emkay teacher is, so say it in the teacher's README
too: a section "Safe and calm" before "Settings",
pointing to [safety.md](safety.md) and [calm.md](calm.md) – the maths
teacher's README has one to copy.

### Calm mode, and a break

A parent can turn on calm mode per learner in the control panel. In calm
mode lines are short and the same each time, the lesson's plan is said first
and shown on the board, how many are left is said, and there is more time to
answer. "I need a break" works for everyone. Add `calm_<key>.dialog` for calm
versions of your own lines – see [calm.md](calm.md).

### A talk instead of a lesson

For topics where nobody is right or wrong – children's rights, the brain, the
body – use `Talk` instead of `Lesson`: lines, small questions explained kindly
whatever was chosen, and only "talked about" kept. See [talk.md](talk.md), also
for a source shown under a line, a note that stays on the board, and a calm
plan with your own steps. `self.t.reader.said(utterance, "pause", core=True)`
tells how long teacher-core's own phrase is in what was said, to weigh it
against your own answers.

### The staff room

Every teacher leaves a section about each learner in the shared progress file,
and any teacher's control panel can download all of them as one PDF: maths
next to reading next to programming. A `TeacherSkill` does it by itself; add
`mistake_name_<id>` dialogs to list the mistakes that keep coming back. The
format, and how a teacher that is no skill hands its section over, is in
[staffroom.md](staffroom.md).

### The teacher pipeline

"Teach me …", "shall we do some … exercises", "school time": with many
teachers, one pipeline plugin decides who gets them
([pipeline.md](pipeline.md)). A teacher gives it a `subject.voc` – the names
of its subject, the first the one said – beside its `topic_<engine>.voc`, and
nothing else. Make the store examples with
`python -m ovos_teacher_core.examples <skill> --topics a,b`.

## 6. The control-panel page

Write `controlpanel.teacher.json` with `{"type": "teacher-core"}` where the
shared blocks go, then:

```
python -m ovos_teacher_core.controlpanel .
```

Take only the shared parts that fit your teacher, by name – a dance teacher
has no exercises to count and no worked examples to demo:

```json
{"type": "teacher-core", "only": ["learners", "staffroom_all", "answer_questions"],
 "hints": {"answer_questions": "dance.answer_questions.hint"}}
```

or `"leave_out": ["demo", "demo_pause", "practice_count", "explain"]`. The
names: blocks `learners`, `actions`, `settings`; actions `report`,
`staffroom`, `calm`, `report_all`, `staffroom_all`, `demo`, `stop`; fields
`practice_count`, `explain`, `answer_seconds`, `answer_questions`,
`show_board`, `demo_pause`. `hints` gives a shared field a hint of your own
(a text key in your `controlpanel.json`); your own text for a shared key
always wins too.

## 7. Tests

```python
from ovos_teacher_core.testing import check_engine, check_dialogs, check_locale, check_curriculum

def test_engines():
    for e in ENGINES:
        assert check_engine(e) == []

def test_texts():
    assert check_dialogs(ENGINES, LOCALE, ["en-US", "da-DK"]) == []
    assert check_locale(LOCALE, ["en-US", "da-DK"]) == []

def test_curriculum():
    assert check_curriculum(CURRICULUM, ENGINES) == []
```

They generate every level over many seeds and check that the answers, mistakes
and dialogs fit together, in every language.

If an engine's levels live in your YAML (`levels = []` in the engine), give
`check_engine` the curriculum folder – `check_engine(e, curriculum=CURRICULUM)`
– so it loads them first, as the skill does in `initialize`. Without it the
engine has no levels yet.

## 8. Data with another licence

Word lists, sentences or questions under CC BY or CC BY-SA never go in the
code. See [DATA.md](DATA.md).
