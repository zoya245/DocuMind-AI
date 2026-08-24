"""
Retrieval Evaluation Script — Recall@K
=======================================

Measures recall@4 and recall@8 for hybrid, vector, and bm25 retrieval modes
against a hand-labeled question set derived from the indexed corpus.

Usage (from repo root):
    cd backend
    ..\venv\Scripts\python.exe ..\evaluate_retrieval.py --user-id 1
    ..\venv\Scripts\python.exe ..\evaluate_retrieval.py --user-id 1 --top-k 4 8 12

The script writes results to ../EVAL_RESULTS.md (relative to backend/).

Hand-labeling instructions:
    Each entry in LABELED_QA below needs the chunk IDs that contain the answer.
    To find chunk IDs, run this Django shell command while the DB is running:
        python manage.py shell
        from rag.models import Chunk
        for c in Chunk.objects.filter(document__owner_id=1)[:5]:
            print(c.id, c.position, c.text[:120])

    Then search for the answer text and note the chunk ID(s).
    If you cannot find the right chunks, mark chunk_ids=[] to skip that question.
"""

import argparse
import os
import sys
from datetime import datetime

# ---------------------------------------------------------------------------
# Bootstrap Django
# ---------------------------------------------------------------------------
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))

import django
django.setup()

from rag.services.retrieval import (
    _get_embedding_model,
    _vector_search,
    _bm25_search,
    _rrf_fuse,
    _rerank,
    retrieve_relevant_chunks,
)
from rag.services.config import VECTOR_TOP_K, BM25_TOP_K, ENABLE_RERANKING, RERANK_TOP_K

# ---------------------------------------------------------------------------
# Labeled QA set
# ---------------------------------------------------------------------------
# Each entry: question text + list of chunk IDs that contain the correct answer.
# chunk_ids=[] means the question is skipped (label not yet determined).
#
# How these questions were chosen:
#   - Based on the PFE corpus (pfe_mohamed_belassal.pdf — a thesis on Mamba / SSMs)
#   - Questions were crafted to have specific, locatable answers in the document
#   - Chunk IDs must be filled in by running:
#       python manage.py shell -c "
#       from rag.models import Chunk
#       for c in Chunk.objects.filter(document__owner_id=1).order_by('position')[:20]:
#           print(f'ID={c.id} pos={c.position}: {c.text[:100]}')
#       "
#   - Set CHUNK_IDS_RESOLVED=True below once all IDs are filled in

CHUNK_IDS_RESOLVED = False  # Set to True after filling in actual chunk IDs

LABELED_QA = [
    # --- Questions whose answers are in the corpus ---
    {
        "id": "Q01",
        "question": "Qu'est-ce que Mamba et quels sont ses avantages par rapport aux Transformers ?",
        "chunk_ids": [],  # TODO: fill in after DB inspection
        "note": "Definition and advantages of Mamba — should be in intro/abstract chunks",
    },
    {
        "id": "Q02",
        "question": "Comment fonctionne le mécanisme de sélection sélective dans les SSM Mamba ?",
        "chunk_ids": [],
        "note": "Selective scan mechanism — core technical section",
    },
    {
        "id": "Q03",
        "question": "Quels sont les résultats expérimentaux de Mamba sur les benchmarks de langage ?",
        "chunk_ids": [],
        "note": "Benchmark results table — results/evaluation section",
    },
    {
        "id": "Q04",
        "question": "Quelle est la complexité en mémoire et en temps de Mamba par rapport à l'attention ?",
        "chunk_ids": [],
        "note": "Complexity analysis section",
    },
    {
        "id": "Q05",
        "question": "Quels datasets ont été utilisés pour entraîner et évaluer Mamba ?",
        "chunk_ids": [],
        "note": "Dataset section in experiments",
    },
    {
        "id": "Q06",
        "question": "Décrivez l'architecture SSM (State Space Model) de base utilisée dans Mamba.",
        "chunk_ids": [],
        "note": "SSM background / architecture section",
    },
    {
        "id": "Q07",
        "question": "Quelles sont les performances de Mamba en termes de vitesse d'inférence ?",
        "chunk_ids": [],
        "note": "Inference speed / hardware-aware algorithm section",
    },
    {
        "id": "Q08",
        "question": "Comment Mamba gère-t-il les longues séquences de manière efficace ?",
        "chunk_ids": [],
        "note": "Long-context handling — linear scaling claim",
    },
    {
        "id": "Q09",
        "question": "Quels sont les principaux paramètres du modèle Mamba (B, C, delta) ?",
        "chunk_ids": [],
        "note": "Mathematical formulation section",
    },
    {
        "id": "Q10",
        "question": "Quelles applications au-delà du NLP sont explorées avec Mamba ?",
        "chunk_ids": [],
        "note": "Application domains — audio, genomics etc.",
    },
    {
        "id": "Q11",
        "question": "Quel est l'algorithme hardware-aware de Mamba et pourquoi est-il important ?",
        "chunk_ids": [],
        "note": "Hardware-aware selective scan section",
    },
    {
        "id": "Q12",
        "question": "Quelles sont les limitations identifiées de Mamba dans le document ?",
        "chunk_ids": [],
        "note": "Limitations / future work section",
    },
    {
        "id": "Q13",
        "question": "Comment les auteurs évaluent-ils la qualité de génération de texte de Mamba ?",
        "chunk_ids": [],
        "note": "Generation quality evaluation metrics",
    },
    {
        "id": "Q14",
        "question": "Quelle est la relation entre Mamba et les modèles RWKV ou RetNet ?",
        "chunk_ids": [],
        "note": "Related work section — comparison with other linear-time models",
    },
    {
        "id": "Q15",
        "question": "Quels sont les hyperparamètres utilisés pour entraîner Mamba dans les expériences ?",
        "chunk_ids": [],
        "note": "Training details / hyperparameters section",
    },
]


