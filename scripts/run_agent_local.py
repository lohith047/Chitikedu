"""Run the recipe agent locally against a transcript.

Usage:
  python scripts/run_agent_local.py samples/sample_segments.json
  python scripts/run_agent_local.py path/to/transcribe-output.json --dish "Gajar ka halwa"

Accepts either a list of {start, end, text} segments or a raw Amazon
Transcribe output JSON. Needs AWS credentials with Bedrock access.
"""

import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend" / "src" / "agent"))

from recipe_agent import build_agent, structure_recipe  # noqa: E402
from transcript import segments_from_transcribe  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("transcript")
p.add_argument("--dish")
p.add_argument("--cook")
p.add_argument("--model")
p.add_argument("--region", default="ap-southeast-2")
a = p.parse_args()

doc = json.loads(pathlib.Path(a.transcript).read_text(encoding="utf-8"))
segments = segments_from_transcribe(doc) if isinstance(doc, dict) else doc

t = time.time()
recipe = structure_recipe(
    segments, dish_hint=a.dish, cook_name=a.cook, agent=build_agent(a.model, a.region)
)
print(json.dumps(recipe.model_dump(), indent=2, ensure_ascii=False))
print(f"\n# {len(recipe.steps)} steps, {len(recipe.questions_for_cook)} questions, {time.time() - t:.1f}s",
      file=sys.stderr)
