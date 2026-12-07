"""A teacher for tests: the capitals example, without OpenVoiceOS."""
import re
from os.path import join

from examples.capitals.engine import CAPITALS, Capitals
from ovos_teacher_core import curriculum
from ovos_teacher_core.lesson import Teacher
from ovos_teacher_core.progress import Progress
from ovos_teacher_core.speech import AnswerReader, Renderer, find_file, lang_dir

from conftest import EXAMPLE

LOCALE = join(EXAMPLE, "locale")


def make_teacher(tmp_path, lang="da-DK", seed=1, count=6):
    engine = Capitals()
    curriculum.load(join(EXAMPLE, "curriculum"), [engine])
    holder = {}

    def say_value(value, field, lang):
        if isinstance(value, str) and field in ("country", "capital", "answer", "given"):
            key = f"country_{value}" if value in CAPITALS else f"city_{value}"
            r = holder["r"]
            return r.line(key) if r.has(key) else value
        return None

    def parse(utterance, problem, lang):
        d = lang_dir(LOCALE, lang)
        for capital in CAPITALS.values():
            with open(find_file(d, f"city_{capital}.voc"), encoding="utf-8") as f:
                if any(re.search(rf"\b{re.escape(w.strip())}\b", utterance.lower()) for w in f if w.strip()):
                    return capital
        return utterance.strip() or None

    import random
    r = Renderer(lang, [LOCALE], say_value, random.Random(seed))
    holder["r"] = r
    return Teacher(id="capitals", engines={"capitals": engine}, renderer=r,
                   reader=AnswerReader(lang, parse, [LOCALE]),
                   progress=Progress(str(tmp_path / "learners.json")), practice_count=count)
