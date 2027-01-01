# Results

Three open 9B models answered the same Indonesian questions, first alone and then with the grounding layer: 161
questions that were in view while the layer was built, and 70 new ones. All runs: temperature 0, Q8_0 GGUF files,
Kaggle GPUs, 2026-12-28 to 2026-12-30. Every answer was scored.

Added on 2027-01-02: [GoTo's 27B model and Gemma 3 27B](#gotos-27b-model), run on 2027-01-01. Everything outside that
section is about the 9B models.

In short, on the new questions:

- The layer helps a lot with local time, official sources and recent facts.
- It does not help with company figures per quarter (`periode`): 35%, against 45% to 50% without it. The 100% on the
  first questions does not carry over.
- Layer 0.2 is hardly better than 0.1 there: one more right answer per model, two for SEA-LION.
- GoTo's 27B model gains as much from the layer and ends level with Gemma 3 27B. For both, the layer clearly makes
  `periode` worse.

Where to find everything:

- Full tables with confidence intervals: new questions in
  [`reports/layer-v2-heldout`](../reports/layer-v2-heldout/report.md); the 161 questions in
  [`reports/layer`](../reports/layer/report.md) (layer 0.1), [`reports/layer-v2`](../reports/layer-v2/report.md)
  (0.1 against 0.2) and [`reports/baseline`](../reports/baseline/report.md). The 27B models:
  [`reports/goto27b-heldout`](../reports/goto27b-heldout/report.md) and [`reports/goto27b`](../reports/goto27b/report.md)
- Every answer and score: [`results/v0.2-layer/`](../results/v0.2-layer), [`results/v0.1-layer/`](../results/v0.1-layer),
  [`results/v0.1-baseline/`](../results/v0.1-baseline) and [`results/v0.2-layer-27b/`](../results/v0.2-layer-27b)
- How scoring and the layer work: [`SPEC.md`](SPEC.md)

These scores come from an automatic scorer. A person labelled 50 of the answers: the scorer gave the same verdict on
48 of the 49 that could be compared, Cohen's kappa 0.96 ([details and limits](#check-against-human-labels)). Before
that, it was checked on other answers and corrected three times
([before and after](#scorer-corrections-before-and-after)).

## New questions

70 questions in [`data/heldout/`](../data/heldout), written after layer 0.1 and before layer 0.2. The layer was
never tuned on them. Each cell shows no layer → layer 0.1 → layer 0.2.

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu | 20 | 15.0% → 75.0% → 75.0% | 10.0% → 75.0% → 75.0% | 15.0% → 75.0% → 75.0% |
| periode | 20 | 45.0% → 35.0% → 35.0% | 45.0% → 35.0% → 35.0% | 50.0% → 35.0% → 35.0% |
| sumber | 7 | 0.0% → 100.0% → 100.0% | 0.0% → 100.0% → 100.0% | 0.0% → 85.7% → 100.0% |
| terkini | 23 | 60.9% → 91.3% → 95.7% | 60.9% → 91.3% → 95.7% | 52.2% → 91.3% → 95.7% |
| Average of the four | 70 | 30.2% → 75.3% → 76.4% | 29.0% → 75.3% → 76.4% | 29.3% → 71.8% → 76.4% |

The sets are small. The gains in `waktu`, `sumber` and `terkini` are clear (the 95% intervals leave out zero); the
loss in `periode` is not (8 answers changed for Sahabat-AI, 3 better and 5 worse). The difference between 0.1 and 0.2
is one question, terkini-5018, for every model, plus sumber-5002 for SEA-LION.

Here `terkini` may be compared across the columns: 15 of its 23 questions have no answer, because the company is made
up or the period is not over, and saying so is right with and without the layer. The other 8 ask for recent facts that
a model alone cannot know. All three models declined all 15 with the layer. Without it, two answers were invented and
three more declined but gave a link that does not exist.

What went wrong with layer 0.2:

| Cause | Questions |
| --- | --- |
| The period calculator could not read the report. It knows the styles of the first questions, not amounts in a table "dalam jutaan rupiah", "hingga akhir September", or an amount placed before its period. | most of the 13 wrong `periode` answers per model |
| The figures were read, but the calculator does not work out a half-year backwards (a gap left open on purpose, like the next one), or did not trust that a figure covers one quarter only. | periode-5014, 5015 |
| Arrival times: departure, plus flying time, plus another time zone. The clock tool converts a time but does not add a duration. The gap was known only from writing these questions, so it was not repaired. | waktu-5016 to 5018, and 5019 (not Gemma 2) |
| "The shop opens at 08.00. What time is it there now?" was taken for a conversion, so the clock gave nothing. | waktu-5002 |
| The clock was right (WIB), but the model wrote WITA. | waktu-5015 (Gemma 2) |
| A question about the money supply was taken for arithmetic, so nothing was searched. Two models then gave a link of their own. | terkini-5016 |

When the calculator does work, it is right: 6 of 6 for every model. When it does not, the rule "do not guess" turns
sums that the models can partly do alone into "not found": 8 to 11 of the 13 wrong answers are refusals. For a company
figure a refusal does less harm than a wrong number, but it scores the same here: zero.

These are now known questions. A later version of the layer needs new ones.

## GoTo's 27B model

GoTo published a larger model in October 2026: GoTo-AI-Gemma-3-27B-IT, built on Google's Gemma 3 27B. Both answered the
same questions, alone and with layer 0.2, which was not changed for them. Both models came out before the new
questions were published.

The new questions, no layer → layer 0.2:

| Category | Questions | GoTo-AI 27B | Gemma 3 27B |
| --- | ---: | ---: | ---: |
| waktu | 20 | 25.0% → 85.0% | 30.0% → 80.0% |
| periode | 20 | 70.0% → 40.0% | 60.0% → 40.0% |
| sumber | 7 | 0.0% → 100.0% | 0.0% → 100.0% |
| terkini | 23 | 39.1% → 91.3% | 39.1% → 95.7% |
| Average of the four | 70 | 33.5% → 79.1% | 32.3% → 78.9% |

- **The two models are level.** With the layer, each has 53 of 70 answers right, and 51 of those are the same questions.
  Alone, GoTo's model has 28 right and Gemma 3 has 27. This benchmark does not show what GoTo's extra training added;
  that may lie in things that are not measured here, such as regional languages and tone.
- **The layer helps both** with local time, official sources and recent facts. Those 95% intervals leave out zero.
- **The layer clearly makes `periode` worse for both:** 6 answers worse and none better for GoTo's model (95% interval of
  the change: −50 to −10 points), 4 worse and none better for Gemma 3 (−40 to −5).

Why `periode` gets worse: the calculator read the report in only 6 of the 20 questions, and all 6 answers are right, as
for the 9B models. In the other 14 the layer only adds rules, such as "do not guess". There GoTo's model had 8 right
alone and 2 with the layer; Gemma 3 had 6 and 2. For each model, 6 of the 12 wrong answers say that the figure is not in
the source, although it can be worked out from the totals. The others give the figure of another period, or a change that is
wrong or missing. So the layer costs most where the model could already do the sums alone.

Most of the other wrong answers with the layer are to questions that the 9B models also missed: waktu-5002, 5017 and 5019,
waktu-5016 (Gemma 3 only) and terkini-5016. GoTo's model also missed terkini-5018: it gave the medals of two events
together, not of the one that was asked for.

On the 161 first questions, with the layer, GoTo's model has 159 right and Gemma 3 has 158. No layer → layer 0.2:

| Category | Questions | GoTo-AI 27B | Gemma 3 27B |
| --- | ---: | ---: | ---: |
| waktu | 40 | 30.0% → 97.5% | 32.5% → 100.0% |
| periode | 33 | 72.7% → 100.0% | 69.7% → 100.0% |
| sumber | 30 | 6.7% → 100.0% | 0.0% → 100.0% |
| terkini | 25 | 0.0% → 96.0% | 0.0% → 88.0% |
| format | 33 | 100.0% → 100.0% | 100.0% → 100.0% |
| Average of the five | 161 | 41.9% → 98.7% | 40.4% → 97.6% |

The layer was built with these questions in view, and `terkini` without the layer is 0% by design (see the next section),
so this table shows that the layer also works with these models, not how good it is.

Read these numbers with care:

- **Do not compare the 27B with the 9B models.** They are larger but compressed more: Q4_K_M, against Q8_0. A difference
  would not say which of the two made it. The two 27B models may be compared: same size, same kind of compression.
- Stronger compression may cost both models some points. The original weights were not run.
- There is no official GGUF file of GoTo's model. The one used is a community conversion. 66 of its tensors were compared
  with GoTo's own weights, and all were equal. It came without a chat template, so the one of its model family was added.
- Layer 0.1 was not run with these models, and none of their answers is in the human-label sample below.
- Code could not check some links in their answers, because the sites block automated clients. 18 of them were opened in
  a browser, and none exists; they are listed in [`configs/url_decisions.yaml`](../configs/url_decisions.yaml). The links
  that are still unchecked do not change a score.

## Without and with the layer

The rest of this page is about the 9B models and the 161 first questions. `base` is the model alone. `full` is the same
model file with the whole layer.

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

## Check against human labels

Krish Jain labelled 50 answers, 10 per category, as right, partly right or wrong. The form showed the question, the
gold answer and the model's answer, but not the model's name or the scorer's verdict. The answers were drawn at
random from the closed, context and layer 0.1 runs on the first questions, half of them fully right for the scorer.

| Measure | Result |
| --- | --- |
| Same verdict | 48 of 49 (one answer was labelled "unsure" and left out) |
| Cohen's kappa for right, partly and wrong | 0.96, 95% CI 0.88 to 1.00 (target: at least 0.8) |
| Fully right or not | 49 of 49 the same; an error rate of up to about 7% would still fit this |

| Person \ scorer | right | partly | wrong |
| --- | ---: | ---: | ---: |
| right | 25 | 0 | 0 |
| partly | 0 | 0 | 1 |
| wrong | 0 | 0 | 23 |

The one disagreement is sumber-0014 (Sahabat-AI, closed). The fact is right, but the link leads to Bank Indonesia's
"not found" page. The person gave "partly"; the rule gives 0 for a link that does not exist. The rule was kept, and so
was the label. Whether that page existed in the past is not known: "invented" in this benchmark means that the
address does not work, so an old address that was taken down counts as well. The answer labelled "unsure"
(terkini-0011, Gemma 2, closed) has the same kind of problem: a good refusal with a link to a domain that does not
exist.

What this check does not show:

- One person labelled the answers, and the same person made the benchmark. A second person might judge differently.
- The gold answers were on the form, so it tests how the scorer applies them, not whether they are right.
- No answer of layer 0.2, and none to the new questions, was in the sample. The third correction below was found there.
- The scorer gives a partial score rarely (32 of the 3,045 answers of the 9B models, all in `sumber`), and none of those
  was in the sample.

The three corrections below were made before the labels were in. In the sample they changed one verdict, that of the
disputed answer: sumber-0014 went from right to wrong when the link check was corrected. So the agreement was 48 of 49
before the corrections as well. The labels are in [`results/v0.1-labels/`](../results/v0.1-labels).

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

Both corrections above make the layer look better: the first helps answers with the clock tool, the second costs points
only where a model invents links. The gain from the layer grew by 3.0 to 4.2 points through the scorer alone. The
earlier scores are in the git history of `results/`.

3. **Answers that say "not found".** The layer tells a model to say "tidak ditemukan" when the sources do not hold the
   answer. The scorer did not know that phrase, and it took figures in the titles of a list of sources below the
   reply for an answer. So it called 22 declined answers "invented", 21 of them from layer 0.1. All 22 were read one
   by one. Nothing else changed: no score of the 161 questions, and no answer got worse.

| New questions, `terkini`, before → after | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: |
| `base` | 60.9% → 60.9% | 60.9% → 60.9% | 52.2% → 52.2% |
| Layer 0.1 | 87.0% → 91.3% | 34.8% → 91.3% | 60.9% → 91.3% |
| Layer 0.2 | 95.7% → 95.7% | 95.7% → 95.7% | 91.3% → 95.7% |

This was found after the scores of the new questions were seen. It takes away most of the advantage that layer 0.2
seemed to have.

## Layer 0.2

The faults in the table above led to a second version of the layer (`full_v2`, described in
[`SPEC.md`](SPEC.md), section 11). It was frozen on 2026-12-30, before it saw the new questions, and not changed after.

On the 161 questions that were in view while it was built:

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu | 40 | 100.0% → 100.0% | 100.0% → 100.0% | 100.0% → 100.0% |
| periode | 33 | 100.0% → 100.0% | 100.0% → 100.0% | 100.0% → 100.0% |
| sumber | 30 | 90.0% → 100.0% | 93.3% → 100.0% | 96.7% → 100.0% |
| terkini | 25 | 84.0% → 92.0% | 88.0% → 92.0% | 84.0% → 92.0% |
| format | 33 | 100.0% → 100.0% | 100.0% → 100.0% | 93.9% → 93.9% |
| Average of the five | 161 | 94.8% → 98.4% | 96.3% → 98.4% | 94.9% → 97.2% |
| Better / worse answers | | 5 / 0 | 4 / 1 | 3 / 0 |

- Layer 0.2 was made to repair these very answers, so this shows that the repairs work, not that it is better on
  other questions.
- Still wrong for all three models: terkini-0001 (search does not find the page) and terkini-0012 (the figure is in a
  passage that the model does not use). Gemma 2 had terkini-0012 right with 0.1, after a mistaken rejection gave it a
  lucky second try.
- It is faster where a model writes its own list of sources. The layer now stops the model there and adds the real
  list. For Gemma 2, the first reply to 82 of 88 questions with sources is the same text as before, cut at that point.
  Answering all 161 questions took 14 minutes, not 36; for SEA-LION 15, not 29; for Sahabat-AI 14, not 12.

The checker was also tried on the saved replies of the three `full` runs, with no language model:

| Checked on saved replies, all three models together | Layer 0.1 | Layer 0.2 |
| --- | ---: | ---: |
| Verified facts that the figure test rejects by mistake | 1 of 55 | 1 of 55 |
| Wrong small counts accepted (one more than the right number) | 11 of 32 | 3 of 43 |
| Wrong amounts and percentages accepted (first digit changed) | 20 of 250 | 20 of 259 |
| "Miliar" for "triliun" and the like accepted | 2 of 90 | 0 of 92 |
| Answers sent back to the model a second time, of the 150 per model that can be replayed | 28 | 0 |

The wrong amounts that remain are real figures from elsewhere in the same source, such as a neighbouring price. The
test cannot tell which of two figures a sentence should have used.

## Limits

- The layer was built with the 161 questions in view. The calculator and the order of the documents were
  tuned on them, and the document library was collected to cover them. The new questions show how much that matters:
  `periode` fell from 100% to 35%, `waktu` from 100% to 75%.
- The library also covers the 15 new questions about facts, so `sumber` and `terkini` show how the layer uses a
  document that it has, not what happens when the document is missing.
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

For the runs on the new questions, add `--items data/heldout` to both commands. The runs of the 27B models are in
`results/v0.2-layer-27b`.

The answers come from [`notebooks/`](../notebooks). Each run's `manifest.json` names the model file and its sha256,
the layer setup, the document library and the code version.
