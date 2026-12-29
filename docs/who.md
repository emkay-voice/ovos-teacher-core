# Is it really Emma?

> Saying you are Emma lets the teacher use her level. It changes nothing of hers.

On an Emkay everybody uses, anyone can say *"it's Emma now"* and answer her
questions with nonsense. The plan for who is who in a house is
[emkay#461](https://github.com/emkay-voice/emkay/issues/461). This is what the
teachers do.

## What the house says

The house writes three things in the **context** of every message it lets in, over
whatever the device wrote there itself:

| | |
|---|---|
| `auth_level` | how sure it is: 0 nobody has said, 2 somebody said a name, 3 and up it is confirmed |
| `user_id` | the person's id in this house, when there is one |
| `user_name` | the person's name, which is the learner's |

The names and the numbers are those of OVOS' proposal
[USER-ID-1](https://github.com/OpenVoiceOS/architecture/issues/53). It is only a
proposal, so they are read in one place: `vouched()` in `places.py`.

**No `auth_level` at all** means nobody has an opinion: a device with its own brain,
or a house without people. Then a lesson counts for whoever says they are learning,
as it always has.

## A lesson kept aside

Below level 3 the lesson is the same as always, at her level – but it is given to a
copy of her. What would have been written is kept beside the learners instead, and
the teacher says so at the end.

The next time she is known, the same teacher asks before the lesson: *"There is a
lesson from the kitchen: 14 of 20 right. Was that you?"*

- **Yes**: it is written now, dated when it was. If she has moved on to another
  level since, her level stays.
- **No**: it is gone.
- **No answer**: it waits, and she isn't asked again in that conversation.

It asks about the newest one only. After 30 days they are forgotten.

A teacher that keeps no answers (`TopicsProgress`) keeps none here either, only
which topics were gone through.

**"How am I doing in maths?"** is only answered when we know who is asking.

## For the house's page

Each teacher answers for its own part:

| Message | Data | Answer |
|---|---|---|
| `ovos.teacher.<id>.aside.list` | | `items`: `id`, `name`, `at`, `where`, `right`, `total` (0: only the topic is kept) |
| `ovos.teacher.<id>.aside.settle` | `id`, `counts` | `done` |
| `ovos.teacher.<id>.undo` | `name` | `done` – the last lesson that counted is out again. Only the last, and once |

One message is for all the teachers at once: `ovos.teacher.learner.forget` {`name`} takes away
**everything they keep about a learner, for good** – the levels, the lessons kept aside, the
staff room's part. The answer is `done`. Nothing asks "are you sure?" here: that is the page's.
A learner is known by the name, so two with the same name are one learner.

## For a teacher

Nothing, when the learner comes from `self._learner()` and what is learned is
written with `self.progress`. What a teacher keeps in files of its own – a list of
words, a dance – it writes itself: ask `self.sure_who()` first,
and take it away in `forget_learner(name)`.
