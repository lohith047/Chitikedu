"""Lambda: S3 ObjectCreated on uploads/ -> start an Amazon Transcribe job.

The cook may switch languages mid-sentence (Telugu and English, Hindi and
English, ...), so when the family picks more than one language we let
Transcribe identify multiple languages instead of forcing one.
"""

from __future__ import annotations

import os
import time
import urllib.parse

import boto3

transcribe = boto3.client("transcribe")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
DEFAULT_LANGUAGES = ["te-IN", "en-IN"]
# Custom vocabularies of cooking words, per language (created by scripts/setup_vocabulary.py).
VOCABULARIES = {
    code: name
    for code, name in {"te-IN": os.environ.get("TELUGU_VOCABULARY_NAME", "")}.items()
    if name
}

MEDIA_FORMATS = {
    "mp4": "mp4", "webm": "webm", "m4a": "m4a", "mp3": "mp3",
    "wav": "wav", "ogg": "ogg", "amr": "amr", "flac": "flac",
}


def lambda_handler(event, context):
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        # uploads/{recipe_id}/recording.ext
        _, recipe_id, filename = key.split("/", 2)
        ext = filename.rsplit(".", 1)[-1].lower()

        item = table.get_item(Key={"recipe_id": recipe_id}).get("Item", {})
        languages = item.get("languages") or DEFAULT_LANGUAGES
        if len(languages) > 1:
            language_args = {"IdentifyMultipleLanguages": True, "LanguageOptions": languages}
            vocab = {c: {"VocabularyName": VOCABULARIES[c]} for c in languages if c in VOCABULARIES}
            if vocab:
                language_args["LanguageIdSettings"] = vocab
        else:
            language_args = {"LanguageCode": languages[0]}
            if languages[0] in VOCABULARIES:
                language_args["Settings"] = {"VocabularyName": VOCABULARIES[languages[0]]}

        transcribe.start_transcription_job(
            TranscriptionJobName=f"chitikedu-{recipe_id}",
            Media={"MediaFileUri": f"s3://{bucket}/{key}"},
            MediaFormat=MEDIA_FORMATS.get(ext, "mp4"),
            OutputBucketName=bucket,
            OutputKey=f"transcripts/{recipe_id}.json",
            **language_args,
        )
        table.update_item(
            Key={"recipe_id": recipe_id},
            UpdateExpression="SET #s = :s, updated_at = :u",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": "TRANSCRIBING", ":u": int(time.time())},
        )
