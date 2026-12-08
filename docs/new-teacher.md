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
`g10`). For each thing, ask: *what would one problem be, and how do you work it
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

## 4. The texts, as OpenVoiceOS resource files

In `locale/<lang>/` (for example `en-US`, `da-DK`):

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
  you; override `quick_answer(utterance)` to change it. Parents can switch it
  off ("Answer questions").
- `write_value(value, field, lang)` – how a value is written on the board
  (`47`, `−6`, `3x + 4 = 19`). Return `None` to write it as it is.
- `draw_board(board)` – draw the board your own way, as an SVG picture. The
  board carries the problem's `drawing` data and how far the working has come
  (`step`, `ask_step`, `solving`), so the working can be drawn the way it is
  written by hand – the maths teacher sets sums out in columns with the carry
  above. By default teacher-core writes the lines in Emkay's colours.

## 6. The control-panel page

Write `controlpanel.teacher.json` with `{"type": "teacher-core"}` where the
shared blocks go, then:

```
python -m ovos_teacher_core.controlpanel .
```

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

## 8. Data with another licence

Word lists, sentences or questions under CC BY or CC BY-SA never go in the
code. See [DATA.md](DATA.md).
