"""Lambda behind API Gateway (HTTP API).

POST /recipes                    -> create a recipe, return a presigned S3 upload URL
GET  /recipes                    -> list recipes (newest first)
GET  /recipes/{id}               -> recipe + status + a presigned URL to play the recording
POST /recipes/{id}/answers       -> cook answers follow-up questions; re-runs the agent
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from decimal import Decimal

import boto3
from botocore.config import Config

REGION = os.environ.get("AWS_REGION")
s3 = boto3.client(
    "s3",
    region_name=REGION,
    endpoint_url=f"https://s3.{REGION}.amazonaws.com" if REGION else None,
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)
lam = boto3.client("lambda")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
BUCKET = os.environ["BUCKET_NAME"]
AGENT_FUNCTION = os.environ["AGENT_FUNCTION_NAME"]

ALLOWED_TYPES = {
    "video/mp4": "mp4",
    "video/webm": "webm",
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/ogg": "ogg",
    "audio/amr": "amr",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
}


# Indian languages Amazon Transcribe can detect together in one mixed recording.
SUPPORTED_LANGUAGES = {"te-IN", "hi-IN", "ta-IN", "en-IN"}
DEFAULT_LANGUAGES = ["te-IN", "en-IN"]


def _json(status: int, body) -> dict:
    def default(o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        raise TypeError(type(o))

    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body, default=default, ensure_ascii=False),
    }


def _clean(text: str | None, limit: int = 80) -> str | None:
    if not text:
        return None
    return re.sub(r"\s+", " ", str(text)).strip()[:limit] or None


def create_recipe(body: dict):
    content_type = (body.get("content_type") or "").split(";")[0].strip()
    if content_type not in ALLOWED_TYPES:
        return _json(400, {"error": f"Unsupported file type '{content_type}'"})
    languages = [l for l in body.get("languages") or DEFAULT_LANGUAGES if l in SUPPORTED_LANGUAGES]
    languages = list(dict.fromkeys(languages)) or DEFAULT_LANGUAGES
    recipe_id = uuid.uuid4().hex[:12]
    key = f"uploads/{recipe_id}/recording.{ALLOWED_TYPES[content_type]}"
    now = int(time.time())
    table.put_item(
        Item={
            "recipe_id": recipe_id,
            "status": "UPLOADING",
            "cook_name": _clean(body.get("cook_name")),
            "dish_name": _clean(body.get("dish_name")),
            "media_key": key,
            "media_type": content_type,
            "languages": languages,
            "created_at": now,
            "updated_at": now,
        }
    )
    upload_url = s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=900,
    )
    return _json(201, {"recipe_id": recipe_id, "upload_url": upload_url})


def list_recipes():
    items = table.scan(
        ProjectionExpression="recipe_id, #s, cook_name, dish_name, created_at, recipe.title",
        ExpressionAttributeNames={"#s": "status"},
    )["Items"]
    items.sort(key=lambda i: i.get("created_at", 0), reverse=True)
    return _json(200, {"recipes": items})


def get_recipe(recipe_id: str):
    item = table.get_item(Key={"recipe_id": recipe_id}).get("Item")
    if not item:
        return _json(404, {"error": "Not found"})
    item.pop("transcript_segments", None)
    item["media_url"] = s3.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": item["media_key"]}, ExpiresIn=3600
    )
    return _json(200, item)


def submit_answers(recipe_id: str, body: dict):
    answers = [
        {"question": _clean(a.get("question"), 300), "answer": _clean(a.get("answer"), 300)}
        for a in body.get("answers", [])
        if a.get("answer")
    ]
    if not answers:
        return _json(400, {"error": "No answers given"})
    item = table.get_item(Key={"recipe_id": recipe_id}).get("Item")
    if not item or item.get("status") != "READY":
        return _json(409, {"error": "Recipe is not ready yet"})
    previous = item.get("cook_answers", [])
    table.update_item(
        Key={"recipe_id": recipe_id},
        UpdateExpression="SET cook_answers = :a",
        ExpressionAttributeValues={":a": previous + answers},
    )
    lam.invoke(
        FunctionName=AGENT_FUNCTION,
        InvocationType="Event",
        Payload=json.dumps({"recipe_id": recipe_id, "answers": previous + answers}),
    )
    return _json(202, {"status": "STRUCTURING"})


def lambda_handler(event, context):
    route = event.get("routeKey", "")
    params = event.get("pathParameters") or {}
    body = json.loads(event.get("body") or "{}")
    if route == "POST /recipes":
        return create_recipe(body)
    if route == "GET /recipes":
        return list_recipes()
    if route == "GET /recipes/{id}":
        return get_recipe(params["id"])
    if route == "POST /recipes/{id}/answers":
        return submit_answers(params["id"], body)
    return _json(404, {"error": f"No route {route}"})
