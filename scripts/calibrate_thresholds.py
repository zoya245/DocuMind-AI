"""
Threshold Calibration Script
=============================

Runs sets of known-relevant and known-irrelevant questions through the live
retrieval pipeline and logs the per-stage scores so you can pick a sensible
RRF_THRESHOLD and RERANK_THRESHOLD.

Usage (from repo root with venv active):
    cd backend
    ..\venv\Scripts\python.exe ..\scripts\calibrate_thresholds.py --user-id 1

Requirements:
    - Django app reachable (DB + embeddings loaded)
    - At least one document in 'ready' state for the given user
    - Ollama running if ENABLE_QUERY_EXPANSION=True (not needed for this script)

Output:
    A score table printed to stdout. Redirect to a file if you want to keep it:
        python scripts/calibrate_thresholds.py --user-id 1 > calibration_results.txt
"""
import argparse
import os
import sys

# ---------------------------------------------------------------------------
# Bootstrap Django so we can import models / services directly
# ---------------------------------------------------------------------------
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

import django
django.setup()

from rag.services.retrieval import (
    _get_embedding_model,
    _get_reranker,
    _vector_search,
    _bm25_search,
    _rrf_fuse,
    _rerank,
)
from rag.services.config import (
    VECTOR_TOP_K,
    BM25_TOP_K,
    RERANK_TOP_K,
    ENABLE_RERANKING,
)

# ---------------------------------------------------------------------------
# Question sets — edit these to match YOUR corpus
# ---------------------------------------------------------------------------

# Questions whose answers ARE present in the indexed documents
RELEVANT_QUESTIONS = [
    "Qu'est-ce que Mamba et quels sont ses avantages par rapport aux Transformers ?",
    "Quels sont les résultats expérimentaux de Mamba sur les benchmarks de langage ?",
    "Comment fonctionne le mécanisme de sélection dans Mamba ?",
    "Quelle est la complexité computationnelle de Mamba par rapport à l'attention ?",
    "Quels modèles de base ont été comparés dans les expériences sur Mamba ?",
    "Décrivez l'architecture SSM (State Space Model) utilisée dans Mamba.",
    "Quels sont les principaux défis des modèles Transformers que Mamba cherche à résoudre ?",
    "Quels datasets ont été utilisés pour entraîner et évaluer Mamba ?",
    "Quelles sont les performances de Mamba en inférence comparées aux Transformers ?",
    "Quel est le rôle du paramètre B dans l'équation d'état de Mamba ?",
    "Quelles applications au-delà du NLP sont discutées dans le contexte de Mamba ?",
    "Comment Mamba gère-t-il les séquences longues de manière efficace ?",
]

# Questions whose answers are NOT in the indexed documents
IRRELEVANT_QUESTIONS = [
    "Quel est le prix actuel du Bitcoin en euros ?",
    "Comment préparer un gâteau au chocolat ?",
    "Qui a gagné la Coupe du Monde de Football en 2022 ?",
    "Quels sont les meilleurs restaurants à Paris ?",
    "Comment fonctionne une voiture électrique ?",
    "Quels sont les symptômes de la grippe saisonnière ?",
    "Quelle est la capitale de l'Australie ?",
    "Comment apprendre à jouer de la guitare ?",
    "Quels sont les films les plus populaires de 2024 ?",
    "Comment fonctionne le moteur d'un avion à réaction ?",
    "Qu'est-ce que la blockchain et comment ça marche ?",
    "Quels sont les meilleurs exercices pour perdre du poids ?",
]


