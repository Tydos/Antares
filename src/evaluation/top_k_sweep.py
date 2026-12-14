"""Sweep top_k over a QA set and measure how retrieval quality changes with k."""

from src.evaluation.retrieval_metrics import aggregate_scores, score_retrieval
from src.evaluation.runner import MODES, _retrieve_chunks
from src.interfaces import DatabaseProtocol, EmbedderProtocol, RerankerProtocol

_RERANK_SUFFIX = "+rerank"


class PrecomputedEmbedder:
    """Embedder that serves vectors computed up front, so each question is embedded once."""

    def __init__(self, vectors_by_text: dict[str, list[float]]) -> None:
        self._vectors_by_text = vectors_by_text

    async def embed(self, texts: list[str], batch_size: int | None = None) -> list[list[float]]:
        """Return the stored vector for each text.

        Raises:
            KeyError: If a text was not embedded up front.
        """
        return [self._vectors_by_text[text] for text in texts]


def parse_variant(variant: str) -> tuple[str, bool]:
    """Split a variant label like ``hybrid+rerank`` into its search mode and rerank flag.

    Raises:
        ValueError: If the search mode is not one of the known modes.
    """
    use_rerank = variant.endswith(_RERANK_SUFFIX)
    mode = variant.removesuffix(_RERANK_SUFFIX)
    if mode not in MODES:
        raise ValueError(f"Unknown search mode {mode!r} in variant {variant!r}")
    return mode, use_rerank


def suggest_top_k(points: list[dict], tolerance: float) -> int | None:
    """Pick the smallest k whose recall is within ``tolerance`` of the best recall.

    Args:
        points: Rows with ``k`` and ``recall`` keys for one variant.
        tolerance: How far below the best recall still counts as good enough.

    Returns:
        The suggested k, or None when there are no points.
    """
    if not points:
        return None
    best_recall = max(point["recall"] for point in points)
    for point in sorted(points, key=lambda row: row["k"]):
        if point["recall"] >= best_recall - tolerance:
            return point["k"]
    return None


async def _score_variant_at_k(
    qa: list[dict],
    is_gold: bool,
    k: int,
    mode: str,
    use_rerank: bool,
    db: DatabaseProtocol,
    embedder: EmbedderProtocol,
    reranker: RerankerProtocol,
) -> dict:
    precision_scores: list[float] = []
    recall_scores: list[float] = []
    context_precision_scores: list[float] = []
    context_recall_scores: list[float] = []
    failed_questions = 0
    rerank_fallbacks = 0

    for item in qa:
        try:
            chunks = await _retrieve_chunks(
                item["question"], k, mode, use_rerank, db, embedder, reranker
            )
        except Exception:
            chunks = []
            failed_questions += 1

        if use_rerank and any("rerank_score" not in chunk for chunk in chunks):
            rerank_fallbacks += 1

        precision, recall, context_precision, context_recall = score_retrieval(
            chunks, item["references"], is_gold
        )
        precision_scores.append(precision)
        recall_scores.append(recall)
        context_precision_scores.append(context_precision)
        context_recall_scores.append(context_recall)

    summary = aggregate_scores(
        precision_scores, recall_scores, context_precision_scores, context_recall_scores
    )
    return {
        **summary,
        "k": k,
        "failed_questions": failed_questions,
        "rerank_fallbacks": rerank_fallbacks,
    }


async def sweep_top_k(
    qa: list[dict],
    is_gold: bool,
    k_values: list[int],
    variants: list[str],
    tolerance: float,
    db: DatabaseProtocol,
    embedder: EmbedderProtocol,
    reranker: RerankerProtocol,
) -> dict:
    """Run retrieval for every variant at every k and score it.

    Args:
        qa: Questions with ``question`` and ``references``, as from ``load_qa_file``.
        is_gold: True when references are full gold passages, False for keywords.
        k_values: The top_k values to try.
        variants: Labels such as ``hybrid`` or ``hybrid+rerank``.
        tolerance: Recall gap allowed when suggesting a k (see ``suggest_top_k``).
        db: Database used for chunk search.
        embedder: Embedding service; each question is embedded once in a single batch.
        reranker: Reranker used by ``+rerank`` variants.

    Returns:
        A dict with ``k_values`` and ``variants``; each variant holds its ``points``
        (one scored row per k) and its ``suggested_k``.

    Raises:
        ValueError: If ``qa`` or ``k_values`` is empty, or a variant is unknown.
    """
    if not qa:
        raise ValueError("The QA set is empty.")
    if not k_values:
        raise ValueError("No k values given.")
    parsed_variants = [(label, *parse_variant(label)) for label in variants]

    questions = sorted({item["question"] for item in qa})
    vectors = await embedder.embed(questions)
    cached_embedder = PrecomputedEmbedder(dict(zip(questions, vectors)))

    sorted_k_values = sorted(set(k_values))
    results: dict[str, dict] = {}
    for label, mode, use_rerank in parsed_variants:
        points = []
        for k in sorted_k_values:
            point = await _score_variant_at_k(
                qa, is_gold, k, mode, use_rerank, db, cached_embedder, reranker
            )
            points.append(point)
        results[label] = {
            "mode": mode,
            "rerank": use_rerank,
            "points": points,
            "suggested_k": suggest_top_k(points, tolerance),
        }

    return {"k_values": sorted_k_values, "variants": results}
