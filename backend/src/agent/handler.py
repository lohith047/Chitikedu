"""Lambda: runs when a Transcribe job finishes (EventBridge) or when a cook
answers follow-up questions (async invoke from the API). Builds the recipe
with the Strands agent and stores it in DynamoDB."""

from __future__ import annotations

import json
import os
import time
from decimal import Decimal

import boto3

from recipe_agent import structure_recipe
from transcript import detected_languages, segments_from_transcribe

s3 = boto3.client("s3")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
BUCKET = os.environ["BUCKET_NAME"]


def _ddb(obj):
    """DynamoDB needs Decimal, not float."""
    return json.loads(json.dumps(obj), parse_float=Decimal)


def _set_status(recipe_id: str, status: str, **fields):
    names = {"#s": "status", "#u": "updated_at"}
    values = {":s": status, ":u": int(time.time())}
    expr = "SET #s = :s, #u = :u"
    for i, (k, v) in enumerate(fields.items()):
        names[f"#f{i}"] = k
        values[f":f{i}"] = _ddb(v)
        expr += f", #f{i} = :f{i}"
    table.update_item(
        Key={"recipe_id": recipe_id},
        UpdateExpression=expr,
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def lambda_handler(event, context):
    # Case 1: EventBridge "Transcribe Job State Change"
    if event.get("source") == "aws.transcribe":
        job_name = event["detail"]["TranscriptionJobName"]
        recipe_id = job_name.removeprefix("chitikedu-")
        if event["detail"]["TranscriptionJobStatus"] != "COMPLETED":
            _set_status(recipe_id, "FAILED", error="Transcription failed")
            return
        obj = s3.get_object(Bucket=BUCKET, Key=f"transcripts/{recipe_id}.json")
        doc = json.loads(obj["Body"].read())
        segments = segments_from_transcribe(doc)
        _set_status(
            recipe_id,
            "STRUCTURING",
            transcript_segments=segments,
            languages=detected_languages(doc),
        )
        answers = None
    # Case 2: re-run with the cook's answers (invoked by the API Lambda)
    else:
        recipe_id = event["recipe_id"]
        _set_status(recipe_id, "STRUCTURING")
        answers = event.get("answers")

    item = table.get_item(Key={"recipe_id": recipe_id})["Item"]
    segments = json.loads(json.dumps(item["transcript_segments"], default=float))
    try:
        recipe = structure_recipe(
            segments,
            dish_hint=item.get("dish_name"),
            cook_name=item.get("cook_name"),
            languages=item.get("languages"),
            cook_answers=answers,
        )
    except Exception as e:  # surface failures in the UI instead of hanging
        _set_status(recipe_id, "FAILED", error=f"Recipe agent failed: {e}")
        raise
    _set_status(recipe_id, "READY", recipe=recipe.model_dump())
