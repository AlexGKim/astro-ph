import argparse
import logging
import random
from datetime import datetime
from dotenv import load_dotenv
from email_client import get_gmail_service, send_email
from arxiv_fetcher import base_id, fetch_daily_astroph_papers, mark_seen
from llm_filter import MENTION_MIN, SUMMARY_MIN, load_interests, score_papers
from report import render_html, render_text, subject_line
from pdf_processor import download_and_extract_text
from summarizer import summarize_paper
from vote_inbox import collect_votes
from run_stamp import load_last_success, missed_days, missed_note, save_success, should_run
from watchlist import load_watchlist, watched_names

# Set up basic logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

load_dotenv()

def pick_random_low(papers, scores, shown_ids, rng=random):
    """One random paper that scored below the 'worth a look' bar, to surface
    topics the profile does not cover yet. None if there is none."""
    pool = []
    for p in papers:
        key = base_id(p["arxiv_id"])
        entry = scores.get(key)
        if entry and entry["score"] < MENTION_MIN and key not in shown_ids:
            pool.append(dict(p, score=entry["score"], reason=entry["reason"]))
    return rng.choice(pool) if pool else None


# At most this many full-text summaries per email; extra high scorers are listed instead.
MAX_SUMMARIES = 10


def rank_papers(papers, scores, watch_names):
    """Splits papers into (to summarize, to mention), best first.

    Each paper dict gets "score" and "reason" keys. Papers by watched authors
    are always summarized and come first.
    """
    ranked = []
    for p in papers:
        entry = scores.get(base_id(p["arxiv_id"]), {"score": 0, "reason": "not scored"})
        paper = dict(p, score=entry["score"], reason=entry["reason"])
        hits = watched_names(p, watch_names)
        if hits:
            paper["reason"] = f"Watchlist: {', '.join(hits)}. " + paper["reason"]
        paper["watched"] = bool(hits)
        ranked.append(paper)

    ranked.sort(key=lambda p: (p["watched"], p["score"]), reverse=True)
    for p in ranked:
        logging.info(f"Score {p['score']:>2} {p['arxiv_id']}: {p['title'][:70]} | {p['reason']}")

    top = [p for p in ranked if p["watched"] or p["score"] >= SUMMARY_MIN]
    to_summarize, overflow = top[:MAX_SUMMARIES], top[MAX_SUMMARIES:]
    to_mention = overflow + [
        p for p in ranked if not p["watched"] and MENTION_MIN <= p["score"] < SUMMARY_MIN
    ]
    return to_summarize, to_mention


def build_digest(papers, note=None, date_label=None, vote_to=None, preface=None):
    """Returns (subject, plain text, html) for the day's email.

    papers is None when arXiv could not be reached, [] when nothing is new.
    preface: a line shown above everything else (e.g. days with no digest).
    """
    date_label = date_label or datetime.now().strftime("%a %b %-d")
    summarized, to_mention, random_pick = [], [], None
    n_screened = len(papers or [])

    if papers:
        logging.info("Scoring papers with LLM...")
        scores = score_papers(papers)
        to_summarize, to_mention = rank_papers(papers, scores, load_watchlist())
        shown = {base_id(p["arxiv_id"]) for p in to_summarize + to_mention}
        random_pick = pick_random_low(papers, scores, shown)
        logging.info(
            f"{len(to_summarize)} papers to summarize, {len(to_mention)} to list: "
            f"{[p['arxiv_id'] for p in to_summarize]}"
        )
        interests = load_interests()
        for paper in to_summarize:
            logging.info(f"Processing PDF for {paper['arxiv_id']}...")
            full_text = download_and_extract_text(paper["arxiv_id"])
            if not full_text:
                logging.warning(f"Could not extract text for {paper['arxiv_id']}")
                paper["reason"] += " (full text unavailable)"
                to_mention.insert(0, paper)
                continue
            logging.info(f"Summarizing {paper['arxiv_id']}...")
            summarized.append((paper, summarize_paper(paper, full_text, interests=interests)))
        if not summarized and not to_mention:
            note = note or f"None of today's {n_screened} papers matched your research interests."
        elif not summarized:
            note = note or "No paper scored high enough for a full summary today."

    if preface:
        note = f"{preface} {note}" if note else preface
    subject = subject_line(date_label, len(summarized), len(to_mention), n_screened)
    text = render_text(date_label, n_screened, summarized, to_mention, note, random_pick=random_pick)
    html = render_html(date_label, n_screened, summarized, to_mention, note, vote_to=vote_to,
                       random_pick=random_pick)
    return subject, text, html


def main():
    parser = argparse.ArgumentParser(description="Astro-ph Daily Summarizer")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Process but don't send the email; print it and save the HTML to last_digest.html",
    )
    parser.add_argument(
        "--email", type=str, required=True, help="Email address to send results to"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Debug mode: screen the whole latest announcement, ignoring which papers were already reported",
    )
    parser.add_argument(
        "--catch-up",
        action="store_true",
        help="For launchd's repeated starts: quit unless today's digest still has to go out. "
             "If arXiv or Gmail can't be reached, send nothing and let the next start retry.",
    )
    args = parser.parse_args()

    last_sent = load_last_success()
    if args.catch_up:
        run, reason = should_run(last_sent)
        if not run:
            logging.info(f"Catch-up check: {reason}; nothing to do.")
            return
        logging.info(f"Catch-up check: {reason}; running.")

    # If we are actually sending an email, authenticate early to fail fast
    service = None
    if not args.dry_run:
        logging.info("Authenticating with Gmail for delivery...")
        try:
            service = get_gmail_service()
        except Exception as e:
            logging.error(f"Gmail authentication failed: {e}")
            return

    # Votes sent from earlier digests feed today's scoring
    if service is not None:
        try:
            added = collect_votes(service)
            if added:
                logging.info(f"Recorded {added} vote(s) from your email.")
        except Exception as e:
            logging.error(f"Could not collect votes from email: {e}")

    logging.info("Fetching the latest astro-ph announcement from arXiv...")
    papers = fetch_daily_astroph_papers(debug=args.debug)

    note = None
    if papers is None:
        logging.error("Could not reach arXiv; nothing to screen.")
        if args.catch_up:
            logging.info("Sending nothing now; the next start will try again.")
            return
        note = ("The job could not reach arXiv today, even after retrying. Today's papers "
                "will be screened on the next run if arXiv's feed still lists them.")
    elif not papers:
        logging.info("No recent astro-ph papers found.")
        note = "No new astro-ph papers since the last report (arXiv does not announce on weekends)."
    else:
        logging.info(f"Found {len(papers)} papers to screen.")

    preface = missed_note(missed_days(last_sent))
    subject, text, html = build_digest(papers, note, vote_to=args.email, preface=preface)

    if args.dry_run:
        logging.info("\n--- DRY RUN OUTPUT ---\n")
        print(subject + "\n\n" + text)
        with open("last_digest.html", "w") as f:
            f.write(html)
        logging.info("HTML version saved to last_digest.html")
    else:
        logging.info(f"Sending email to {args.email}...")
        result = send_email(service, args.email, subject, text, html)
        if result:
            logging.info("Email sent successfully!")
            save_success()
            # Remember what was reported so the next run skips it
            if papers and not args.debug:
                mark_seen(papers)
        else:
            logging.error("Failed to send email.")


if __name__ == "__main__":
    main()