def retrieve_mode(question: str, user_id: int, mode: str, top_k: int) -> list[int]:
    """Run retrieval in the specified mode and return chunk IDs in ranked order."""
    model = _get_embedding_model()
    q_emb = model.encode([question], convert_to_numpy=True)[0].tolist()

    if mode == "hybrid":
        vec = _vector_search(q_emb, user_id, VECTOR_TOP_K)
        bm25 = _bm25_search(question, user_id, BM25_TOP_K)
        fused = _rrf_fuse([vec, bm25], final_k=top_k * 2)
        if ENABLE_RERANKING and len(fused) > 1:
            results = _rerank(question, fused, top_k)
        else:
            results = fused[:top_k]
    elif mode == "bm25":
        results = _bm25_search(question, user_id, top_k)
    else:  # vector
        results = _vector_search(q_emb, user_id, top_k)

    return [r.chunk.id for r in results]


def recall_at_k(retrieved_ids: list[int], relevant_ids: list[int]) -> float:
    """Fraction of relevant chunks that appear in the retrieved list."""
    if not relevant_ids:
        return 0.0
    hits = sum(1 for rid in relevant_ids if rid in retrieved_ids)
    return hits / len(relevant_ids)


def run_evaluation(user_id: int, k_values: list[int]):
    labeled = [q for q in LABELED_QA if q["chunk_ids"]]

    if not labeled:
        print("\n⚠  No chunk IDs have been filled in yet.")
        print("   Edit LABELED_QA in evaluate_retrieval.py to add chunk IDs.")
        print("   Run this to inspect chunks:")
        print(f"     cd backend && python manage.py shell -c \"")
        print(f"     from rag.models import Chunk")
        print(f"     for c in Chunk.objects.filter(document__owner_id={user_id}).order_by('position')[:30]:")
        print(f"         print(f'ID={{c.id}} pos={{c.position}}: {{c.text[:100]}}')\"")
        print()
        print("Generating SKELETON results table (all zeros) for reference...")
        labeled = LABELED_QA  # Use all questions for skeleton output
        skeleton_mode = True
    else:
        skeleton_mode = False

    modes = ["hybrid", "vector", "bm25"]
    # results[mode][k] = list of recall scores
    results = {m: {k: [] for k in k_values} for m in modes}

    total = len(labeled)
    print(f"\nEvaluating {total} questions across {len(modes)} modes × {len(k_values)} k values...")

    for i, qa in enumerate(labeled, 1):
        print(f"  [{i}/{total}] {qa['id']}: {qa['question'][:60]}...")
        for mode in modes:
            for k in k_values:
                if skeleton_mode:
                    results[mode][k].append(0.0)
                else:
                    retrieved = retrieve_mode(qa["question"], user_id, mode, k)
                    score = recall_at_k(retrieved, qa["chunk_ids"])
                    results[mode][k].append(score)

    # --- Build output table ---
    header_k = "  ".join(f"recall@{k:2d}" for k in k_values)
    header = f"  {'Mode':<8}  {header_k}"
    divider = "  " + "-" * (len(header) - 2)

    table_lines = [header, divider]
    for mode in modes:
        scores = "  ".join(
            f"  {sum(results[mode][k])/len(results[mode][k]):.3f}  " if results[mode][k] else "   N/A   "
            for k in k_values
        )
        table_lines.append(f"  {mode:<8}  {scores}")

    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    note = "(skeleton — no chunk IDs labeled yet)" if skeleton_mode else f"({total} labeled questions)"

    md_content = f"""# Retrieval Evaluation Results

Generated: {timestamp}  
User ID: {user_id}  
Questions: {total} {note}  
Modes: hybrid (vector + BM25 + RRF + rerank), vector only, BM25 only

## Recall@K by Retrieval Mode

```
{chr(10).join(table_lines)}
```

## Methodology

- **Labeled set**: {total} questions hand-labeled with the IDs of chunks expected in the top-k results
- **Recall@k**: fraction of labeled relevant chunks that appear in the top-k retrieved results
- **Hybrid**: vector search + BM25 + RRF fusion + cross-encoder reranking (full pipeline)
- **Vector**: cosine similarity via pgvector HNSW index only
- **BM25**: PostgreSQL tsvector full-text search only

## Notes

- Run `evaluate_retrieval.py --user-id <id>` to regenerate after reindexing or threshold changes
- Scores should be stable across runs (no randomness in the retrieval pipeline)
- If hybrid recall is lower than vector-only, check RRF_THRESHOLD / RERANK_THRESHOLD settings
"""

    # Write to EVAL_RESULTS.md at repo root (one level up from backend/)
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "EVAL_RESULTS.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    print(f"\n{'='*60}")
    print("RECALL@K RESULTS")
    print(f"{'='*60}")
    for line in table_lines:
        print(line)
    print(f"\nResults written to: {out_path}")
    if skeleton_mode:
        print("\n⚠  These are placeholder zeros. Fill in chunk_ids in evaluate_retrieval.py.")


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate retrieval recall@k for hybrid, vector, and BM25 modes."
    )
    parser.add_argument(
        "--user-id",
        type=int,
        required=True,
        help="ID of the user whose indexed documents to evaluate against.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        nargs="+",
        default=[4, 8],
        help="Values of k to evaluate recall@k for (default: 4 8).",
    )
    args = parser.parse_args()
    run_evaluation(args.user_id, args.top_k)


if __name__ == "__main__":
    main()
