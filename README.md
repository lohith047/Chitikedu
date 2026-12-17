# Chitikedu (చిటికెడు)

> Ammamma doesn't measure. She knows by feel.

**Chitikedu** (Telugu for *"a pinch"*) turns a recording of a grandparent cooking and talking through a festive-season dish
(Sankranti ariselu and sakinalu, gajar ka halwa, pinni…) in **Telugu, Hindi, Tamil or English, or a
mix of them**, into a recipe a beginner can actually follow. It keeps her words, her "konchem"
or "thoda sa", and shows a still frame of how the food should look at each stage.

Built for **AWS Winter Hacks 2026** (17–20 Dec 2026).

## The problem

Family recipes live in people, not on paper. When a grandmother explains a dish, she says
*"konchem neyyi, intha"* or *"thoda sa ghee, itna"* and points at the pan. A transcript loses the gesture, a normal recipe app
forces fake precision ("2.5 tbsp"), and the beginner ends up guessing.

## What it does

1. **Record or upload** a video of the cook explaining the dish, in the browser.
2. **Amazon Transcribe** transcribes it with per-word timestamps. The family picks the language
   (Telugu `te-IN`, Hindi `hi-IN`, Tamil `ta-IN`, English `en-IN`). For a mixed choice such as
   Telugu + English, Transcribe's multi-language identification handles switching mid-sentence.
3. A **Strands agent on Amazon Bedrock** structures it into a recipe:
   - quantities **kept as said** ("konchem", "chitikedu", "thoda sa") and flagged as *by feel*, with an estimate only when the transcript supports one
   - steps with **sensory doneness cues** (colour, smell, sound, texture)
   - a **cue timestamp** per step, where the cook says "ila undali" or "aisa dikhna chahiye"
   - **questions for the cook** wherever a gesture ("intha", "ila", "itna", "aisa") couldn't be heard
4. The web app grabs a **still frame at each cue timestamp** so the learner sees what "done" looks like, and links every step back to the moment in the recording.
5. The family fills in the cook's answers to the questions and the agent **updates the recipe**.

## Architecture

```
Browser (AWS Amplify Hosting)
   │  POST /recipes ─────────────► API Gateway (HTTP) ─► Lambda: api ─► DynamoDB (recipes)
   │  PUT recording (presigned) ─► S3 uploads/
   │                                   │ ObjectCreated
   │                                   ▼
   │                              Lambda: start_transcription ─► Amazon Transcribe (te/hi/ta + en-IN)
   │                                                                   │ transcript → S3 transcripts/
   │                                                                   ▼ EventBridge "Job State Change"
   │                              Lambda: recipe agent (Strands Agents + Bedrock Claude) ─► DynamoDB
   │  GET /recipes/{id} (poll) ◄────────────────────────────────────────────────────────────┘
   └─ frames captured client-side from the recording at each step's cue time
```

| AWS service | What it does here |
|---|---|
| Amazon S3 | Stores recordings and Transcribe output; presigned URLs for upload and playback |
| Amazon Transcribe | Telugu/Hindi/Tamil/English speech-to-text with word timestamps; multi-language identification for mixed speech |
| Amazon EventBridge | Fires the recipe agent when a transcription job finishes |
| AWS Lambda | API, transcription starter, and the recipe agent |
| Amazon Bedrock | Runs the Claude model behind the agent |
| Strands Agents (AWS open source) | Agent framework; produces a validated, typed `Recipe` via structured output |
| Amazon DynamoDB | Recipe status, transcript segments, structured recipe, cook's answers |
| Amazon API Gateway | HTTP API for the frontend |
| AWS Amplify Hosting | Hosts the static frontend |
| AWS SAM | Infrastructure as code and deployment |

## Repository layout

```
backend/template.yaml          SAM template (all AWS resources)
backend/src/core/              api.py, start_transcription.py  (boto3 only)
backend/src/agent/             Strands recipe agent + Lambda handler + transcript parser
frontend/                      static site (index.html, app.js, styles.css, config.js)
scripts/run_agent_local.py     run the agent locally on a transcript
samples/                       synthetic test transcript (Hindi/English)
```

## Setup

Prerequisites: Python 3.10+, AWS CLI v2, AWS SAM CLI, an AWS account with Bedrock model access
for the Claude model in `ModelId`.

```bash
# 1. Try the agent locally (needs AWS credentials with Bedrock access)
python -m venv .venv && .venv/Scripts/activate      # Windows; use bin/activate elsewhere
pip install -r backend/src/agent/requirements.txt boto3
python scripts/run_agent_local.py samples/sample_segments.json --dish "Gajar ka halwa" --cook Nani

# 2. Deploy the backend
cd backend
sam build
sam deploy --guided          # region: the one your AWS account uses (ours: ap-southeast-2)

# 2b. Register the Telugu cooking vocabulary with Transcribe, then redeploy with it
cd ..
python scripts/setup_vocabulary.py --bucket <MediaBucketName output>
cd backend && sam deploy --parameter-overrides TeluguVocabularyName=chitikedu-telugu-cooking

# 3. Point the frontend at the API and host it
#    put the ApiUrl output into frontend/config.js, then deploy frontend/ to Amplify Hosting
#    (Amplify console → Deploy without Git → drag the frontend folder)
```

No secrets are stored in this repo; Lambdas use IAM roles, and local runs use your AWS CLI profile.

## AI tools used

- Claude Code (Anthropic) was used as a pair programmer for code, infrastructure and docs.
- At runtime, the recipe agent uses a Claude model on Amazon Bedrock via Strands Agents.

## Credits and licences

- [Strands Agents](https://github.com/strands-agents/sdk-python): Apache-2.0
- Fonts: Fraunces and Inter via Google Fonts, SIL Open Font License
- Project code: MIT (see `LICENSE`)

## Known limitations / next steps

- Browser-recorded WebM files sometimes lack duration metadata, so frame seeking may be imprecise; uploaded MP4s work best.
- No authentication yet: anyone with the URL can view the saved recipes.
