# <img src='icon.png' card_color='#1E2735' width='50' height='50' style='vertical-align:bottom'/> ovos-teacher-core

> **Concept** – an idea being tried out: built, but not yet used day to day.
> It may change a lot, or be dropped. Not in the Emkay store yet.

A shared library for [OpenVoiceOS](https://openvoiceos.org) teacher skills.
It holds everything a teacher needs that is not the school subject itself:

- **engines** – a small contract for anything that makes problems: levels as
  named presets, a deterministic `generate(level, seed)`, worked steps,
  hints, typical mistakes, and checking an answer (right / wrong / nearly);
- **lessons** – *I show you, we do one together, you practise*, plus quick
  practice, homework help and a quiz for several children taking turns;
- **adaptive levels** – placement, moving up and down, mastery and review
  after 1, 3, 7 and 21 days, spotting patterns in mistakes;
- **learners** – local profiles and switching learner ("it's Sofie now");
- **curriculum** – one shared international grade ladder by age, from
  pre-school to grade 10, and curriculum maps in YAML;
- **shared dialogs** for praise, correction and hints (en, da, sv, no) and a
  shared control-panel page;
- **test helpers** that check engines over many seeds and check curriculum maps.

Nothing in it knows a school subject or a language. A new teacher is
**engines plus content**. The first teacher built on it is the
[maths teacher](https://github.com/emkay-voice/ovos-skill-math-teacher).
Teachers for Danish, English and other languages, geography and science
quizzes will follow.

It is made for [Emkay](https://github.com/emkay-voice/emkay), OpenVoiceOS in
the browser, and works on any OpenVoiceOS. It is light, pure Python, so it
also runs in Emkay Light.

**Status:** being built. Planned work is tracked in the issues.

## Languages

The shared dialogs (praise, correction, hints, switching learner) come in
every Emkay language – English and Danish first, the rest machine translated.
A teacher's own texts live in the teacher.

## Data and licences

The code is Apache-2.0. Data under other licences (for example CC BY or
CC BY-SA, such as Tatoeba sentences, Universal Dependencies treebanks or
Open Trivia DB questions) is never put into this code. It lives in separate
data files or packages, each with its own licence and credits.

## Category
**Education**

## Tags
#education #teacher #learning #kids

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
