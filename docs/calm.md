# Calm mode

Some children need the teachers to be calmer and more predictable than
others. That includes children with autism or ADHD, many children without
any diagnosis, and a tired child at the end of the day. Every teacher has a
calm mode, and a parent turns it on per learner in the control panel with
the "Calm mode" button on the learner's row.

## What it changes

- **Short sentences, one thing at a time.** Where teacher-core has a calm
  version of a line (`calm_<key>.dialog`), that one is used. "Right. 12."
  replaces "Good thinking – 12!".
- **The same words each time.** It always uses the first way of saying a
  line, with no variation. Praise is quiet and short.
- **A predictable rhythm.** Every lesson starts the same way: "First: I show
  you one. Then: we do one together. Then: you do 6. Then we are done." It
  then says how many are left ("3 left.").
- **A warning before it ends.** "Two more. Then we stop." and "Last one. Then
  we stop."
- **The steps on the screen.** The board shows a small row: Look · Together ·
  You · Done. The current step is lit up, and the finished ones are ticked off.
- **More time to answer.** It waits half as long again as `answer_seconds`,
  on top of the patient listening.
- **No surprise sounds.** teacher-core plays none, and a teacher with sounds
  of its own should leave them out when `session.calm` is on.
- **The same face every time.** Only `happy` for a right answer and a
  finished lesson, held shorter, and no surprised face (docs/faces.md).

## A break, for everyone

"I need a break" ("jeg har brug for en pause", `pause.voc`) always works, in
calm mode or not. The lesson says "Okay. We take a break. Say 'ready' when
you want to go on." and waits quietly. Whatever the child says next resumes
the lesson, and the question is asked again. "Stop" still stops the lesson,
and a very long, quiet break ends it kindly.

## How it is stored

The setting is plain: `"calm": true` on the learner in `learners.json`, with
no label, no reason and no diagnosis. It is only ever shown as "Calm mode",
in the control panel and in the staff room PDF.

## For a teacher

There is nothing to do, because the shared lesson flow and dialogs do it.
A teacher can add calm versions of its own lines as
`calm_<key>.dialog`, for example a calm `calm_intro_<engine>`.
`Renderer.calm` and `Session.calm` say whether calm mode is on.

Answers outside a lesson (docs/answers.md) are calm too: the renderer from
`self._teacher()` is calm when the device's current learner has calm mode,
without asking who it is.

A teacher that draws its own boards (`draw_board`) can draw `board["plan"]`
too: `{"steps": [...], "at": i}`.
