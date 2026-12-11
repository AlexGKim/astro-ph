"""Reads the vote emails that the digest's 👍/👎 buttons draft, into feedback/votes.csv."""

import csv
import html
import logging
import os
import re
from datetime import datetime, timezone

from llm_filter import VOTES_PATH

logger = logging.getLogger(__name__)

# Only your own messages count, so nobody else can vote by emailing you
QUERY = 'from:me in:inbox subject:"astro-ph vote:"'
SUBJECT_RE = re.compile(r"astro-ph vote:\s*(want|skip)\s+(\S+)", re.IGNORECASE)
VOTE_LABELS = {"want": "Want", "skip": "Skip"}


def _header(message, name):
    for h in message.get("payload", {}).get("headers", []):
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def _title_from_snippet(snippet):
    match = re.search(r"Paper:\s*(.*?)\s*(Press Send|$)", html.unescape(snippet or ""))
    return match.group(1).strip() if match else ""


def collect_votes(service, path=VOTES_PATH, now=None):
    """Appends vote emails to the votes file and archives them. Returns how many were recorded."""
    users = service.users()
    found = users.messages().list(userId="me", q=QUERY, maxResults=200).execute()
    ids = [m["id"] for m in found.get("messages", [])]
    if not ids:
        return 0

    today = (now or datetime.now(timezone.utc)).date().isoformat()
    rows, done = [], []
    for msg_id in ids:
        msg = users.messages().get(
            userId="me", id=msg_id, format="metadata", metadataHeaders=["Subject"]
        ).execute()
        match = SUBJECT_RE.search(_header(msg, "Subject"))
        if not match:
            continue
        rows.append([today, match.group(2), VOTE_LABELS[match.group(1).lower()],
                     _title_from_snippet(msg.get("snippet", ""))])
        done.append(msg_id)

    if rows:
        new_file = not os.path.exists(path)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "a", newline="") as f:
            writer = csv.writer(f)
            if new_file:
                writer.writerow(["date", "arxiv_id", "vote", "title"])
            writer.writerows(rows)
        # Archive only after the votes are safely written
        users.messages().batchModify(
            userId="me", body={"ids": done, "removeLabelIds": ["INBOX"]}
        ).execute()
    return len(rows)
