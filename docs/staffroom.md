# The staff room – one overview of a child across all teachers

Emkay has more than one teacher: maths, reading, languages and programming.
A parent shouldn't have to look in four places to see how a child is doing.
The staff room (*lærerværelset*) is one overview per learner with a section
from each teacher. It shows what the child has practised, how far they have
come, what is due for review and the mistakes that keep coming back. Any
teacher's control-panel page can download it as a PDF ("All teachers as
PDF").

Learners are the same everywhere. "It's Sofie now" in one teacher means the
same Sofie in all of them, because every teacher shares the progress file
(`learners.json`).

## How a teacher takes part

**A teacher built on `TeacherSkill`** needs to do nothing. After each lesson,
and when the skill starts, it leaves its section in the shared file
(`publish_sections`). The section is made from the teacher's own words:

- `subject` gives the title.
- `topic_<engine>` gives the topic names.
- `goal_<id>` gives the goals.
- `mistake_name_<id>` gives a short name for a mistake. Mistakes made three
  times or more are listed under "Keeps coming back", but only if they have
  this name.

To show something of its own, a teacher overrides `section(learner)` and
returns the format below.

**A teacher that is not an OVOS skill**, such as Code Teacher in Emkay Blocks
and Emkay Code, sends its section on the bus:

```js
bus.emit("ovos.teacher.progress", {
  learner: "Sofie",
  section: {teacher: "code", title: "Programmering", /* … the format below … */}
});
```

Every teacher skill on the device listens for this message and stores the
section in the shared file. A learner the teachers don't know yet is added
with the section's `grade`.

## The format

A section is plain JSON, already in words. The staff room just shows it,
so it doesn't need to know the teacher. Every field except `teacher` and
`title` can be left out.

```json
{
  "teacher": "code",                  // the teacher's id
  "title": "Programmering",           // the heading in the staff room
  "made": 1765000000,                 // when it was written (unix time)
  "grade": "g3",                      // the learner's grade, as in grades.py
  "mastered": 2, "tried": 14, "pct": 79,
  "strong": ["Løkker"],               // topic titles
  "weak": [],
  "due": [],                          // due for review
  "this_week": ["Løkker"],
  "topics": [
    {"title": "Løkker", "step": 2, "steps": 4, "tried": 14, "pct": 79,
     "due": false, "full": false,     // full: every step mastered (a green bar)
     "last_seen": 1765000000}
  ],
  "goals": [{"title": "Gentage noget med en løkke", "state": "begun"}],  // done | begun | not_yet
  "mistakes": [{"title": "Glemt at lukke løkken", "topic": "Løkker", "count": 3}]
}
```

A section that isn't about steps and exercises can say how it wants to be
shown – the dance teacher's, for one:

```json
{
  "boxes": [{"value": 3, "label": "dances danced"},     // its own boxes (up to three),
            {"value": "84 bpm", "label": "fastest waltz"}],  // or [] for none
  "step_label": "Tempo",                                 // the step column's heading
  "tried_label": "Danced",                               // the count column's heading
  "topics": [{"title": "The waltz", "note": "leader · 84 of 90 bpm",   // small under the title
              "step": 4, "steps": 5, "tried": 3}]
}
```

Without `boxes` the three boxes are steps mastered, exercises and share
right – and with no `pct` there is no "right" box rather than a "–".

The sections are stored under the learner in `learners.json`, in
`"sections": {"code": {…}, "math": {…}}`, next to each teacher's own
progress data. It is all plain JSON, so My Emkay can sync it later. The format
leaves room for more, such as an overview for a school teacher or a whole
class, but none of that is built.

## Several teachers, one file

Each teacher opens the file with `Progress(path, owner=teacher_id)`. Saving
first reads what the other teachers have written since, then writes only its
own part, plus any sections it was handed on the bus. That way no teacher
undoes another's work. The learner dicts a lesson holds stay the same objects.
