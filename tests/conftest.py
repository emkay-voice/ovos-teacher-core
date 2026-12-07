import sys
from os.path import dirname, join

ROOT = dirname(dirname(__file__))
sys.path.insert(0, ROOT)  # so tests can import examples.capitals
EXAMPLE = join(ROOT, "examples", "capitals")