def run_calibration(user_id: int):
    print("=" * 70)
    print(f"THRESHOLD CALIBRATION  |  user_id={user_id}")
    print("=" * 70)

    all_rows = []

    def process_group(questions, label):
        print(f"\n{'─'*70}")
        print(f"  {label} ({len(questions)} questions)")
        print(f"{'─'*70}")
        print(f"  {'Question':<55} {'RRF_top1':>8} {'Rerank_top1':>11}")
        print(f"  {'─'*55} {'─'*8} {'─'*11}")

        model = _get_embedding_model()

        for q in questions:
            # Embed the question
            q_emb = model.encode([q], convert_to_numpy=True)[0].tolist()

            # Vector + BM25 retrieval
            vec_results = _vector_search(q_emb, user_id, VECTOR_TOP_K)
            bm25_results = _bm25_search(q, user_id, BM25_TOP_K)

            # RRF fusion
            fused = _rrf_fuse([vec_results, bm25_results], final_k=RERANK_TOP_K * 2)
            rrf_top1_score = fused[0].score if fused else 0.0

            # Cross-encoder reranking
            rerank_top1_score = None
            if ENABLE_RERANKING and fused:
                reranked = _rerank(q, fused, RERANK_TOP_K)
                rerank_top1_score = reranked[0].score if reranked else None

            rerank_str = f"{rerank_top1_score:>11.4f}" if rerank_top1_score is not None else f"{'N/A':>11}"
            q_short = q[:55] if len(q) <= 55 else q[:52] + "..."
            print(f"  {q_short:<55} {rrf_top1_score:>8.5f} {rerank_str}")

            all_rows.append({
                "label": label,
                "question": q,
                "rrf_top1": rrf_top1_score,
                "rerank_top1": rerank_top1_score,
            })

    process_group(RELEVANT_QUESTIONS, "RELEVANT")
    process_group(IRRELEVANT_QUESTIONS, "IRRELEVANT")

    # --- Summary statistics ---
    relevant_rrf = [r["rrf_top1"] for r in all_rows if r["label"] == "RELEVANT"]
    irrelevant_rrf = [r["rrf_top1"] for r in all_rows if r["label"] == "IRRELEVANT"]
    relevant_rerank = [r["rerank_top1"] for r in all_rows if r["label"] == "RELEVANT" and r["rerank_top1"] is not None]
    irrelevant_rerank = [r["rerank_top1"] for r in all_rows if r["label"] == "IRRELEVANT" and r["rerank_top1"] is not None]

    def stats(values):
        if not values:
            return "n/a"
        return f"min={min(values):.4f}  max={max(values):.4f}  mean={sum(values)/len(values):.4f}"

    print(f"\n{'='*70}")
    print("SCORE DISTRIBUTION SUMMARY")
    print(f"{'='*70}")
    print(f"\n  RRF fused scores (top-1 chunk):")
    print(f"    RELEVANT   : {stats(relevant_rrf)}")
    print(f"    IRRELEVANT : {stats(irrelevant_rrf)}")
    print(f"\n  Cross-encoder scores (top-1 after rerank):")
    print(f"    RELEVANT   : {stats(relevant_rerank)}")
    print(f"    IRRELEVANT : {stats(irrelevant_rerank)}")

    # --- Recommended thresholds ---
    if relevant_rrf and irrelevant_rrf:
        # Set threshold at midpoint between irrelevant max and relevant min (conservative)
        rrf_gap_mid = (max(irrelevant_rrf) + min(relevant_rrf)) / 2
        # Round to 3 decimal places
        rrf_suggested = round(rrf_gap_mid, 3)
    else:
        rrf_suggested = 0.0

    if relevant_rerank and irrelevant_rerank:
        rerank_gap_mid = (max(irrelevant_rerank) + min(relevant_rerank)) / 2
        rerank_suggested = round(rerank_gap_mid, 1)
    else:
        rerank_suggested = -2.0

    print(f"\n{'='*70}")
    print("SUGGESTED THRESHOLDS  (midpoint between irrelevant-max and relevant-min)")
    print(f"{'='*70}")
    print(f"    RRF_THRESHOLD    = {rrf_suggested}")
    print(f"    RERANK_THRESHOLD = {rerank_suggested}")
    print()
    print("  ⚠  These are starting points. Review the per-query scores above")
    print("     and back off if any relevant question falls below the threshold.")
    print(f"{'='*70}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Calibrate RRF_THRESHOLD and RERANK_THRESHOLD by scoring "
                    "known-relevant and known-irrelevant questions."
    )
    parser.add_argument(
        "--user-id",
        type=int,
        required=True,
        help="ID of the user whose indexed documents to query against.",
    )
    args = parser.parse_args()
    run_calibration(args.user_id)


if __name__ == "__main__":
    main()
