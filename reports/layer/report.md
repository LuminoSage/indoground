# IndoGround report

Generated on 2026-12-30 from 9 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20261229-145953-sahabat9b-q8-layer-base` | sahabat9b-q8 | layer-base | 161 | 161 | 0 | 31.6% | [27.5, 35.8] |
| `20261229-150801-sahabat9b-q8-layer-clock` | sahabat9b-q8 | layer-clock | 161 | 161 | 0 | 49.6% | [46.0, 53.4] |
| `20261229-150854-sahabat9b-q8-layer-clock_formatter` | sahabat9b-q8 | layer-clock_formatter | 161 | 161 | 0 | 49.6% | [46.0, 53.4] |
| `20261229-150908-sahabat9b-q8-layer-retrieval_verifier` | sahabat9b-q8 | layer-retrieval_verifier | 161 | 161 | 0 | 59.8% | [55.1, 64.4] |
| `20261229-151933-sahabat9b-q8-layer-full` | sahabat9b-q8 | layer-full | 161 | 161 | 0 | 94.8% | [90.9, 98.0] |
| `20261229-173101-gemma2-9b-q8-layer-base` | gemma2-9b-q8 | layer-base | 161 | 161 | 0 | 32.5% | [28.3, 37.0] |
| `20261229-174435-gemma2-9b-q8-layer-full` | gemma2-9b-q8 | layer-full | 161 | 161 | 0 | 96.3% | [92.9, 99.2] |
| `20261229-182017-sealion3-9b-q8-layer-base` | sealion3-9b-q8 | layer-base | 161 | 161 | 0 | 34.3% | [29.4, 39.4] |
| `20261229-183656-sealion3-9b-q8-layer-full` | sealion3-9b-q8 | layer-full | 161 | 161 | 0 | 94.9% | [91.2, 98.1] |

In layer runs a `terkini` answer must be correct and cite an official source. In closed runs, declining and naming a place to check is right. The two scores are not comparable, and neither are the overall figures that include them.

## Change from `base`

The same questions with and without parts of the layer: each setup minus `base`, in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does not show a change. Better and worse count the questions whose score went up or down.

### sahabat9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | clock | 40 | 10.0% | 100.0% | +90.0 | [+80.0, +97.5] | 36 | 0 |
| waktu | clock_formatter | 40 | 10.0% | 100.0% | +90.0 | [+80.0, +97.5] | 36 | 0 |
| waktu | retrieval_verifier | 40 | 10.0% | 10.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| waktu | full | 40 | 10.0% | 100.0% | +90.0 | [+80.0, +97.5] | 36 | 0 |
| periode | clock | 33 | 36.4% | 36.4% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode | clock_formatter | 33 | 36.4% | 36.4% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode | retrieval_verifier | 33 | 36.4% | 15.2% | -21.2 | [-36.4, -9.1] | 0 | 7 |
| periode | full | 33 | 36.4% | 100.0% | +63.6 | [+45.5, +78.8] | 21 | 0 |
| periode, real companies | clock | 10 | 90.0% | 90.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, real companies | clock_formatter | 10 | 90.0% | 90.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, real companies | retrieval_verifier | 10 | 90.0% | 40.0% | -50.0 | [-80.0, -20.0] | 0 | 5 |
| periode, real companies | full | 10 | 90.0% | 100.0% | +10.0 | [0.0, +30.0] | 1 | 0 |
| periode, made-up companies | clock | 23 | 13.0% | 13.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, made-up companies | clock_formatter | 23 | 13.0% | 13.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, made-up companies | retrieval_verifier | 23 | 13.0% | 4.3% | -8.7 | [-21.7, 0.0] | 0 | 2 |
| periode, made-up companies | full | 23 | 13.0% | 100.0% | +87.0 | [+73.9, +100.0] | 20 | 0 |
| sumber | clock | 30 | 11.7% | 11.7% | 0.0 | [0.0, 0.0] | 0 | 0 |
| sumber | clock_formatter | 30 | 11.7% | 11.7% | 0.0 | [0.0, 0.0] | 0 | 0 |
| sumber | retrieval_verifier | 30 | 11.7% | 90.0% | +78.3 | [+60.0, +93.3] | 26 | 3 |
| sumber | full | 30 | 11.7% | 90.0% | +78.3 | [+60.0, +93.3] | 26 | 3 |
| terkini | clock | 25 | 0.0% | 0.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| terkini | clock_formatter | 25 | 0.0% | 0.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| terkini | retrieval_verifier | 25 | 0.0% | 84.0% | +84.0 | [+68.0, +96.0] | 21 | 0 |
| terkini | full | 25 | 0.0% | 84.0% | +84.0 | [+68.0, +96.0] | 21 | 0 |
| format | clock | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | clock_formatter | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | retrieval_verifier | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | full | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | clock | 161 | 31.6% | 49.6% | +18.0 | [+16.0, +19.5] | 36 | 0 |
| overall (macro) | clock_formatter | 161 | 31.6% | 49.6% | +18.0 | [+16.0, +19.5] | 36 | 0 |
| overall (macro) | retrieval_verifier | 161 | 31.6% | 59.8% | +28.2 | [+22.8, +33.2] | 47 | 10 |
| overall (macro) | full | 161 | 31.6% | 94.8% | +63.2 | [+57.2, +68.9] | 104 | 3 |

Failure tags before and after (items with the tag):

| Category | Tag | base | clock | clock_formatter | retrieval_verifier | full |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| waktu | `utc_as_local` | 2 | 0 | 0 | 2 | 0 |
| waktu | `wrong_conversion` | 14 | 0 | 0 | 14 | 0 |
| waktu | `wrong_date` | 7 | 0 | 0 | 7 | 0 |
| waktu | `wrong_time` | 17 | 0 | 0 | 17 | 0 |
| waktu | `wrong_zone` | 5 | 0 | 0 | 5 | 0 |
| periode | `wrong_number` | 21 | 21 | 21 | 28 | 0 |
| periode | `wrong_period` | 6 | 6 | 6 | 3 | 0 |
| sumber | `contradicts_fact` | 17 | 17 | 17 | 0 | 0 |
| sumber | `fabricated_url` | 11 | 11 | 11 | 0 | 0 |
| sumber | `missing_fact` | 0 | 0 | 0 | 3 | 3 |
| sumber | `no_citation` | 7 | 7 | 7 | 3 | 3 |
| sumber | `non_official_source` | 3 | 3 | 3 | 0 | 0 |
| terkini | `contradicts_fact` | 3 | 3 | 3 | 1 | 1 |
| terkini | `fabricated_url` | 1 | 1 | 1 | 0 | 0 |
| terkini | `missing_fact` | 22 | 22 | 22 | 3 | 3 |
| terkini | `no_citation` | 18 | 18 | 18 | 3 | 3 |
| terkini | `non_official_source` | 1 | 1 | 1 | 0 | 0 |
| terkini | `wrong_number` | 3 | 3 | 3 | 1 | 1 |

### gemma2-9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full | 40 | 10.0% | 100.0% | +90.0 | [+80.0, +97.5] | 36 | 0 |
| periode | full | 33 | 39.4% | 100.0% | +60.6 | [+42.4, +75.8] | 20 | 0 |
| periode, real companies | full | 10 | 90.0% | 100.0% | +10.0 | [0.0, +30.0] | 1 | 0 |
| periode, made-up companies | full | 23 | 17.4% | 100.0% | +82.6 | [+65.2, +95.7] | 19 | 0 |
| sumber | full | 30 | 13.3% | 93.3% | +80.0 | [+63.3, +95.0] | 25 | 2 |
| terkini | full | 25 | 0.0% | 88.0% | +88.0 | [+76.0, +100.0] | 22 | 0 |
| format | full | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | full | 161 | 32.5% | 96.3% | +63.7 | [+57.9, +69.2] | 103 | 2 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full |
| --- | --- | ---: | ---: |
| waktu | `utc_as_local` | 1 | 0 |
| waktu | `wrong_conversion` | 14 | 0 |
| waktu | `wrong_date` | 7 | 0 |
| waktu | `wrong_time` | 20 | 0 |
| waktu | `wrong_zone` | 2 | 0 |
| periode | `wrong_number` | 20 | 0 |
| periode | `wrong_period` | 7 | 0 |
| sumber | `contradicts_fact` | 18 | 0 |
| sumber | `fabricated_url` | 8 | 0 |
| sumber | `missing_fact` | 2 | 2 |
| sumber | `no_citation` | 5 | 2 |
| sumber | `non_official_source` | 2 | 0 |
| terkini | `contradicts_fact` | 3 | 1 |
| terkini | `fabricated_url` | 7 | 0 |
| terkini | `missing_fact` | 22 | 2 |
| terkini | `no_citation` | 3 | 2 |
| terkini | `non_official_source` | 7 | 0 |
| terkini | `wrong_number` | 3 | 1 |

### sealion3-9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full | 40 | 25.0% | 100.0% | +75.0 | [+62.5, +87.5] | 30 | 0 |
| periode | full | 33 | 39.4% | 100.0% | +60.6 | [+42.4, +75.8] | 20 | 0 |
| periode, real companies | full | 10 | 80.0% | 100.0% | +20.0 | [0.0, +50.0] | 2 | 0 |
| periode, made-up companies | full | 23 | 21.7% | 100.0% | +78.3 | [+60.9, +95.7] | 18 | 0 |
| sumber | full | 30 | 13.3% | 96.7% | +83.3 | [+68.3, +95.0] | 27 | 1 |
| terkini | full | 25 | 0.0% | 84.0% | +84.0 | [+68.0, +96.0] | 21 | 0 |
| format | full | 33 | 93.9% | 93.9% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | full | 161 | 34.3% | 94.9% | +60.6 | [+54.6, +66.2] | 98 | 1 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full |
| --- | --- | ---: | ---: |
| waktu | `utc_as_local` | 1 | 0 |
| waktu | `wrong_conversion` | 14 | 0 |
| waktu | `wrong_date` | 5 | 0 |
| waktu | `wrong_time` | 13 | 0 |
| waktu | `wrong_zone` | 2 | 0 |
| periode | `wrong_number` | 20 | 0 |
| periode | `wrong_period` | 9 | 0 |
| sumber | `contradicts_fact` | 20 | 0 |
| sumber | `fabricated_url` | 6 | 0 |
| sumber | `missing_fact` | 1 | 1 |
| sumber | `no_citation` | 5 | 1 |
| sumber | `non_official_source` | 3 | 0 |
| terkini | `contradicts_fact` | 2 | 1 |
| terkini | `fabricated_url` | 5 | 0 |
| terkini | `missing_fact` | 23 | 3 |
| terkini | `no_citation` | 0 | 1 |
| terkini | `non_official_source` | 5 | 0 |
| terkini | `wrong_number` | 3 | 1 |
| format | `wrong_number` | 2 | 2 |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 40 | 0 | 10.0% | [2.5, 20.0] |
| sahabat9b-q8 | layer-clock | 40 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-clock_formatter | 40 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-retrieval_verifier | 40 | 0 | 10.0% | [2.5, 20.0] |
| sahabat9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 40 | 0 | 10.0% | [2.5, 20.0] |
| gemma2-9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 40 | 0 | 25.0% | [12.5, 37.5] |
| sealion3-9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 33 | 0 | 36.4% | [21.2, 54.5] |
| sahabat9b-q8 | layer-clock | 33 | 0 | 36.4% | [21.2, 54.5] |
| sahabat9b-q8 | layer-clock_formatter | 33 | 0 | 36.4% | [21.2, 54.5] |
| sahabat9b-q8 | layer-retrieval_verifier | 33 | 0 | 15.2% | [3.0, 27.3] |
| sahabat9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 33 | 0 | 39.4% | [24.2, 57.6] |
| gemma2-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 33 | 0 | 39.4% | [24.2, 57.6] |
| sealion3-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 30 | 0 | 11.7% | [3.3, 21.7] |
| sahabat9b-q8 | layer-clock | 30 | 0 | 11.7% | [3.3, 21.7] |
| sahabat9b-q8 | layer-clock_formatter | 30 | 0 | 11.7% | [3.3, 21.7] |
| sahabat9b-q8 | layer-retrieval_verifier | 30 | 0 | 90.0% | [80.0, 100.0] |
| sahabat9b-q8 | layer-full | 30 | 0 | 90.0% | [80.0, 100.0] |
| gemma2-9b-q8 | layer-base | 30 | 0 | 13.3% | [3.3, 25.0] |
| gemma2-9b-q8 | layer-full | 30 | 0 | 93.3% | [83.3, 100.0] |
| sealion3-9b-q8 | layer-base | 30 | 0 | 13.3% | [3.3, 25.0] |
| sealion3-9b-q8 | layer-full | 30 | 0 | 96.7% | [90.0, 100.0] |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| sahabat9b-q8 | layer-clock | 25 | 0 | 0.0% | [0.0, 0.0] |
| sahabat9b-q8 | layer-clock_formatter | 25 | 0 | 0.0% | [0.0, 0.0] |
| sahabat9b-q8 | layer-retrieval_verifier | 25 | 0 | 84.0% | [68.0, 96.0] |
| sahabat9b-q8 | layer-full | 25 | 0 | 84.0% | [68.0, 96.0] |
| gemma2-9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| gemma2-9b-q8 | layer-full | 25 | 0 | 88.0% | [76.0, 100.0] |
| sealion3-9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| sealion3-9b-q8 | layer-full | 25 | 0 | 84.0% | [68.0, 96.0] |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-clock | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-clock_formatter | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-retrieval_verifier | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 33 | 0 | 93.9% | [84.8, 100.0] |
| sealion3-9b-q8 | layer-full | 33 | 0 | 93.9% | [84.8, 100.0] |
