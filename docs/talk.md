# A talk – where nobody is right or wrong

Some teachers go through a topic as a *talk*, not a lesson. The rights
teacher, the brain teacher and the body teacher do this. A talk has a few
calm sentences and some small "what would you do?" or "what do you think?"
questions. The teacher explains kindly whatever the child chose, and only
"topic talked about" is kept. Nothing is ever right or wrong, and there are
no levels.

```python
from ovos_teacher_core.lesson import Talk

def covered(learner, topic):          # the talk went all the way through
    learner.setdefault("teachers", {}).setdefault(self.teacher_id, {})[topic] = {"covered_at": int(time.time())}
    self.progress.save()

self.run(Talk(self._teacher(), learner, "secrets", covered=covered,
              questions=my_questions, sources=my_sources.get))
```

## What is said

1. `talk_start` ("Let's talk about {topic}, {name}.").
2. The topic's lines, `talk_<topic>_1`, `talk_<topic>_2` …, for as long as
   they exist.
3. `questions_intro`, then each question in a shuffled order (`q_<question>`).
   The teacher then says `chose_right`, `chose_other` or `chose_unsure`,
   whatever the child chose, followed by the explanation (the problem's
   steps, `step_<key>`).
4. The closing lines, `close_<topic>_1` …, then the sources once
   (`talk_sources`), then `talk_bye`.

teacher-core has kind default texts for `talk_start`, `questions_intro`,
`next_question`, `chose_*`, `talk_sources` and `talk_bye` in all 14
languages. A teacher can use its own.

`questions` are the problems to ask, usually `CHOICE` problems. By default
the talk asks **every question of the topic once**, shuffled: when the engine
has `problem(item, rng)` and its level lists the items in one list param
(`questions: [...]`, `situations: [...]`), one problem per item; otherwise
one problem from each level. Pass `questions=` to choose them yourself.

## Fields every text can use

A text may need something the engine doesn't know – the country's emergency
number in "for a big burn, call {emergency}". Give it to the talk once:

```python
from ovos_teacher_core.speech import Said
Talk(teacher, learner, "burns", fill={"emergency": Said.number("112")})
```

Every text of the talk – its lines, questions and explanations – can use
`{emergency}`. A `Said` is said one way and written another:
`Said.number("112")` is said "1 1 2" and shown "112". Tell `check_dialogs`
about the fields with `check_dialogs(engines, locale, langs,
fields=["emergency"])`, so the engines need no placeholders.

## How a choice is heard (`TalkReader`)

- The child's own words come first. "nej" can be a choice ("no, it's nobody's
  fault"), not a "no".
- A choice is heard by the teacher's `opt_<choice>.voc`, or by the choice's
  own word. The longest phrase wins.
- "The first one", "the second one" and "the third one" pick by place
  (`choice_first/second/third.voc`).
- Only "stop" and "I need a break" come before the choices. "I need a break"
  only wins if its phrase is longer than the choice's, so "a little break
  where you move" is a choice.

## What is kept

Nothing the child says or chooses is kept. `covered(learner, topic)` is
called only when the talk went all the way through, and the teacher decides
what, if anything, is kept. A talk that is stopped half way, paused, or ended
by the safety layer is never counted.

Calm mode works as in a lesson: the plan is said first ("First: I tell you
about sleep. Then: 3 questions. Then we are done."), the screen shows Talk ·
Questions · Done, and the talk says how many are left. "I need a break"
works too.

## Sources and a note on the board

- `sources(key)` returns `[{"name", "title", "url", "checked"}]` for a line.
  The board then shows the source small under the line while it is said
  ("Source: sundhed.dk"). `snapshot["source"]` holds the list and
  `snapshot["source_label"]` holds the text. Any session can do the same with
  `self.say_sourced(key, data, sources)`.
- `self.board.note = "Not reviewed yet"` sets a line that stays on the screen.
  It is drawn small at the top, it doesn't take one of the lines, and it is
  kept when the board is cleared.

## A plan with your own steps

`self.plan([("talk", {"topic": …}), ("questions", {"count": 3})])` makes the
calm plan from any steps. It uses `calm_step_<key>` and `calm_label_<key>`,
from the teacher's own locale or from teacher-core's.
