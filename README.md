# Astro-ph Daily Summarizer

An automated Python script that reads arXiv's latest `astro-ph` announcement, uses Amazon Bedrock LLMs to filter papers matching your specific research interests, downloads and extracts the full text from the relevant PDFs, summarizes them, and sends you a clean Markdown report via email.

## Features
- **Automated Ingestion**: Reads the arXiv astro-ph RSS feed (https://rss.arxiv.org/rss/astro-ph), which lists every new paper and cross-list in the latest announcement. Papers already reported are remembered in `seen_ids.json`, so weekend runs do not repeat Friday's papers. Network requests to arXiv retry with growing waits on rate limits (403/429) and outages.
- **Smart Filtering**: Uses Amazon Bedrock (Claude Haiku) to score each paper 0-10 against your interest profile, plus an always-include author watchlist.
- **Full-Text Context**: Automatically downloads the PDF of matching papers and extracts the text using PyMuPDF.
- **Expert Summarization**: Uses Amazon Bedrock (Claude Sonnet) to summarize the *full text* of each top paper: a TL;DR, the key number, why it matters to you (from `interests.md`), then methods, findings and caveats.
- **Delivery**: Emails an HTML digest (with a plain-text fallback) through Gmail: an at-a-glance table, one card per summarized paper, and an "Also worth a look" list. `--dry-run` saves the HTML to `last_digest.html`.

## Prerequisites
- Python 3.10+
- [AWS Account](https://aws.amazon.com/) with Bedrock access (specifically Anthropic Claude models enabled).
- [Google Cloud Console Project](https://console.cloud.google.com/) with the Gmail API enabled (for sending emails).

## Setup & Installation

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure AWS Credentials**:
   Create a `.env` file in the root of the project and add your AWS credentials. Ensure your AWS user has permissions to invoke Bedrock models:
   ```env
   AWS_ACCESS_KEY_ID="your_aws_access_key_here"
   AWS_SECRET_ACCESS_KEY="your_aws_secret_key_here"
   ```

3. **Set up Gmail API Credentials**:
   - Go to the [Google Cloud Console](https://console.cloud.google.com/).
   - Enable the **Gmail API** for your project.
   - Go to **Credentials** > **Create Credentials** > **OAuth client ID**.
   - Choose **Desktop app** as the application type.
   - Download the resulting JSON file and save it in the root of this project as `credentials.json`.

## Customizing Your Interests

- `interests.md` is the interest profile the filter reads on every run: core interests, secondary interests, and what you are *not* interested in. Edit it in plain language.
- `watchlist.txt` lists authors and collaborations whose papers are always summarized, whatever their score (one name per line, as arXiv shows it).

Claude Haiku scores every paper from 0 to 10 with a one-line reason (logged in `astro-ph-cron.log`). Papers scoring 7+ (and watchlist papers) get full-text summaries, up to 10 a day; papers scoring 4-6 are listed under "Also worth a look". The thresholds are `SUMMARY_MIN` and `MENTION_MIN` in `src/llm_filter.py`.

## Usage

Run the orchestrator script:

```bash
PYTHONPATH=src python src/main.py --email your.email@example.com
```

### First Run (Authentication)
The very first time you run the script without `--dry-run`, it will open a browser window asking you to authorize the app with your Google account. Once authorized, it will generate a `token.json` file. Subsequent runs (e.g., via `cron`) will use this token silently to send the emails.

### Command Line Options
- `--email` (required): The destination email address to send the final summary report.
- `--dry-run` (optional): Process everything and print the final report to the console, but **do not** send the final email.
- `--debug` (optional): Screen the whole latest announcement, ignoring which papers were already reported, and do not update `seen_ids.json`.

Example for testing without sending an email:
```bash
PYTHONPATH=src python src/main.py --email your.email@example.com --dry-run
```

## Automated Scheduling (macOS launchctl)

To run this script automatically on a daily schedule via macOS `launchctl`, the plist is kept in the repo at `launchd/com.akim.astroph.plist`; copy it to `~/Library/LaunchAgents/` before loading.

**To activate the daily job:**
```bash
launchctl load ~/Library/LaunchAgents/com.akim.astroph.plist
```

**To deactivate:**
```bash
launchctl unload ~/Library/LaunchAgents/com.akim.astroph.plist
```

**To check status:**
```bash
launchctl list com.akim.astroph
```

**To manually trigger a run:**
```bash
launchctl start com.akim.astroph
```

**To reload after config changes:**
```bash
launchctl unload ~/Library/LaunchAgents/com.akim.astroph.plist
launchctl load ~/Library/LaunchAgents/com.akim.astroph.plist
```

The job runs daily at **02:00 local time** (launchd uses the Mac's time zone), after arXiv's 20:00 ET announcement. Output is logged to `astro-ph-cron.log`.

**Missed runs.** launchd also starts the job at login/boot and every hour, with `--catch-up`. That flag makes the script quit at once if today's digest already went out (recorded in `last_run.json`), so a run missed while the Mac was off, asleep or offline happens at the next start, and no day gets two emails. A catch-up start before 02:00 waits for the 02:00 run unless a whole day was missed. If arXiv or Gmail can't be reached, nothing is sent or recorded and the next hourly start tries again. When days were missed, the email says which; arXiv's feed only holds the latest announcement, so papers announced in between are not backfilled.

## Testing

To run the unit tests, ensure you are in the project root and run:
```bash
PYTHONPATH=src pytest -v
```
