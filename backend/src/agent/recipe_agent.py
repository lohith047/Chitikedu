"""Chitikedu recipe agent.

Turns a timestamped, code-switched transcript (Telugu, Hindi or Tamil mixed
with English) of a home cook explaining a dish into a recipe a beginner can
follow, while keeping the cook's own by-feel estimates ("andaaz"; estimates such as "konchem",
"chitikedu", "thoda sa") instead of inventing precise numbers.

Runs on AWS Lambda (see handler.py) and locally (scripts/run_agent_local.py).
"""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, Field
from strands import Agent
from strands.models import BedrockModel

DEFAULT_MODEL_ID = "global.anthropic.claude-opus-5-5"


# ---------------------------------------------------------------- schema ---


class Ingredient(BaseModel):
    name: str = Field(description="Ingredient name in English, e.g. 'ghee'.")
    local_name: str | None = Field(
        default=None, description="Name as the cook said it, e.g. 'bellam' or 'gajar', if different."
    )
    quantity_as_said: str | None = Field(
        default=None,
        description="Quantity exactly as the cook said it, e.g. 'konchem', 'oka gupedu', 'thoda sa', '1 kilo'.",
    )
    beginner_estimate: str | None = Field(
        default=None,
        description="A cautious beginner-friendly estimate ONLY if the cook's words or context support it, "
        "e.g. '~2 tbsp'. Leave null when there is no basis for a number.",
    )
    is_by_feel: bool = Field(
        description="True when the quantity is an estimate by feel ('konchem', 'saripadinanta', 'andaaz se', 'thoda')."
    )


class Step(BaseModel):
    number: int
    instruction: str = Field(description="Clear imperative instruction in simple English.")
    cook_quote: str | None = Field(
        default=None,
        description="A short quote of the cook's own words for this step, kept in the original language.",
    )
    start_seconds: float = Field(description="Time in the recording where this step begins.")
    end_seconds: float = Field(description="Time in the recording where this step ends.")
    cue_seconds: float | None = Field(
        default=None,
        description="Best moment in the recording to SHOW what the food should look like for this step "
        "(e.g. when the cook says 'ila undali' or 'aisa dikhna chahiye'). Null if nothing visual is referenced.",
    )
    sensory_cues: list[str] = Field(
        default_factory=list,
        description="How to know the step is done: colour, smell, sound, texture, e.g. 'ghee starts separating at the edges'.",
    )
    duration_hint: str | None = Field(
        default=None, description="Time hint as said or implied, e.g. '15-20 min on low flame'."
    )
    heat: Literal["low", "medium", "high", "off", "unspecified"] = "unspecified"


class CookQuestion(BaseModel):
    question: str = Field(
        description="A short question to ask the cook next time, in the same mix of languages she used, to resolve an ambiguity."
    )
    why: str = Field(description="What a beginner would get wrong without the answer.")
    related_step: int | None = None


class Recipe(BaseModel):
    title: str
    title_local: str | None = Field(default=None, description="Dish name as the cook said it.")
    summary: str = Field(description="Two warm sentences about the dish and the cook's style.")
    servings_hint: str | None = None
    total_time_hint: str | None = None
    ingredients: list[Ingredient]
    steps: list[Step]
    cook_tips: list[str] = Field(
        default_factory=list, description="Family tips and tricks the cook mentioned in passing."
    )
    questions_for_cook: list[CookQuestion] = Field(
        default_factory=list,
        description="Ambiguities a beginner cannot resolve from the recording alone (gestures such as 'intha', 'ila', 'itna', 'aisa').",
    )


# ---------------------------------------------------------------- prompt ---

SYSTEM_PROMPT = """You are Chitikedu, a careful recipe scribe for Indian home cooking.

You receive a timestamped transcript of a home cook (often a grandmother - ammamma, nanamma,
nani, dadi, paati) explaining a dish. She may speak Telugu, Hindi, Tamil or English, and often
mixes one of them with English mid-sentence. Your job is to turn it into a recipe a nervous
beginner can follow, while preserving the cook's voice and judgement.

Rules:
- Never invent precise quantities. Keep the cook's words in quantity_as_said - e.g. Telugu
  "konchem" / "koddiga" (a little), "chitikedu" (a pinch), "gupedu" (a handful),
  "saripadinanta" (as much as needed); Hindi "thoda sa", "andaaz se", "do mutthi".
  Only fill beginner_estimate when the transcript gives a real basis (e.g. "oka glass" or
  "ek katori" -> "~1 cup"); otherwise leave it null and mark is_by_feel.
- Use the transcript timestamps for start_seconds, end_seconds and cue_seconds. Pick cue_seconds
  where the cook is pointing at or describing how the food should look ("ila undali",
  "chudu", "aisa", "dekho"). These moments become still frames shown to the learner.
- Capture sensory doneness cues (colour, smell, sound, texture) - they matter more than minutes.
- Words like "intha", "ila", "akkada varaku", "itna", "aisa", "yahan tak" usually mean a
  gesture the microphone could not capture.
  When the meaning is unclear, add a question to questions_for_cook instead of guessing.
- Keep cook_quote short and in the original language and script the cook used.
- Write instructions in simple English. Do not add steps the cook did not describe, except
  obvious safety notes.
"""


def build_agent(model_id: str | None = None, region: str | None = None) -> Agent:
    model = BedrockModel(
        model_id=model_id or os.environ.get("MODEL_ID", DEFAULT_MODEL_ID),
        region_name=region or os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION"),
    )
    return Agent(model=model, system_prompt=SYSTEM_PROMPT, callback_handler=None)


def format_segments(segments: list[dict]) -> str:
    """Render [{start, end, text}] as '[mm:ss.s - mm:ss.s] text' lines."""

    def ts(t: float) -> str:
        m, s = divmod(float(t), 60)
        return f"{int(m):02d}:{s:04.1f}"

    return "\n".join(f"[{ts(s['start'])} - {ts(s['end'])}] {s['text']}" for s in segments)


def structure_recipe(
    segments: list[dict],
    dish_hint: str | None = None,
    cook_name: str | None = None,
    languages: list[str] | None = None,
    cook_answers: list[dict] | None = None,
    agent: Agent | None = None,
) -> Recipe:
    """Run the agent over transcript segments and return a validated Recipe."""
    agent = agent or build_agent()
    context = []
    if cook_name:
        context.append(f"Cook: {cook_name}")
    if dish_hint:
        context.append(f"Dish (as entered by the family): {dish_hint}")
    if languages:
        context.append("Languages spoken in the recording: " + ", ".join(languages))
    if cook_answers:
        qa = "\n".join(f"Q: {a['question']}\nA: {a['answer']}" for a in cook_answers)
        context.append(
            "The cook has since answered these follow-up questions. Use the answers to refine "
            "quantities and cues, and drop questions that are now resolved:\n" + qa
        )
    prompt = (
        "\n".join(context)
        + "\n\nTranscript (times are seconds into the recording):\n"
        + format_segments(segments)
    )
    result = agent(prompt, structured_output_model=Recipe)
    return result.structured_output
