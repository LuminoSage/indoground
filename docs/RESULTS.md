# Results v0.1

Three open 9B models answered the same 161 Indonesian questions, first alone and then with the grounding layer.
All runs: temperature 0, Q8_0 GGUF files, Kaggle GPUs, 2026-12-29. Every answer was scored.

- Full tables with confidence intervals: [`reports/layer/report.md`](../reports/layer/report.md) and
  [`reports/baseline/report.md`](../reports/baseline/report.md)
- Every answer and score: [`results/v0.1-layer/`](../results/v0.1-layer) and
  [`results/v0.1-baseline/`](../results/v0.1-baseline)
- How scoring and the layer work: [`SPEC.md`](SPEC.md)

These scores come from an automatic scorer that has not been checked against human labels yet. That is the next
step, so treat the figures as provisional.

## Without and with the layer

`base` is the model alone. `full` is the same model file with the whole layer.

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu (local time) | 40 | 10.0% → 90.0% | 10.0% → 87.5% | 25.0% → 85.0% |
| periode (quarter or year to date) | 33 | 36.4% → 100.0% | 39.4% → 100.0% | 39.4% → 100.0% |
| sumber (official sources) | 30 | 16.7% → 90.0% | 21.7% → 93.3% | 16.7% → 96.7% |
| terkini (recent facts) | 25 | 0.0% → 84.0% | 0.0% → 88.0% | 0.0% → 84.0% |
| format (plain text) | 33 | 100.0% → 100.0% | 100.0% → 100.0% | 93.9% → 93.9% |
| Average of the five | 161 | 32.6% → 92.8% | 34.2% → 93.8% | 35.0% → 91.9% |
| Average without terkini | 136 | 40.8% → 95.0% | 42.8% → 95.2% | 43.8% → 93.9% |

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
| `base` | 10.0% | 36.4% | 16.7% | 0.0% | 100.0% | 32.6% |
| `clock` | 90.0% | 36.4% | 16.7% | 0.0% | 100.0% | 48.6% |
| `clock_formatter` | 90.0% | 36.4% | 16.7% | 0.0% | 100.0% | 48.6% |
| `retrieval_verifier` | 10.0% | 15.2% | 90.0% | 84.0% | 100.0% | 59.8% |
| `full` | 90.0% | 100.0% | 90.0% | 84.0% | 100.0% | 92.8% |

- The clock tool explains the whole gain on `waktu`.
- Search and the checker explain the gain on `sumber` and `terkini`. Invented links went from 6 answers to 0, and
  answers that contradict the fact from 17 to 0 (`sumber`).
- Search and the checker without the period calculator made `periode` worse (36.4% → 15.2%): 7 answers got worse and
  none better. The parts are not independent, and this one should not be used alone on such questions.
- The formatter changed no score. The models already wrote plain text, so this benchmark cannot show its value.
- On `waktu` and `periode`, code does the arithmetic and the model writes the sentence. The gain shows that the layer
  works, not that the model became better at arithmetic.

## What still goes wrong

With the full layer, 3 Sahabat-AI answers got worse than `base`, 2 of Gemma 2 and 3 of SEA-LION. The causes of the
answers without full marks:

| Cause | Questions |
| --- | --- |
| The figure was right and in the sources, but the model gave the number of another passage of the same document. The checker looks only in the passage that is named, so the layer refused. | sumber-0019, 0023, 0029 |
| The source writes the number as a word ("lima"). The checker reads digits only and rejected the right answer, "5". Sahabat-AI then answered 20, which is wrong and passed. | terkini-0024 |
| The answer, 26 days, is a sum of two figures in the source. The checker rejected it because the answer did not show the sum. | terkini-0007 |
| Search found the right report but not the page with revenue. Sahabat-AI declined; the other two gave a wrong figure. | terkini-0001 |
| The figure was in the second passage, next to an older page on the same subject. Gemma 2 used it; the other two said that it was not there. | terkini-0012 |
| The time, zone and yes or no were right, but the scoring rule also wants the date, which the question does not ask for. | waktu-0002, 1013, 1014, 1015, 1016 |
| The conversion looks right ("15.00 WIB"), but the scorer read another time in the same answer. | waktu-1028 (SEA-LION) |
| Wrong number, the same as without the layer. | format-1027, 1029 (SEA-LION) |

The first three are faults of the layer. The two `waktu` rows are probably faults of the scorer. Nothing was changed
after these results were seen, neither the layer nor the scoring rules. If the date were not required, `waktu` would
be 100% for Sahabat-AI and Gemma 2 and 97.5% for SEA-LION, and `base` would stay the same. The rule will be reviewed
together with the human labels.

After some refusals of Gemma 2 and SEA-LION, the model's own list of sources stays below the text. This does not
change a score.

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
