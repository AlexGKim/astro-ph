import json
import logging
import os
import re
import unicodedata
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


_ACCENTS = {"'": "\u0301", '"': "\u0308", "`": "\u0300", "^": "\u0302", "~": "\u0303",
            "c": "\u0327", "v": "\u030c", "u": "\u0306", "=": "\u0304", ".": "\u0307"}
_GREEK = {name: chr(code) for name, code in [
    ("alpha", 945), ("beta", 946), ("gamma", 947), ("delta", 948), ("epsilon", 949),
    ("zeta", 950), ("eta", 951), ("theta", 952), ("kappa", 954), ("lambda", 955),
    ("mu", 956), ("nu", 957), ("xi", 958), ("pi", 960), ("rho", 961), ("sigma", 963),
    ("tau", 964), ("phi", 966), ("chi", 967), ("psi", 968), ("omega", 969),
    ("Gamma", 915), ("Delta", 916), ("Lambda", 923), ("Sigma", 931), ("Omega", 937)]}


def clean_tex(text):
    """Turn TeX accents (M\\"uller) and bare Greek commands ({\\alpha}) into Unicode."""
    def accent(m):
        return unicodedata.normalize("NFC", m.group(2) + _ACCENTS[m.group(1)])

    text = re.sub(r"\\([\'\"`^~=.]|[cvu](?=[{ ]))\s*\{?([A-Za-z])\}?", accent, text)
    text = re.sub(r"\{\\([A-Za-z]+)\}|\\([A-Za-z]+)\b",
                  lambda m: _GREEK.get(m.group(1) or m.group(2), m.group(0)), text)
    # Short math left with no TeX commands ($α$, $H_0$ stays) loses its dollars
    text = re.sub(r"\$([^$\\_^{}]{1,12})\$", r"\1", text)
    return text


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
                "title": clean_tex(" ".join(str(entry.get("title", "")).split())),
                "abstract": " ".join(abstract.split()),
                "authors": clean_tex(" ".join(str(entry.get("author", "")).split())),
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
