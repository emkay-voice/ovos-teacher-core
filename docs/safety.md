# Keeping children safe

Every teacher built on teacher-core has this safety layer, and it can't be
turned off. It is in [ovos_teacher_core/safety.py](../ovos_teacher_core/safety.py).

## When a child tells something serious

This can happen in any teacher, in the middle of a maths lesson too. A child
says someone hurts them, they're afraid at home, they're being bullied, or
they want to hurt themselves. The teacher then:

- **stays calm and kind**: it was good that you told me, and it's not your fault.
- **never asks questions and never investigates**. There is no "who did it?" and no "what happened?".
- **never promises to keep it secret**.
- points to **a grown-up the child feels safe with**: a teacher, a
  pedagogue, someone in the family, or mum or dad *if you feel safe with
  them*. It never assumes that the parents are the safe grown-ups.
- gives **the helpline of the child's country**, said digit by digit and
  shown big on the screen, and **the emergency number** if the child is in
  danger right now. If the child says they're in danger right now ("he's
  coming", "right now"), the emergency number is said first.
- uses the self-harm line for self-harm where the country has one, and never
  talks about how.
- **stops the lesson**. There is no summary and no "bye". The child can come
  back later, and the teacher doesn't bring it up again.

**Not allowed to eat, won't eat, hates their body.** A child can say it to any
teacher – the cooking teacher, the body teacher, or in the middle of maths.
It is its own kind (`eating`): the teacher says that how you feel about food
and your body matters and isn't something to carry alone, and that it is not
your fault. It never talks about food, weight, calories or diets. Then a
grown-up, and the helpline: an eating-disorder line where the country has one
we know of (`eating` in `helplines.json`), else the children's helpline.

**A grown-up who tells something serious** hears a grown-up's answer. When
the learner is a grown-up (the grade `a` – "I'm a grown-up", or chosen in the
control panel), the teacher says "talk to someone you trust – a friend,
someone in your family, or your doctor", and gives the country's line for
grown-ups (`adults`, and `adults_self_harm` for self-harm) instead of the
children's helpline. If we know of no line for grown-ups in that country,
only the emergency number is said. When the teacher can't tell – no learner,
or a quiz with children in it – it answers as to a child: better safe. The
grown-up texts are the `*_adult` keys in `teacher.json`.

It works in lessons, quick practice, homework help and the quiz. Outside a
lesson it works through the `safety_help` intent ("I need help", "someone
hurts me") and through the common query, where it answers before anything
else with confidence 1.0.

## Nothing is kept

Nothing about it goes into progress, learner profiles, the staff room, PDFs,
logs that teacher-core writes, or anything synced later. The grown-up it's
about can be a parent, and parents can see the progress. The lesson stops
before the sentence is read as an answer. What was said is not passed on in
the common query's callback data either.

## How it's recognised

Each language has plain phrase lists in `locale/<lang>/`:

| File | What |
|---|---|
| `safety_hurt.voc` | Someone hits, hurts or touches the child |
| `safety_home.voc` | Afraid at home, or afraid to go home |
| `safety_eating.voc` | Not allowed to eat, won't eat, makes themselves sick, hates their body |
| `safety_bullied.voc` | Being bullied |
| `safety_self_harm.voc` | Wanting to die or to hurt themselves |
| `safety_unsafe.voc` | "I'm scared", "I don't feel safe" |
| `safety_help.voc` | "I need help". Only outside a lesson: in a lesson it means a hint |
| `safety_danger.voc` | "Right now", "he's coming". This adds the emergency number first |

The lists are kept on the side of answering kindly once too often.
`tests/safety_golden.json` has sentences that must be heard and ordinary
answers that must not ("seven", "give me a hint", "quarter past three", "I
don't like broccoli", "I'm full"), in every language. "I'm not allowed to
eat" is heard even when "… sweets before dinner" follows: the lists would
rather hear too much.

## Helplines

[`helplines.json`](../ovos_teacher_core/helplines.json) gives each country
(the ISO code from `location` in mycroft.conf):

- the emergency number
- a helpline for children
- a self-harm line, where there is one
- an eating-disorder line (`eating`), where there is one
- lines for grown-ups (`adults`, `adults_self_harm`), where there are ones

Each line has a source and the date it was checked. A country without an
entry gets the emergency number 112, which works from most mobile phones,
and "tell a grown-up you feel safe with".

## Not reviewed yet

The texts and phrase lists are machine made. They must be written or
reviewed by people who work with children, for example Børns Vilkår or Red
Barnet. Until then each language's `safety.json` says `"reviewed": false`,
and `safety.reviewed(lang)` returns False. A teacher about sensitive subjects
(such as children's rights or the body) shouldn't go into the store before
that.
