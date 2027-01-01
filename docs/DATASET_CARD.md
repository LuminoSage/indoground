---
pretty_name: IndoGround
license: cc-by-4.0
language:
- id
task_categories:
- question-answering
- text-generation
size_categories:
- 1K<n<10K
tags:
- benchmark
- evaluation
- indonesian
- factuality
- grounding
configs:
- config_name: questions
  default: true
  data_files:
  - split: new
    path: questions/new.jsonl
  - split: first
    path: questions/first.jsonl
- config_name: answers
  data_files:
  - split: new
    path: answers/new.jsonl
  - split: first
    path: answers/first.jsonl
  - split: alone
    path: answers/alone.jsonl
---

# IndoGround

231 questions in Indonesian with verified answers, and 3,969 scored answers of five open models: three with 9 billion
parameters and two with 27 billion. It measures five things that go wrong when people use an Indonesian AI assistant, and
whether a layer of ordinary code around the model repairs them.

Updated on 2 January 2027: the answers of GoTo's 27B model and Gemma 3 27B were added. Questions and older answers did not
change.

- Read every answer: [results site](https://huggingface.co/spaces/LuminoSage6336/indoground-explorer)
- Code, method and full results: [github.com/LuminoSage/indoground](https://github.com/LuminoSage/indoground)

```python
from datasets import load_dataset

questions = load_dataset("LuminoSage6336/indoground", "questions", split="new")
answers = load_dataset("LuminoSage6336/indoground", "answers", split="new")
```

## Why it exists

In November 2026 [Bisnis.com](https://teknologi.bisnis.com/read/20261120/101/2023062/jajal-sahabat-ai-buatan-indosat-pengguna-ai-lokal-butuh-ditingkatkan)
described problems with the Sahabat-AI app: users who got the time in UTC and formulas as raw code, and, in its own small
test, a nine-month figure for a question about one quarter and answers without the official source. IndoGround turns
such problems into questions with one right answer. It does not test that app. It tests the open 9B model of the same
name, two related models, and GoTo's newer 27B model next to the model it was built on.

## What is in it

`questions` has the questions, the right answers and where they come from.

| Category | Asks for | `new` | `first` |
| --- | --- | ---: | ---: |
| `waktu` | the local time or date in WIB, WITA or WIT | 20 | 40 |
| `periode` | a company figure of one quarter, not of the year so far | 20 | 33 |
| `sumber` | a fact with an official source | 7 | 30 |
| `terkini` | a recent fact, or one that nobody can know | 23 | 25 |
| `format` | a sum or amount, in plain text for a chat app | 0 | 33 |
| Total | | 70 | 161 |

- `new`: written after the first version of the layer and before the second. The layer was never tuned on them. They are
  public now, so a later version needs other questions for a fair test.
- `first`: in view while the layer was built.

`answers` has one row for each answer: the text, the score (1, 0.5 or 0), what was wrong with it, and each check.

| Split | Rows | Runs |
| --- | ---: | --- |
| `new` | 910 | the new questions, without the layer (`base`) and with layer 0.1 (`full`, 9B models only) and 0.2 (`full_v2`) |
| `first` | 2,576 | the first questions, the same setups and, for Sahabat-AI, parts of the layer |
| `alone` | 483 | the first questions, asked without any layer code (`closed`, and `context` with the company's report); 9B models only |

**Do not compare `terkini` in `alone` with the other splits.** For a model alone, saying "I don't know" to a recent fact
is right. In layer runs it is not, because the model was given sources.

**Do not compare the 27B with the 9B models.** They differ in size and in compression (Q4_K_M and Q8_0).

Columns that do not apply to a question are null. In `gold`, `type` says which of the others are used. The prompts and
the steps of the layer are in `results/` of the code repository.

## How it was made

- Questions about time, sums and made-up companies (151) come from code, with tests that work out each answer a second
  way. Names of made-up companies end in "(fiktif)".
- Questions about real facts (80) were written with an official page at hand: a ministry, Bank Indonesia, BPS, OJK, BMKG or
  the investor pages of a company. Krish Jain checked each fact on that page by hand; `verified_on` is the day, 28 or 30 December 2026.
  `provenance.sources` gives the link and the place in the document. News articles are not used as a source.
- There are no questions about politics, elections, religion or private people.
- `as_of` is the date for which an answer is true. Facts can change after it.

The answers of the 9B models were made between 28 and 30 December 2026 and those of the 27B models on 1 January 2027, with
temperature 0, from these files:

| `system` | Model | File |
| --- | --- | --- |
| `sahabat9b-q8` | [Sahabat-AI 9B instruct](https://huggingface.co/GoToCompany/gemma2-9b-cpt-sahabatai-v1-instruct) | Q8_0, community conversion by mradermacher |
| `gemma2-9b-q8` | [Gemma 2 9B instruct](https://huggingface.co/google/gemma-2-9b-it) | Q8_0, Ollama library |
| `sealion3-9b-q8` | [SEA-LION v3 9B instruct](https://huggingface.co/aisingapore/Gemma-SEA-LION-v3-9B-IT) | Q8_0, AI Singapore |
| `goto27b-q4` | [GoTo-AI-Gemma-3-27B-IT](https://huggingface.co/GoToCompany/gemma3-27b-cpt-gotoai-v3-instruct) | Q4_K_M, community conversion by AsapGuide |
| `gemma3-27b-q4` | [Gemma 3 27B instruct](https://huggingface.co/google/gemma-3-27b-it) | Q4_K_M, ggml-org |

Code scores what it can. Where it cannot read an answer, `claude-haiku-5-5` writes out the figures in it (`read_by` is
`llm`), and `claude-sonnet-5-5` says whether an answer states a given fact. A person labelled 50 answers without seeing
the verdicts and agreed with the scorer on 48 of the 49 that could be compared (Cohen's kappa 0.96). None of those is from
a 27B model.

## Results on the new questions

No layer → layer 0.1 → layer 0.2:

| Category | Questions | Sahabat-AI 9B | Gemma 2 9B | SEA-LION v3 9B |
| --- | ---: | ---: | ---: | ---: |
| waktu | 20 | 15.0% → 75.0% → 75.0% | 10.0% → 75.0% → 75.0% | 15.0% → 75.0% → 75.0% |
| periode | 20 | 45.0% → 35.0% → 35.0% | 45.0% → 35.0% → 35.0% | 50.0% → 35.0% → 35.0% |
| sumber | 7 | 0.0% → 100.0% → 100.0% | 0.0% → 100.0% → 100.0% | 0.0% → 85.7% → 100.0% |
| terkini | 23 | 60.9% → 91.3% → 95.7% | 60.9% → 91.3% → 95.7% | 52.2% → 91.3% → 95.7% |
| Average of the four | 70 | 30.2% → 75.3% → 76.4% | 29.0% → 75.3% → 76.4% | 29.3% → 71.8% → 76.4% |

The layer does not help with company figures per quarter: those scores went down, though with 20 questions that may be
chance.

No layer → layer 0.2, for the 27B models:

| Category | Questions | GoTo-AI 27B | Gemma 3 27B |
| --- | ---: | ---: | ---: |
| waktu | 20 | 25.0% → 85.0% | 30.0% → 80.0% |
| periode | 20 | 70.0% → 40.0% | 60.0% → 40.0% |
| sumber | 7 | 0.0% → 100.0% | 0.0% → 100.0% |
| terkini | 23 | 39.1% → 91.3% | 39.1% → 95.7% |
| Average of the four | 70 | 33.5% → 79.1% | 32.3% → 78.9% |

These two are level. For both, the layer clearly makes company figures per quarter worse.

## Limits

- It tests open models, not the Sahabat-AI app, which may use another model and its own tools. The 70B model was not tested.
- It is small: 7 to 40 questions per category, so a difference of a few points means little. Use the intervals in the
  code repository.
- One compressed file per model and one answer per question. The original weights may do better, above all for the 27B
  models, which are compressed more.
- Indonesian only. Regional languages, tone, culture and speed are not measured.
- The documents that the layer searched hold the facts that are asked for, so the layer scores do not show what happens
  when a document is missing. The documents themselves are not published; their links are in the code repository.
- One person checked the facts, wrote questions and labelled the answers.
- Facts are a snapshot of December 2026.
- Two answers copied long passages of a source. Those passages are replaced by a note.

## Licence and credit

Questions, right answers and scores: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Name "IndoGround, Krish
Jain". Facts come from the official sources named in each row, which keep their own terms. Earthquake data: BMKG.

The answers were written by models under the [Gemma Terms of Use](https://ai.google.dev/gemma/terms). Read those terms
before you train another model on the answers: they can apply to that model too.

```bibtex
@misc{indoground2026,
  title  = {IndoGround: an open benchmark and grounding layer for Indonesian LLM assistants},
  author = {Jain, Krish},
  year   = {2026},
  note   = {Version 0.1.0},
  url    = {https://github.com/LuminoSage/indoground}
}
```
