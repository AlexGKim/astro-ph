import argparse
import logging
from dotenv import load_dotenv
from email_client import get_gmail_service, send_email
from arxiv_fetcher import base_id, fetch_daily_astroph_papers, mark_seen
from llm_filter import MENTION_MIN, SUMMARY_MIN, score_papers
from pdf_processor import download_and_extract_text
from summarizer import summarize_paper
from watchlist import load_watchlist, watched_names

# Set up basic logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)

load_dotenv()

# At most this many full-text summaries per email; extra high scorers are listed instead.
MAX_SUMMARIES = 10


def abs_link(paper):
    return f"https://arxiv.org/abs/{base_id(paper['arxiv_id'])}"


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


def screen_and_report(papers):
    """Scores papers, summarizes the best and returns the Markdown report."""
    logging.info("Scoring papers with LLM...")
    scores = score_papers(papers)
    to_summarize, to_mention = rank_papers(papers, scores, load_watchlist())
    logging.info(
        f"{len(to_summarize)} papers to summarize, {len(to_mention)} to list: "
        f"{[p['arxiv_id'] for p in to_summarize]}"
    )

    summaries = []
    for paper in to_summarize:
        logging.info(f"Processing PDF for {paper['arxiv_id']}...")
        full_text = download_and_extract_text(paper["arxiv_id"])
        if not full_text:
            logging.warning(f"Could not extract text for {paper['arxiv_id']}")
            paper["reason"] += " (full text unavailable)"
            to_mention.insert(0, paper)
            continue
        logging.info(f"Summarizing {paper['arxiv_id']}...")
        summary = summarize_paper(paper, full_text)
        summaries.append(f"{summary}\n\n*Why it was picked (score {paper['score']}/10): {paper['reason']}*")

    report = "# Astro-ph Daily Summary\n\n"
    if not summaries and not to_mention:
        return report + f"None of today's {len(papers)} papers matched your research interests."
    if summaries:
        report += "\n\n---\n\n".join(summaries)
    else:
        report += "No paper scored high enough for a full summary today."
    if to_mention:
        report += "\n\n---\n\n## Also worth a look\n\n" + "\n".join(
            f"- [{p['title']}]({abs_link(p)}) (score {p['score']}): {p['reason']}"
            for p in to_mention
        )
    return report


def main():
    parser = argparse.ArgumentParser(description="Astro-ph Daily Summarizer")
    parser.add_argument(
        "--dry-run", action="store_true", help="Process but don't send final email"
    )
    parser.add_argument(
        "--email", type=str, required=True, help="Email address to send results to"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Debug mode: screen the whole latest announcement, ignoring which papers were already reported",
    )
    args = parser.parse_args()

    # If we are actually sending an email, authenticate early to fail fast
    service = None
    if not args.dry_run:
        logging.info("Authenticating with Gmail for delivery...")
        try:
            service = get_gmail_service()
        except Exception as e:
            logging.error(f"Gmail authentication failed: {e}")
            return

    logging.info("Fetching the latest astro-ph announcement from arXiv...")
    papers = fetch_daily_astroph_papers(debug=args.debug)

    final_report = ""

    if papers is None:
        logging.error("Could not reach arXiv; nothing to screen.")
        final_report = "# Astro-ph Daily Summary\n\nThe job could not reach arXiv today, even after retrying. Today's papers will be screened on the next run if arXiv's feed still lists them."
    elif not papers:
        logging.info("No recent astro-ph papers found.")
        final_report = "# Astro-ph Daily Summary\n\nNo new astro-ph papers since the last report (arXiv does not announce on weekends)."
    else:
        logging.info(f"Found {len(papers)} papers to screen.")
        final_report = screen_and_report(papers)

    if args.dry_run:
        logging.info("\n--- DRY RUN OUTPUT ---\n")
        print(final_report)
    else:
        logging.info(f"Sending email to {args.email}...")
        result = send_email(
            service, args.email, "Your Astro-ph Daily Summary", final_report
        )
        if result:
            logging.info("Email sent successfully!")
            # Remember what was reported so the next run skips it
            if papers and not args.debug:
                mark_seen(papers)
        else:
            logging.error("Failed to send email.")


if __name__ == "__main__":
    main()
