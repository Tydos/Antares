#!/usr/bin/env python3
"""Sweep top_k over a gold set and write a JSON result plus an HTML recall chart.

Usage (from project root):
    python tests/retriever-evaluation/sweep_top_k.py
    python tests/retriever-evaluation/sweep_top_k.py --qa path/to/gold_set.json --k 1,3,5,10
    python tests/retriever-evaluation/sweep_top_k.py --variants hybrid,hybrid+rerank
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.config import settings  # noqa: E402
from src.evaluation.runner import gold_set_hash, load_qa_file  # noqa: E402
from src.evaluation.top_k_chart import render_sweep_html  # noqa: E402
from src.evaluation.top_k_sweep import sweep_top_k  # noqa: E402
from src.inference.embeddings import HuggingFaceEmbeddingService  # noqa: E402
from src.inference.reranker import HuggingFaceReranker  # noqa: E402
from src.storage.database import DBManager  # noqa: E402


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qa", default=settings.eval_gold_set_path, help="Gold set or QA file")
    parser.add_argument("--k", default=None, help="Comma-separated k values, e.g. 1,3,5,10")
    parser.add_argument("--variants", default=None, help="Comma-separated, e.g. hybrid,keyword")
    parser.add_argument("--out-dir", default=settings.eval_sweep_out_dir)
    return parser.parse_args()


def _split(text: str | None) -> list[str]:
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def _build_notes(qa_count: int, is_gold: bool, variants: list[str]) -> list[str]:
    notes = [f"{qa_count} questions ({'gold passages' if is_gold else 'keywords'})."]
    if any(variant.endswith("+rerank") for variant in variants):
        notes.append(
            f"Rerank pool is top_k x {settings.rerank_candidate_multiplier}, capped at "
            f"{settings.rerank_max_candidates}, so above k="
            f"{settings.rerank_max_candidates // settings.rerank_candidate_multiplier} "
            "the reranker sees a relatively smaller pool."
        )
    return notes


async def _main() -> int:
    args = _parse_args()
    qa_path = Path(args.qa)
    if not qa_path.exists():
        print(f"QA file not found: {qa_path}. Generate a gold set first.")
        return 1

    qa, is_gold = load_qa_file(qa_path)
    k_values = [int(k) for k in _split(args.k)] or settings.eval_sweep_k_values
    k_values = [k for k in k_values if 1 <= k <= settings.query_top_k_max]
    variants = _split(args.variants) or settings.eval_sweep_variants
    print(f"Sweeping {len(qa)} questions over k={k_values} for {variants}")

    try:
        result = await sweep_top_k(
            qa,
            is_gold,
            k_values,
            variants,
            settings.eval_sweep_knee_tolerance,
            DBManager.create(),
            HuggingFaceEmbeddingService(),
            HuggingFaceReranker(),
        )
    except Exception as exc:
        print(f"Sweep failed: {type(exc).__name__}: {exc}")
        return 1
    result["qa_path"] = str(qa_path)
    result["qa_hash"] = gold_set_hash(qa_path)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"sweep-{stamp}.json"
    html_path = out_dir / f"sweep-{stamp}.html"
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    notes = _build_notes(len(qa), is_gold, variants)
    html_path.write_text(render_sweep_html(result, "Recall by top_k", notes), encoding="utf-8")

    for label, variant in result["variants"].items():
        recalls = ", ".join(f"k{p['k']}={p['recall']:.0%}" for p in variant["points"])
        print(f"{label:<16} suggested k={variant['suggested_k']}  ({recalls})")
        fallbacks = sum(p["rerank_fallbacks"] for p in variant["points"])
        if fallbacks:
            print(f"  warning: reranker fell back to search order {fallbacks} times")
    print(f"Wrote {json_path} and {html_path}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
