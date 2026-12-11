import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import feedparser

from http_utils import fetch_bytes

logger = logging.getLogger(__name__)

# The RSS feed holds exactly what arXiv announced in its latest mailing, so the
# job sees every paper once, whenever it was submitted (Friday papers included).
RSS_URL = "https://rss.arxiv.org/rss/astro-ph"

# New submissions and cross-lists from other archives; replacements are skipped.
WANTED_ANNOUNCE_TYPES = {"new", "cross"}

SEEN_IDS_PATH = "seen_ids.json"
SEEN_RETENTION_DAYS = 60

_ID_RE = re.compile(r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.I)


def base_id(arxiv_id):
    """Normalize an arXiv ID: drop any 'arXiv:' prefix, URL and version suffix."""
    text = str(arxiv_id).strip()
    match = _ID_RE.search(text)
    return match.group(1) if match else text


def _parse_description(description):
    """Split an RSS description into (versioned id, announce type, abstract)."""
    match = re.match(
        r"\s*arXiv:(\S+)\s+Announce Type:\s*(\S+)\s*Abstract:\s*(.*)",
        description,
        re.DOTALL,
    )
    if not match:
        return None, None, description.strip()
    return match.group(1), match.group(2).lower(), match.group(3).strip()


def parse_feed(raw):
    """Turn raw RSS bytes into the paper dicts the rest of the pipeline uses."""
    feed = feedparser.parse(raw)
    papers = []
    for entry in feed.entries:
        versioned_id, announce_type, abstract = _parse_description(
            str(entry.get("description", ""))
        )
        if announce_type not in WANTED_ANNOUNCE_TYPES:
            continue
        papers.append(
            {
                "arxiv_id": versioned_id or base_id(entry.get("link", "")),
                "title": " ".join(str(entry.get("title", "")).split()),
                "abstract": " ".join(abstract.split()),
                "authors": " ".join(str(entry.get("author", "")).split()),
            }
        )
    return papers


def load_seen_ids(path=SEEN_IDS_PATH):
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Could not read {path} ({e}); starting with no history.")
        return {}


def mark_seen(papers, path=SEEN_IDS_PATH, now=None):
    """Record papers as reported, forgetting entries older than the retention window."""
    now = now or datetime.now(timezone.utc)
    seen = load_seen_ids(path)
    stamp = now.date().isoformat()
    for p in papers:
        seen[base_id(p["arxiv_id"])] = stamp
    cutoff = (now - timedelta(days=SEEN_RETENTION_DAYS)).date().isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(seen, f, indent=0, sort_keys=True)
    os.replace(tmp, path)


def fetch_daily_astroph_papers(debug=False, seen_path=SEEN_IDS_PATH):
    """
    Fetches the papers in arXiv's latest astro-ph announcement.
    Papers already reported on an earlier run are left out, so the weekend
    runs (when arXiv announces nothing) do not repeat Friday's papers.
    In debug mode, the earlier-run history is ignored.
    Returns None if arXiv could not be reached.
    """
    try:
        raw = fetch_bytes(RSS_URL)
    except Exception as e:
        logger.error(f"Failed to fetch the arXiv astro-ph RSS feed: {e}")
        return None

    papers = parse_feed(raw)
    logger.info(f"The latest astro-ph announcement lists {len(papers)} new papers and cross-lists.")

    if debug:
        return papers

    seen = load_seen_ids(seen_path)
    fresh = [p for p in papers if base_id(p["arxiv_id"]) not in seen]
    if len(fresh) < len(papers):
        logger.info(f"Skipping {len(papers) - len(fresh)} papers already reported on an earlier run.")
    return fresh
