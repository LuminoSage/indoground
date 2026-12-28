# Retrieval test

Recall@5: how often a document behind the gold answer is among the first 5 passages. 105 documents, 392 passages, snapshot 2026-12-29.

| Search | All items | periode | sumber | terkini | Every source found |
|---|---|---|---|---|---|
| Keywords (BM25) | 92.9% (52/56) | 77.8% (7/9) | 96.2% (25/26) | 95.2% (20/21) | 76.8% (43/56) |
| Meaning (bge-m3) | 100.0% (56/56) | 100.0% (9/9) | 100.0% (26/26) | 100.0% (21/21) | 89.3% (50/56) |
| Both (fused) | 100.0% (56/56) | 100.0% (9/9) | 100.0% (26/26) | 100.0% (21/21) | 82.1% (46/56) |

## Missed by both (fused): 0


Not counted, because no source is in the corpus: periode-0012, sumber-0001, sumber-0005, sumber-0007, sumber-0011, terkini-0001, terkini-0017, terkini-0018, terkini-0024.
