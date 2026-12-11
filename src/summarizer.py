import json
import logging
import re

import boto3
from botocore.exceptions import BotoCoreError, ClientError

_bedrock_client = None

SUMMARY_FIELDS = ("tldr", "key_number", "why_it_matters", "methods", "findings", "caveats")


def get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        _bedrock_client = boto3.client("bedrock-runtime", region_name="us-east-1")
    return _bedrock_client


def _prompt(paper, safe_text, interests):
    return f"""You are an expert astrophysicist summarizing a paper for a busy colleague.

The colleague's research interests:
<interests>
{interests or "(not given)"}
</interests>

Title: {paper["title"]}
arXiv ID: {paper["arxiv_id"]}

Read the paper text below and return ONLY a JSON object with these keys:
- "tldr": two sentences at most: what they did and the headline result.
- "key_number": the single most important quantitative result, with its
  uncertainty and units if given (e.g. "H0 = 68.2 +/- 1.1 km/s/Mpc"). Use ""
  if the paper has no headline number.
- "why_it_matters": one or two sentences on why this matters to THIS colleague,
  tied to their specific interests. Be concrete; do not flatter.
- "methods": two or three sentences on data and method.
- "findings": a list of two to four short bullet strings.
- "caveats": one or two sentences on stated limitations or assumptions; "" if none.

Plain text inside the strings (no Markdown). Simple LaTeX like $H_0$ is fine.

<paper_text>
{safe_text}
</paper_text>
"""


def _parse(content):
    match = re.search(r"\{.*\}", content, re.DOTALL)
    data = json.loads(match.group(0) if match else content)
    summary = {}
    for key in SUMMARY_FIELDS:
        value = data.get(key, [] if key == "findings" else "")
        if key == "findings":
            if isinstance(value, str):
                value = [value] if value else []
            summary[key] = [str(v).strip() for v in value if str(v).strip()]
        else:
            summary[key] = str(value).strip()
    return summary


def summarize_paper(paper_metadata, full_text, interests=None, model="us.anthropic.claude-sonnet-4-6"):
    """Summarizes a paper's full text.

    Returns a dict with the SUMMARY_FIELDS keys, or {"error": message} on failure.
    """
    client = get_bedrock_client()
    # 100,000 characters covers the body of nearly every paper
    safe_text = full_text[:100000]
    content = ""
    try:
        response = client.converse(
            modelId=model,
            messages=[{"role": "user", "content": [{"text": _prompt(paper_metadata, safe_text, interests)}]}],
            system=[{"text": "You output a single JSON object."}],
            inferenceConfig={"temperature": 0.3, "maxTokens": 2000},
        )
        content = response["output"]["message"]["content"][0]["text"]
        return _parse(content)
    except (BotoCoreError, ClientError) as e:
        logging.error(f"Bedrock API error during summarization: {e}")
        return {"error": "Could not generate a summary (API error)."}
    except (json.JSONDecodeError, AttributeError) as e:
        logging.error(f"Could not parse summary JSON for {paper_metadata['arxiv_id']}: {e}")
        if content.strip():
            return {"tldr": "", "key_number": "", "why_it_matters": "", "methods": content.strip(),
                    "findings": [], "caveats": ""}
        return {"error": "Could not generate a summary."}
    except Exception as e:
        logging.error(f"Unexpected error during summarization: {e}")
        return {"error": "Could not generate a summary (unexpected error)."}
