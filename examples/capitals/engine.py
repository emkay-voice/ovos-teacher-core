"""The capitals engine: "What is the capital of Norway?"

It knows countries and capitals only by id ("norway", "oslo"); the teacher's
locale names them in each language (country_norway.dialog, oslo.voc).
"""
from ovos_teacher_core.engine import TEXT, Engine, Param, Problem, Step

CAPITALS = {
    "denmark": "copenhagen", "norway": "oslo", "sweden": "stockholm",
    "finland": "helsinki", "iceland": "reykjavik",
    "germany": "berlin", "france": "paris", "spain": "madrid", "italy": "rome",
    "poland": "warsaw", "netherlands": "amsterdam", "united_kingdom": "london",
}
NEIGHBOURS = {"denmark": "sweden", "sweden": "norway", "norway": "denmark",
              "finland": "sweden", "germany": "france", "france": "spain"}


class Capitals(Engine):
    id = "capitals"
    grade_from, grade_to = "g3", "g6"
    params = [Param("countries", "list", choices=list(CAPITALS))]
    levels = []  # from curriculum/levels/capitals.yaml

    def make(self, params, rng):
        country = rng.choice(params["countries"])
        capital = CAPITALS[country]
        p = Problem(question="capital", data={"country": country, "capital": capital},
                    answer=capital, kind=TEXT, display=f"{country}: ?",
                    steps=[Step("capital_is", {"country": country, "capital": capital})],
                    hints=[Step("hint_capital_letter", {"capital": capital})])
        if country in NEIGHBOURS:
            p.add_mistake(CAPITALS[NEIGHBOURS[country]], "neighbours_capital")
        return p
