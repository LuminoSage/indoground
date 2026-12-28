# Retrieval test

Recall@5: how often a document behind the gold answer is among the first 5 passages. 105 documents, 392 passages, snapshot 2026-12-29.

| Search | All items | periode | sumber | terkini | Every source found |
|---|---|---|---|---|---|
| Keywords (BM25) | 92.9% (52/56) | 77.8% (7/9) | 96.2% (25/26) | 95.2% (20/21) | 76.8% (43/56) |

Search by meaning is not measured yet: the passages have no vectors.

## Missed by keywords (bm25): 4

| Item | Wanted | Returned first |
|---|---|---|
| periode-0006 | goto-2026-q3, goto-records-another-quarter-of-net-profit-as | astra-2026-9m |
| periode-0007 | goto-2026-q3, goto-records-another-quarter-of-net-profit-as | astra-2026-9m |
| sumber-0002 | bi-inflasi-2023-terjaga-dalam-kisaran-sasaran | fiskal-kemenkeu-kinerja-perekonomian |
| terkini-0003 | bi-cpi-inflation-in-november-2026-remains, bi-rate-naik-25-bps-menjadi-6-25-memperkuat-2 | esdm-awali-desember-2026-harga-batu-bara |

Not counted, because no source is in the corpus: periode-0012, sumber-0001, sumber-0005, sumber-0007, sumber-0011, terkini-0001, terkini-0017, terkini-0018, terkini-0024.
