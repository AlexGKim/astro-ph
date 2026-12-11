import json
from unittest.mock import MagicMock, patch

from botocore.exceptions import BotoCoreError

from summarizer import summarize_paper

PAPER = {"title": "Test Title", "arxiv_id": "123"}


def reply(text):
    return {"output": {"message": {"content": [{"text": text}]}}}


@patch("summarizer.get_bedrock_client")
def test_summarize_paper(mock_get):
    client = MagicMock(); mock_get.return_value = client
    client.converse.return_value = reply("Sure:\n" + json.dumps({
        "tldr": "Did X.", "key_number": "H0 = 70 +/- 1", "why_it_matters": "SN Ia.",
        "methods": "Y.", "findings": "single finding", "caveats": "",
    }))
    s = summarize_paper(PAPER, "text", interests="SN Ia cosmology")
    assert s["tldr"] == "Did X."
    assert s["findings"] == ["single finding"]
    prompt = client.converse.call_args.kwargs["messages"][0]["content"][0]["text"]
    assert "SN Ia cosmology" in prompt


@patch("summarizer.get_bedrock_client")
def test_summarize_paper_unparseable_keeps_text(mock_get):
    client = MagicMock(); mock_get.return_value = client
    client.converse.return_value = reply("Not JSON at all")
    s = summarize_paper(PAPER, "text")
    assert s["methods"] == "Not JSON at all"


@patch("summarizer.get_bedrock_client")
def test_summarize_paper_error(mock_get):
    client = MagicMock(); mock_get.return_value = client
    client.converse.side_effect = BotoCoreError()
    assert "error" in summarize_paper(PAPER, "text")
