"""A small example teacher: capitals of Europe, in English and Danish.

Copy this folder to start a new teacher; docs/new-teacher.md walks through it.
"""
from os.path import dirname

from ovos_teacher_core.skill import TeacherSkill

from .engine import CAPITALS, Capitals


class CapitalsTeacherSkill(TeacherSkill):
    teacher_id = "capitals"

    @property
    def curriculum_dir(self):
        return dirname(__file__) + "/curriculum"

    def make_engines(self):
        return [Capitals()]

    def say_value(self, value, field, lang):
        # ids become words in the language: "norway" -> "Norge"
        if field in ("country", "capital", "answer", "given") and isinstance(value, str):
            key = f"country_{value}" if value in CAPITALS else f"city_{value}"
            r = self._teacher(lang).renderer
            return r.line(key) if r.has(key) else value
        return None

    def parse_answer(self, utterance, problem, lang):
        # the capital whose name (in this language) is in what was said
        for capital in CAPITALS.values():
            if self.voc_match(utterance, f"city_{capital}", lang=lang):
                return capital
        return utterance.strip() or None

    def concept(self, utterance):
        # "what is a capital?": explained, with an example from the engine
        if self.voc_match(utterance or "", "concept_capital", lang=self.lang):
            return "capital", "capitals"
        return None
