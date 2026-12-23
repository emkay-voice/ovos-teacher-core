import atexit
import os
import shutil
import sys
import tempfile
from os.path import dirname, join

# keep the tests' skill settings and learners out of the user's own folders
# (~/.config/mycroft/skills/…), and leave nothing behind
_TMP = tempfile.mkdtemp(prefix="teacher-core-tests-")
os.environ["XDG_CONFIG_HOME"] = join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = join(_TMP, "data")
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

ROOT = dirname(dirname(__file__))
sys.path.insert(0, ROOT)  # so tests can import examples.capitals
EXAMPLE = join(ROOT, "examples", "capitals")

#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
EMKAY_LANGS = ["ca-ES", "da-DK", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
               "pt-BR", "pt-PT", "sv-SE"]
