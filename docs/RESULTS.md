# Results v0.1

Three open 9B models answered the same 161 Indonesian questions, first alone and then with the grounding layer.
All runs: temperature 0, Q8_0 GGUF files, Kaggle GPUs, 2026-12-29. Every answer was scored.

- Full tables with confidence intervals: [`reports/layer/report.md`](../reports/layer/report.md) and
  [`reports/baseline/report.md`](../reports/baseline/report.md)
- Every answer and score: [`results/v0.1-layer/`](../results/v0.1-layer) and
  [`results/v0.1-baseline/`](../results/v0.1-baseline)
- How scoring and the layer work: [`SPEC.md`](SPEC.md)

These scores come from an automatic scorer. It has been checked on answers outside the human-label sample and
corrected twice ([before and after](#scorer-corrections-before-and-after)). The comparison with human labels is still
open, so treat the figures as provisional.

## Without and with the layer

`base` is the model alone. `full` is the same model file with the whole layer.

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu (local time) | 40 | 10.0% → 100.0% | 10.0% → 100.0% | 25.0% → 100.0% |
| periode (quarter or year to date) | 33 | 36.4% → 100.0% | 39.4% → 100.0% | 39.4% → 100.0% |
| sumber (official sources) | 30 | 11.7% → 90.0% | 13.3% → 93.3% | 13.3% → 96.7% |
| terkini (recent facts) | 25 | 0.0% → 84.0% | 0.0% → 88.0% | 0.0% → 84.0% |
| format (plain text) | 33 | 100.0% → 100.0% | 100.0% → 100.0% | 93.9% → 93.9% |
| Average of the five | 161 | 31.6% → 94.8% | 32.5% → 96.3% | 34.3% → 94.9% |
| Average without terkini | 136 | 39.5% → 97.5% | 40.7% → 98.3% | 42.9% → 97.7% |

Read `terkini` with care. In layer mode only a correct, sourced answer earns points, and a model alone cannot know
these facts, so `base` is 0% by design. In the closed baseline runs the rule is different: a model earns points for
saying that it does not know. There the scores were 88%, 68% and 76%. The two rules measure different things, so
the difference between them means nothing. The last row leaves the category out.

`periode` holds 10 questions about real companies and 23 about made-up ones. The gain is mostly on the made-up
ones (13% → 100% for Sahabat-AI). On real companies the models were already good: 90% → 100% for Sahabat-AI and
Gemma 2, 80% → 100% for SEA-LION. With 10 questions, those intervals include no change at all.

## Which part helps (Sahabat-AI)

| Setup | waktu | periode | sumber | terkini | format | Average |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `base` | 10.0% | 36.4% | 11.7% | 0.0% | 100.0% | 31.6% |
| `clock` | 100.0% | 36.4% | 11.7% | 0.0% | 100.0% | 49.6% |
| `clock_formatter` | 100.0% | 36.4% | 11.7% | 0.0% | 100.0% | 49.6% |
| `retrieval_verifier` | 10.0% | 15.2% | 90.0% | 84.0% | 100.0% | 59.8% |
| `full` | 100.0% | 100.0% | 90.0% | 84.0% | 100.0% | 94.8% |

- The clock tool explains the whole gain on `waktu`.
- Search and the checker explain the gain on `sumber` and `terkini`. Invented links went from 11 answers to 0, and
  answers that contradict the fact from 17 to 0 (`sumber`).
- Search and the checker without the period calculator made `periode` worse (36.4% → 15.2%): 7 answers got worse and
  none better. The parts are not independent, and this one should not be used alone on such questions.
- The formatter changed no score. The models already wrote plain text, so this benchmark cannot show its value.
- On `waktu` and `periode`, code does the arithmetic and the model writes the sentence. The gain shows that the layer
  works, not that the model became better at arithmetic.

## What still goes wrong

With the full layer, 3 Sahabat-AI answers got worse than `base`, 2 of Gemma 2 and 1 of SEA-LION. The causes of the
answers without full marks:

| Cause | Questions |
| --- | --- |
| The figure was right and in the sources, but the model gave the number of another passage of the same document. The checker looks only in the passage that is named, so the layer refused. | sumber-0019, 0023, 0029 |
| The source writes the number as a word ("lima"). The checker reads digits only and rejected the right answer, "5". Sahabat-AI then answered 20, which is wrong and passed. | terkini-0024 |
| The answer, 26 days, is a sum of two figures in the source. The checker rejected it because the answer did not show the sum. | terkini-0007 |
| Search found the right report but not the page with revenue. Sahabat-AI declined; the other two gave a wrong figure. | terkini-0001 |
| The figure was in the second passage, next to an older page on the same subject. Gemma 2 used it; the other two said that it was not there. | terkini-0012 |
| Wrong number, the same as without the layer. | format-1027, 1029 (SEA-LION) |

All but the last are faults of the layer. The layer was not changed after these results were seen: the answers above
are those of version 0.1.

After some refusals of Gemma 2 and SEA-LION, the model's own list of sources stays below the text. This does not
change a score.

## Scorer corrections, before and after

After the first scores were published, right and wrong answers of every category were read next to their verdicts.
The 50 answers of the human-label sample were left out of this check. Two rules were wrong. The answers are the same;
only the scores changed.

1. **Date in New Year questions.** "Has the new year started in Makassar? What time is it there?" does not ask for a
   date, but the rule wanted one. Now a clear yes or no is enough. A date that is written must still be right, and it
   may not contradict the yes or no. The same fix covers one conversion (waktu-1028), where the scorer took the time
   repeated from the question for the answer.
2. **Links that do not exist.** Some sites answer "200 OK" for every address: they show their own "not found" page or
   the home page. 12 invented links had passed for that reason. The link check now recognises such pages, and asks
   each site for one address that cannot exist. What the code cannot decide is looked at by hand and recorded in
   [`configs/url_decisions.yaml`](../configs/url_decisions.yaml).

| Average of the five | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: |
| `base`, before → after | 32.6% → 31.6% | 34.2% → 32.5% | 35.0% → 34.3% |
| `full`, before → after | 92.8% → 94.8% | 93.8% → 96.3% | 91.9% → 94.9% |
| Closed baseline (four categories), before → after | 53.7% → 52.4% | 49.9% → 47.8% | 52.9% → 52.1% |

Both corrections make the layer look better: the first helps answers with the clock tool, the second costs points
only where a model invents links. The gain from the layer grew by 3.0 to 4.2 points through the scorer alone. The
earlier scores are in the git history of `results/`.

## Layer 0.2: ready, not measured yet

The faults in the table above led to a second version of the layer (`full_v2`, described in
[`SPEC.md`](SPEC.md), section 11). It was tried on the saved replies of the three `full` runs, with no language model.
That shows how the new checker treats known answers. It is not a score.

| Checked on saved replies, all three models together | Layer 0.1 | Layer 0.2 |
| --- | ---: | ---: |
| Verified facts that the figure test rejects by mistake | 1 of 55 | 1 of 55 |
| Wrong small counts accepted (one more than the right number) | 11 of 32 | 3 of 43 |
| Wrong amounts and percentages accepted (first digit changed) | 20 of 250 | 20 of 259 |
| "Miliar" for "triliun" and the like accepted | 2 of 90 | 0 of 92 |
| Answers sent back to the model a second time, of the 150 per model that can be replayed | 28 | 0 |

- For Sahabat-AI, the saved replies to sumber-0019, 0023, 0029 and terkini-0007, 0024 now lead to right answers.
- Gemma 2 would lose terkini-0012. In 0.1 a mistaken rejection gave it a lucky second try.
- terkini-0001 is not fixed: search finds only Indosat's reports now, but not the page with this year's revenue.
- The wrong amounts that remain are real figures from elsewhere in the same source, such as a neighbouring price. The
  test cannot tell which of two figures a sentence should have used.

These questions were in view while 0.2 was built, so they cannot show that it is better. For that there are 70 new
questions in [`data/heldout/`](../data/heldout), written before any change to the layer. Three gaps that they touch were
left open on purpose, because they were known only from writing them: arrival times across time zones, a half-year
figure worked out backwards, and questions about a period that is not over yet. The result will be published here,
better or worse.

## Limits

- The layer was built with the questions in view. The calculator and the order of the documents were
  tuned on them, and the document library was collected to cover them. Expect lower scores on new questions.
- The library holds 114 documents. The search test finds a document behind the gold answer in the first five results
  for every question, but not always the right page of it (terkini-0001).
- The checker model is weak. On IndoNLI's public lay test set it caught about half of the contradictions (51%) with
  2.1% false alarms, and in the trial it caught none of 3 planted ones. Most of the protection comes from comparing
  figures and links, which is plain code.
- The layer was measured with one community GGUF conversion per model, one seed and one answer per question.
- The setups without search are judged on links in the same way as the closed runs.
- `base` was generated again for this comparison. All 161 answers of each model equal the published baseline word
  for word.

## Published answers

Two Gemma 2 answers (sumber-0001 and periode-0011) copied whole passages of the source documents below the reply.
That text is replaced by a note with the passage's name, `(teks tidak disimpan: ...)`, because the documents may not
be republished. The scores were given to the full answers and are unchanged.

## Repeat it

```bash
uv run indoground score --run results/v0.1-layer/<run id>    # calls the extractor and judge models
uv run indoground report --runs results/v0.1-layer/<run id> [...] --out reports/layer --compare base
```

The answers come from [`notebooks/`](../notebooks). Each run's `manifest.json` names the model file and its sha256,
the layer setup, the document library and the code version.
