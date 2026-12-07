# Data and licences

> The code is Apache-2.0. Data under another licence never goes into it.

Teachers will want real material: example sentences for a language teacher,
words with their grammar for a Danish teacher, quiz questions for a science
quiz. Much of the good open material is licensed **CC BY** or **CC BY-SA** –
for example [Tatoeba](https://tatoeba.org) sentences, the
[Universal Dependencies](https://universaldependencies.org) treebanks and
[Open Trivia DB](https://opentdb.com) questions. Those licences ask for credit,
and CC BY-SA asks that changed versions are shared under the same licence. Mixed
into Apache code, that would be unclear for everyone who uses the code.

## The rule

- **Never put such data in a teacher's code or in teacher-core** – not as a
  Python list, not as a file in the package.
- **Put it in a separate data package** (`ovos-teacher-data-<name>`) or
  separate data files, with:
  - its own `LICENSE` – the data's licence, unchanged,
  - a `CREDITS.md` – where it comes from, who made it, what was changed and how,
  - the licence and credit in its `pyproject.toml` and README.
- **The package tells teacher-core where it is**, through an entry point:

  ```toml
  [project.entry-points."ovos.teacher.data"]
  tatoeba-da = "ovos_teacher_data_tatoeba:DATA"
  ```

  ```python
  DATA = {"path": dirname(__file__) + "/data",
          "license": "CC BY 2.0 FR",
          "credit": "Sentences from Tatoeba (tatoeba.org)"}
  ```

- **A teacher finds it with** `ovos_teacher_core.data.get("tatoeba-da")` and
  works without it – saying so – when it is not installed.
- **The teacher's README** says which data packages it can use and links to them.

## What is fine in the code

- Facts nobody owns: capitals, multiplication tables, the order of the planets.
- Our own texts: everything we write ourselves, in our dialogs.
- Data that is public domain or CC0, with a line in the README saying where it is from.

When in doubt, keep it out of the code.
