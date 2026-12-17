"""Create (or update) the Telugu cooking custom vocabulary in Amazon Transcribe.

CloudFormation has no resource for Transcribe vocabularies, so this runs once
after `sam deploy`, using the stack's media bucket.

Usage:
  python scripts/setup_vocabulary.py --bucket <MediaBucketName> [--region ap-southeast-2]
"""

import argparse
import pathlib
import time

import boto3

ROOT = pathlib.Path(__file__).resolve().parents[1]
VOCAB_FILE = ROOT / "backend" / "vocabulary" / "telugu_cooking.txt"
VOCAB_NAME = "chitikedu-telugu-cooking"
KEY = "vocabulary/telugu_cooking.txt"

p = argparse.ArgumentParser()
p.add_argument("--bucket", required=True)
p.add_argument("--region", default="ap-southeast-2")
a = p.parse_args()

s3 = boto3.client("s3", region_name=a.region)
tr = boto3.client("transcribe", region_name=a.region)

s3.upload_file(str(VOCAB_FILE), a.bucket, KEY, ExtraArgs={"ContentType": "text/plain; charset=utf-8"})
uri = f"s3://{a.bucket}/{KEY}"

try:
    tr.get_vocabulary(VocabularyName=VOCAB_NAME)
    tr.update_vocabulary(VocabularyName=VOCAB_NAME, LanguageCode="te-IN", VocabularyFileUri=uri)
    print("Updating", VOCAB_NAME)
except tr.exceptions.NotFoundException:
    tr.create_vocabulary(VocabularyName=VOCAB_NAME, LanguageCode="te-IN", VocabularyFileUri=uri)
    print("Creating", VOCAB_NAME)

while True:
    v = tr.get_vocabulary(VocabularyName=VOCAB_NAME)
    state = v["VocabularyState"]
    print(" state:", state)
    if state == "READY":
        break
    if state == "FAILED":
        raise SystemExit("FAILED: " + v.get("FailureReason", "unknown"))
    time.sleep(10)
print(f"Done. Deploy with: sam deploy --parameter-overrides TeluguVocabularyName={VOCAB_NAME}")
