import json
import logging
import boto3
import re
from botocore.exceptions import BotoCoreError, ClientError

from arxiv_fetcher import base_id

logger = logging.getLogger(__name__)

INTERESTS = """
- Supernova Cosmology
- Type Ia Supernovae
- Cosmological Constraints
- Bayesian Inference in Cosmology
- Time-Domain Astronomy (LSST, DECam)
- Dark Energy Survey (DES)
- Gravitational Lensing
- Peculiar Velocities
- Intensity Interferometry
- Precision Probes of Cosmology
- Hanbury Brown and Twiss
"""


BATCH_SIZE = 20


_bedrock_client = None


def get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock-runtime", region_name="us-east-1")
    return _bedrock_client


def filter_papers(papers, model="us.anthropic.claude-haiku-4-5-20251001-v1:0"):
    """Uses LLM to filter papers. Returns matched arXiv IDs, without version suffixes."""
    if not papers:
        return []

    client = get_bedrock_client()
    all_matched_ids = []

    # Process papers in batches of BATCH_SIZE to avoid context limits
    for i in range(0, len(papers), BATCH_SIZE):
        batch = papers[i : i + BATCH_SIZE]

        prompt = f"""
        You are an expert astrophysicist evaluating papers for a researcher.
        The researcher's interests are:
        {INTERESTS}
        
        Here is a list of papers from today's astro-ph:
        """

        for p in batch:
            prompt += f"\nID: {p['arxiv_id']}\nTitle: {p['title']}\nAbstract: {p['abstract']}\n"

        prompt += """
        Based on the titles and abstracts, identify which papers align closely with the researcher's interests.
        Return ONLY a JSON array of the matching ID strings.
        Example: ["2405.00001", "2405.00003"]
        """

        content = ""
        try:
            response = client.converse(
                modelId=model,
                messages=[
                    {"role": "user", "content": [{"text": prompt}]},
                ],
                system=[{"text": "You output JSON arrays of strings."}],
                inferenceConfig={"temperature": 0.0},
            )

            content = response["output"]["message"]["content"][0]["text"].strip()

            # Robustly extract JSON array if there's conversational filler
            match = re.search(r"\[.*\]", content, re.DOTALL)
            if match:
                content = match.group(0)

            matched_ids = json.loads(content)
            # The model may drop or add a version suffix ("v1"), so compare
            # IDs without it; otherwise matches are silently lost.
            for raw_id in matched_ids:
                normalized = base_id(raw_id)
                if normalized not in all_matched_ids:
                    all_matched_ids.append(normalized)

        except (BotoCoreError, ClientError) as e:
            logger.error(f"Bedrock API error: {e}")
            continue
        except json.JSONDecodeError:
            logger.error(f"Error decoding JSON: {content}")
            continue

    return all_matched_ids
