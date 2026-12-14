"""Tests for the top_k sweep and its HTML chart."""

import pytest

from src.evaluation.top_k_chart import render_sweep_html
from src.evaluation.top_k_sweep import parse_variant, suggest_top_k, sweep_top_k

_GOLD_TEXT = "The Transformer uses scaled dot-product attention for all layers."
_FILLER = [f"Unrelated filler passage number {i} about databases." for i in range(5)]


class _FakeEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts, batch_size=None):
        self.calls += 1
        return [[0.0] for _ in texts]


class _FakeDB:
    """Returns the gold chunk at rank 3, so recall jumps from 0 to 1 at k=3."""

    def search_chunks(self, query_vector, query_text="", k=5, filenames=None, search_mode=""):
        ranked = _FILLER[:2] + [_GOLD_TEXT] + _FILLER[2:]
        return [{"content": text} for text in ranked[:k]]


class _FakeReranker:
    async def rerank(self, query, chunks, top_k):
        return chunks[:top_k]


_QA = [{"question": "What attention does the Transformer use?", "references": [_GOLD_TEXT]}]


def test_parse_variant():
    assert parse_variant("hybrid") == ("hybrid", False)
    assert parse_variant("keyword+rerank") == ("keyword", True)
    with pytest.raises(ValueError):
        parse_variant("fuzzy")


def test_suggest_top_k_picks_smallest_k_near_best():
    points = [{"k": 1, "recall": 0.5}, {"k": 5, "recall": 0.89}, {"k": 10, "recall": 0.9}]
    assert suggest_top_k(points, tolerance=0.02) == 5
    assert suggest_top_k([], tolerance=0.02) is None


@pytest.mark.asyncio
async def test_sweep_embeds_once_and_recall_rises_with_k():
    embedder = _FakeEmbedder()
    result = await sweep_top_k(
        _QA, True, [5, 1, 3], ["semantic"], 0.02, _FakeDB(), embedder, _FakeReranker()
    )
    points = result["variants"]["semantic"]["points"]
    assert embedder.calls == 1
    assert result["k_values"] == [1, 3, 5]
    assert [p["recall"] for p in points] == [0.0, 1.0, 1.0]
    assert result["variants"]["semantic"]["suggested_k"] == 3


@pytest.mark.asyncio
async def test_sweep_rejects_empty_qa():
    with pytest.raises(ValueError):
        await sweep_top_k([], True, [1], ["hybrid"], 0.02, _FakeDB(), _FakeEmbedder(), None)


@pytest.mark.asyncio
async def test_render_sweep_html_has_chart_and_table():
    result = await sweep_top_k(
        _QA,
        True,
        [1, 3],
        ["semantic", "hybrid+rerank"],
        0.02,
        _FakeDB(),
        _FakeEmbedder(),
        _FakeReranker(),
    )
    page = render_sweep_html(result, "Recall <by> top_k", ["a note"])
    assert page.startswith("<!DOCTYPE html>")
    assert "<svg" in page and "<table>" in page
    assert "Recall &lt;by&gt; top_k" in page
    assert 'stroke-dasharray="6 4"' in page


class _ScoringReranker:
    async def rerank(self, query, chunks, top_k):
        return [{**chunk, "rerank_score": 1.0} for chunk in chunks[:top_k]]


@pytest.mark.asyncio
async def test_sweep_counts_rerank_fallbacks():
    fallback = await sweep_top_k(
        _QA, True, [3], ["semantic+rerank"], 0.02, _FakeDB(), _FakeEmbedder(), _FakeReranker()
    )
    scored = await sweep_top_k(
        _QA, True, [3], ["semantic+rerank"], 0.02, _FakeDB(), _FakeEmbedder(), _ScoringReranker()
    )
    assert fallback["variants"]["semantic+rerank"]["points"][0]["rerank_fallbacks"] == 1
    assert scored["variants"]["semantic+rerank"]["points"][0]["rerank_fallbacks"] == 0
