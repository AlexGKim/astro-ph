import csv
import json
import logging
import os
import re

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from arxiv_fetcher import base_id

logger = logging.getLogger(__name__)

INTERESTS_PATH = "interests.md"
VOTES_PATH = "feedback/votes.csv"

# How many past votes of each kind go into the prompt as examples (newest first)
MAX_EXAMPLES_PER_VOTE = {"Want": 25, "Maybe": 15, "Skip": 30}

BATCH_SIZE = 20

# Scores at or above SUMMARY_MIN get a full-text summary; scores from
# MENTION_MIN up to that go in the "also worth a look" list.
SUMMARY_MIN = 7
MENTION_MIN = 4

_bedrock_client = None


def get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock-runtime", region_name="us-east-1")
    return _bedrock_client


def load_interests(path=INTERESTS_PATH):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Interest profile {path} not found")
    with open(path) as f:
        return f.read()


def load_examples(path=VOTES_PATH):
    """Past votes as {"Want": [titles], "Maybe": [...], "Skip": [...]}, newest first."""
    examples = {vote: [] for vote in MAX_EXAMPLES_PER_VOTE}
    if not os.path.exists(path):
        return examples
    with open(path, newline="") as f:
        rows = sorted(csv.DictReader(f), key=lambda r: r.get("date", ""), reverse=True)
    seen_ids = set()
    for row in rows:
        # A later vote on the same paper replaces an earlier one
        paper_id = row.get("arxiv_id", "").strip()
        if paper_id and paper_id in seen_ids:
            continue
        seen_ids.add(paper_id)
        vote = row.get("vote", "").strip().capitalize()
        title = " ".join(row.get("title", "").split())
        if title and vote in examples and len(examples[vote]) < MAX_EXAMPLES_PER_VOTE[vote]:
            examples[vote].append(title)
    return examples


def _examples_text(examples):
    if not examples or not any(examples.values()):
        return ""
    labels = {
        "Want": "Wanted (should score 7-10)",
        "Maybe": "Maybe (should score 4-6)",
        "Skip": "Not wanted (should score 0-3)",
    }
    parts = [
        f"{labels[vote]}:\n" + "\n".join(f"- {t}" for t in titles)
        for vote, titles in examples.items()
        if titles
    ]
    return (
        "\nHere is how the colleague rated papers from earlier days. Use them to "
        "calibrate your scores:\n<past_ratings>\n" + "\n\n".join(parts) + "\n</past_ratings>\n"
    )


def _build_prompt(interests, batch, examples=None):
    papers_text = "\n".join(
        f"ID: {p['arxiv_id']}\nTitle: {p['title']}\nAuthors: {p.get('authors', '')}\n"
        f"Abstract: {p['abstract']}\n"
        for p in batch
    )
    return f"""You are an expert astrophysicist screening today's astro-ph papers for a colleague.

Here is the colleague's interest profile:
<interests>
{interests}
</interests>
{_examples_text(examples)}
Here are today's papers:
<papers>
{papers_text}
</papers>

Score EVERY paper from 0 to 10 for how much this colleague would want to read it:
- 9-10: squarely in a core interest; they would be upset to miss it.
- 7-8: clearly relevant to a core interest.
- 4-6: touches a core or secondary interest; worth a glance.
- 0-3: not relevant, or in the "not interested" list (score those 0-2 even when
  keywords such as "dark energy" or "supernova" appear).

Return ONLY a JSON array with one object per paper, in the order given:
[{{"id": "2405.00001v1", "score": 8, "reason": "one short sentence"}}]
"""


def _parse_scores(content):
    match = re.search(r"\[.*\]", content, re.DOTALL)
    items = json.loads(match.group(0) if match else content)
    scores = {}
    for item in items:
        if not isinstance(item, dict) or "id" not in item:
            continue
        try:
            score = max(0, min(10, int(round(float(item.get("score", 0))))))
        except (TypeError, ValueError):
            continue
        scores[base_id(item["id"])] = {
            "score": score,
            "reason": str(item.get("reason", "")).strip(),
        }
    return scores


def score_papers(papers, interests=None, examples=None, model="us.anthropic.claude-haiku-4-5-20251001-v1:0"):
    """Scores each paper 0-10 against the interest profile.

    Returns {base arXiv ID: {"score": int, "reason": str}}. Papers in a batch
    that failed (API or JSON error) are missing from the result.
    """
    if not papers:
        return {}
    if interests is None:
        interests = load_interests()
    if examples is None:
        examples = load_examples()

    client = get_bedrock_client()
    all_scores = {}

    for i in range(0, len(papers), BATCH_SIZE):
        batch = papers[i : i + BATCH_SIZE]
        content = ""
        try:
            response = client.converse(
                modelId=model,
                messages=[{"role": "user", "content": [{"text": _build_prompt(interests, batch, examples)}]}],
                system=[{"text": "You output JSON arrays of objects."}],
                inferenceConfig={"temperature": 0.0, "maxTokens": 4096},
            )
            content = response["output"]["message"]["content"][0]["text"].strip()
            all_scores.update(_parse_scores(content))
        except (BotoCoreError, ClientError) as e:
            logger.error(f"Bedrock API error: {e}")
            continue
        except (json.JSONDecodeError, AttributeError) as e:
            logger.error(f"Error decoding JSON ({e}): {content[:500]}")
            continue

        missing = [p["arxiv_id"] for p in batch if base_id(p["arxiv_id"]) not in all_scores]
        if missing:
            logger.warning(f"The model returned no score for: {missing}")

    return all_scores
