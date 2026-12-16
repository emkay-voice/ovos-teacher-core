# The face

A learner watching the face while a teacher teaches should see it react:
pleased when they get it, thinking along when they're stuck. teacher-core
does that once, so every teacher has it.

It is one bus message, `ovos.face.expression` with `{"name": "proud",
"seconds": 3}`. [ovos-gui-web](https://github.com/emkay-voice/ovos-gui-web)
draws it, and a name it doesn't draw yet falls back along the
[expressions sheet](https://github.com/emkay-voice/design/tree/main/faces).
An OVOS without a screen, or with a GUI that doesn't know the message, does
nothing – so it is safe anywhere.

## The moments

| Moment | Face |
|---|---|
| a right answer | `happy` |
| a run of right answers, a lesson finished | `proud` |
| nearly right (`Verdict.NEARLY`) | `almost` |
| a wrong answer | `pondering` – thinking along. Never `sad` at an answer |
| a hint | `look-up` |
| "I don't know", explaining it | none – the normal face |
| a break ("I need a break") | `sleepy`, then the normal face again |
| a quiz started | `surprised`, short |

The face comes right after the line it belongs to and lasts a few seconds.
Most lines have none: it is for the moments, not the whole lesson.

## A teacher's own

A teacher changes or adds faces with `FACES` on its skill, and `None` turns
a moment's face off:

```python
class CookingTeacherSkill(TeacherSkill):
    FACES = {"right": ("loving", 3)}
```

In its own session code it marks a line with `self.face("surprised", 2)` (a
black hole), or `self.moment("right")` for one of the moments above. Outside
a lesson, the skill has `self.face("proud", 3)`.

## Calm mode, safety and turning them off

- **Calm mode**: the same face for the same thing every time – `happy` for a
  right answer, a run and a finished lesson, the normal face for everything
  else – held shorter. A teacher's own faces don't change that.
- **The safety layer** never shows one. When a learner says something
  worrying, the face stays calm and neutral.
- **Off per learner**: the "Face expressions" button on the learner's row in
  the control panel, next to "Calm mode", for someone who finds them
  distracting. It is kept as `"no_faces": true` in `learners.json`.
