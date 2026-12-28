import sys
from pathlib import Path

SKILLS = Path(__file__).parents[1] / "skills"
sys.path[:0] = [str(SKILLS / "maintainer-loop/scripts"), str(SKILLS / "live-sandbox")]
