import json
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from llm_filter import BATCH_SIZE, _build_prompt, load_interests, score_papers


@pytest.fixture
def mock_papers():
    return [
        {"arxiv_id": "2405.00001v1", "title": "SN Ia Paper", "abstract": "Stuff", "authors": "A. B"},
        {"arxiv_id": "2405.00002v1", "title": "Galaxy Paper", "abstract": "Stuff", "authors": "C. D"},
    ]


def reply(text):
    return {"output": {"message": {"content": [{"text": text}]}}}


@pytest.fixture
def client():
    with patch("llm_filter.get_bedrock_client") as get_client:
        mock = MagicMock()
        get_client.return_value = mock
        yield mock


def test_score_papers(client, mock_papers):
    client.converse.return_value = reply(json.dumps([
        {"id": "2405.00001v1", "score": 9, "reason": "SN Ia distances"},
        {"id": "2405.00002v1", "score": 1, "reason": "galaxies"},
    ]))
    scores = score_papers(mock_papers, interests="SN Ia")
    assert scores == {
        "2405.00001": {"score": 9, "reason": "SN Ia distances"},
        "2405.00002": {"score": 1, "reason": "galaxies"},
    }


def test_score_papers_normalizes_ids_and_clamps(client, mock_papers):
    client.converse.return_value = reply(
        'Here you go:\n```json\n[{"id": "arXiv:2405.00001", "score": 12.4, "reason": "x"},'
        ' {"id": "2405.00002v2", "score": "bad"}]\n```'
    )
    scores = score_papers(mock_papers, interests="x")
    assert scores == {"2405.00001": {"score": 10, "reason": "x"}}


def test_score_papers_malformed_json(client, caplog, mock_papers):
    client.converse.return_value = reply('[{"id": "2405.00002"')
    assert score_papers(mock_papers, interests="x") == {}
    assert "Error decoding JSON" in caplog.text


@pytest.mark.parametrize(
    "error_instance",
    [
        ClientError({"Error": {"Code": "ThrottlingException", "Message": "Rate"}}, "Converse"),
        BotoCoreError(),
    ],
)
def test_score_papers_bedrock_error(client, caplog, error_instance, mock_papers):
    client.converse.side_effect = error_instance
    assert score_papers(mock_papers, interests="x") == {}
    assert "Bedrock API error" in caplog.text


def test_score_papers_batching(client):
    client.converse.side_effect = [
        reply('[{"id": "1", "score": 5, "reason": "a"}]'),
        reply('[{"id": "21", "score": 8, "reason": "b"}]'),
    ]
    papers = [
        {"arxiv_id": str(i), "title": f"Paper {i}", "abstract": "Stuff"}
        for i in range(1, BATCH_SIZE + 2)
    ]
    scores = score_papers(papers, interests="x")
    assert client.converse.call_count == 2
    assert set(scores) == {"1", "21"}


def test_prompt_includes_profile_and_authors(mock_papers):
    prompt = _build_prompt("NO esoteric dark energy", mock_papers)
    assert "NO esoteric dark energy" in prompt
    assert "Authors: A. B" in prompt


def test_repo_interest_profile_exists():
    assert "Not interested" in load_interests()


def test_load_examples_and_prompt(tmp_path):
    from llm_filter import load_examples
    path = tmp_path / "votes.csv"
    path.write_text(
        "date,arxiv_id,vote,title\n"
        "2026-11-01,1,Want,Old SN paper\n"
        "2026-12-11,2,skip,Neutrino   masses\n"
        "2026-12-11,3,Maybe,Lya forest\n"
    )
    examples = load_examples(str(path))
    assert examples == {"Want": ["Old SN paper"], "Maybe": ["Lya forest"], "Skip": ["Neutrino masses"]}
    prompt = _build_prompt("profile", [{"arxiv_id": "9", "title": "t", "abstract": "a"}], examples)
    assert "Not wanted (should score 0-3):\n- Neutrino masses" in prompt
    assert "<past_ratings>" in prompt


def test_prompt_without_examples(mock_papers):
    assert "past_ratings" not in _build_prompt("p", mock_papers, {"Want": [], "Maybe": [], "Skip": []})


def test_repo_votes_load():
    from llm_filter import load_examples
    assert load_examples()["Want"]


def test_load_examples_latest_vote_wins(tmp_path):
    from llm_filter import load_examples
    path = tmp_path / "votes.csv"
    path.write_text("date,arxiv_id,vote,title\n2026-12-11,1,Want,Paper one\n2026-12-12,1,Skip,Paper one\n2026-12-12,2,Skip,\n")
    assert load_examples(str(path)) == {"Want": [], "Maybe": [], "Skip": ["Paper one"]}
