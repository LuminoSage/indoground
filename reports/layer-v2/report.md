# IndoGround report

Generated on 2026-12-30 from 9 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20261229-145953-sahabat9b-q8-layer-base` | sahabat9b-q8 | layer-base | 161 | 161 | 0 | 31.6% | [27.5, 35.8] |
| `20261229-151933-sahabat9b-q8-layer-full` | sahabat9b-q8 | layer-full | 161 | 161 | 0 | 94.8% | [90.9, 98.0] |
| `20261229-173101-gemma2-9b-q8-layer-base` | gemma2-9b-q8 | layer-base | 161 | 161 | 0 | 32.5% | [28.3, 37.0] |
| `20261229-174435-gemma2-9b-q8-layer-full` | gemma2-9b-q8 | layer-full | 161 | 161 | 0 | 96.3% | [92.9, 99.2] |
| `20261229-182017-sealion3-9b-q8-layer-base` | sealion3-9b-q8 | layer-base | 161 | 161 | 0 | 34.3% | [29.4, 39.4] |
| `20261229-183656-sealion3-9b-q8-layer-full` | sealion3-9b-q8 | layer-full | 161 | 161 | 0 | 94.9% | [91.2, 98.1] |
| `20261230-010855-sahabat9b-q8-layer-full_v2` | sahabat9b-q8 | layer-full_v2 | 161 | 161 | 0 | 98.4% | [96.0, 100.0] |
| `20261230-020451-gemma2-9b-q8-layer-full_v2` | gemma2-9b-q8 | layer-full_v2 | 161 | 161 | 0 | 98.4% | [96.0, 100.0] |
| `20261230-030007-sealion3-9b-q8-layer-full_v2` | sealion3-9b-q8 | layer-full_v2 | 161 | 161 | 0 | 97.2% | [94.2, 99.4] |

In layer runs a `terkini` answer must be correct and cite an official source. In closed runs, declining and naming a place to check is right. The two scores are not comparable, and neither are the overall figures that include them.

## Change from `full`

The same questions with and without parts of the layer: each setup minus `full`, in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does not show a change. Better and worse count the questions whose score went up or down.

### sahabat9b-q8

| Category | Setup | Items | `full` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | base | 40 | 100.0% | 10.0% | -90.0 | [-97.5, -80.0] | 0 | 36 |
| waktu | full_v2 | 40 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode | base | 33 | 100.0% | 36.4% | -63.6 | [-78.8, -45.5] | 0 | 21 |
| periode | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, real companies | base | 10 | 100.0% | 90.0% | -10.0 | [-30.0, 0.0] | 0 | 1 |
| periode, real companies | full_v2 | 10 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, made-up companies | base | 23 | 100.0% | 13.0% | -87.0 | [-100.0, -73.9] | 0 | 20 |
| periode, made-up companies | full_v2 | 23 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| sumber | base | 30 | 90.0% | 11.7% | -78.3 | [-93.3, -60.0] | 3 | 26 |
| sumber | full_v2 | 30 | 90.0% | 100.0% | +10.0 | [0.0, +20.0] | 3 | 0 |
| terkini | base | 25 | 84.0% | 0.0% | -84.0 | [-96.0, -68.0] | 0 | 21 |
| terkini | full_v2 | 25 | 84.0% | 92.0% | +8.0 | [0.0, +20.0] | 2 | 0 |
| format | base | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | base | 161 | 94.8% | 31.6% | -63.2 | [-68.9, -57.2] | 3 | 104 |
| overall (macro) | full_v2 | 161 | 94.8% | 98.4% | +3.6 | [+0.8, +7.1] | 5 | 0 |

Failure tags before and after (items with the tag):

| Category | Tag | full | base | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `utc_as_local` | 0 | 2 | 0 |
| waktu | `wrong_conversion` | 0 | 14 | 0 |
| waktu | `wrong_date` | 0 | 7 | 0 |
| waktu | `wrong_time` | 0 | 17 | 0 |
| waktu | `wrong_zone` | 0 | 5 | 0 |
| periode | `wrong_number` | 0 | 21 | 0 |
| periode | `wrong_period` | 0 | 6 | 0 |
| sumber | `contradicts_fact` | 0 | 17 | 0 |
| sumber | `fabricated_url` | 0 | 11 | 0 |
| sumber | `missing_fact` | 3 | 0 | 0 |
| sumber | `no_citation` | 3 | 7 | 0 |
| sumber | `non_official_source` | 0 | 3 | 0 |
| terkini | `contradicts_fact` | 1 | 3 | 0 |
| terkini | `fabricated_url` | 0 | 1 | 0 |
| terkini | `missing_fact` | 3 | 22 | 2 |
| terkini | `no_citation` | 3 | 18 | 1 |
| terkini | `non_official_source` | 0 | 1 | 0 |
| terkini | `wrong_number` | 1 | 3 | 1 |

### gemma2-9b-q8

| Category | Setup | Items | `full` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | base | 40 | 100.0% | 10.0% | -90.0 | [-97.5, -80.0] | 0 | 36 |
| waktu | full_v2 | 40 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode | base | 33 | 100.0% | 39.4% | -60.6 | [-75.8, -42.4] | 0 | 20 |
| periode | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, real companies | base | 10 | 100.0% | 90.0% | -10.0 | [-30.0, 0.0] | 0 | 1 |
| periode, real companies | full_v2 | 10 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, made-up companies | base | 23 | 100.0% | 17.4% | -82.6 | [-95.7, -65.2] | 0 | 19 |
| periode, made-up companies | full_v2 | 23 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| sumber | base | 30 | 93.3% | 13.3% | -80.0 | [-95.0, -63.3] | 2 | 25 |
| sumber | full_v2 | 30 | 93.3% | 100.0% | +6.7 | [0.0, +16.7] | 2 | 0 |
| terkini | base | 25 | 88.0% | 0.0% | -88.0 | [-100.0, -76.0] | 0 | 22 |
| terkini | full_v2 | 25 | 88.0% | 92.0% | +4.0 | [-8.0, +16.0] | 2 | 1 |
| format | base | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | base | 161 | 96.3% | 32.5% | -63.7 | [-69.2, -57.9] | 2 | 103 |
| overall (macro) | full_v2 | 161 | 96.3% | 98.4% | +2.1 | [-0.9, +5.6] | 4 | 1 |

Failure tags before and after (items with the tag):

| Category | Tag | full | base | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `utc_as_local` | 0 | 1 | 0 |
| waktu | `wrong_conversion` | 0 | 14 | 0 |
| waktu | `wrong_date` | 0 | 7 | 0 |
| waktu | `wrong_time` | 0 | 20 | 0 |
| waktu | `wrong_zone` | 0 | 2 | 0 |
| periode | `wrong_number` | 0 | 20 | 0 |
| periode | `wrong_period` | 0 | 7 | 0 |
| sumber | `contradicts_fact` | 0 | 18 | 0 |
| sumber | `fabricated_url` | 0 | 8 | 0 |
| sumber | `missing_fact` | 2 | 2 | 0 |
| sumber | `no_citation` | 2 | 5 | 0 |
| sumber | `non_official_source` | 0 | 2 | 0 |
| terkini | `contradicts_fact` | 1 | 3 | 0 |
| terkini | `fabricated_url` | 0 | 7 | 0 |
| terkini | `missing_fact` | 2 | 22 | 2 |
| terkini | `no_citation` | 2 | 3 | 2 |
| terkini | `non_official_source` | 0 | 7 | 0 |
| terkini | `wrong_number` | 1 | 3 | 1 |

### sealion3-9b-q8

| Category | Setup | Items | `full` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | base | 40 | 100.0% | 25.0% | -75.0 | [-87.5, -62.5] | 0 | 30 |
| waktu | full_v2 | 40 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode | base | 33 | 100.0% | 39.4% | -60.6 | [-75.8, -42.4] | 0 | 20 |
| periode | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, real companies | base | 10 | 100.0% | 80.0% | -20.0 | [-50.0, 0.0] | 0 | 2 |
| periode, real companies | full_v2 | 10 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| periode, made-up companies | base | 23 | 100.0% | 21.7% | -78.3 | [-95.7, -60.9] | 0 | 18 |
| periode, made-up companies | full_v2 | 23 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| sumber | base | 30 | 96.7% | 13.3% | -83.3 | [-95.0, -68.3] | 1 | 27 |
| sumber | full_v2 | 30 | 96.7% | 100.0% | +3.3 | [0.0, +10.0] | 1 | 0 |
| terkini | base | 25 | 84.0% | 0.0% | -84.0 | [-96.0, -68.0] | 0 | 21 |
| terkini | full_v2 | 25 | 84.0% | 92.0% | +8.0 | [0.0, +20.0] | 2 | 0 |
| format | base | 33 | 93.9% | 93.9% | 0.0 | [0.0, 0.0] | 0 | 0 |
| format | full_v2 | 33 | 93.9% | 93.9% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | base | 161 | 94.9% | 34.3% | -60.6 | [-66.2, -54.6] | 1 | 98 |
| overall (macro) | full_v2 | 161 | 94.9% | 97.2% | +2.3 | [0.0, +5.2] | 3 | 0 |

Failure tags before and after (items with the tag):

| Category | Tag | full | base | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `utc_as_local` | 0 | 1 | 0 |
| waktu | `wrong_conversion` | 0 | 14 | 0 |
| waktu | `wrong_date` | 0 | 5 | 0 |
| waktu | `wrong_time` | 0 | 13 | 0 |
| waktu | `wrong_zone` | 0 | 2 | 0 |
| periode | `wrong_number` | 0 | 20 | 0 |
| periode | `wrong_period` | 0 | 9 | 0 |
| sumber | `contradicts_fact` | 0 | 20 | 0 |
| sumber | `fabricated_url` | 0 | 6 | 0 |
| sumber | `missing_fact` | 1 | 1 | 0 |
| sumber | `no_citation` | 1 | 5 | 0 |
| sumber | `non_official_source` | 0 | 3 | 0 |
| terkini | `contradicts_fact` | 1 | 2 | 0 |
| terkini | `fabricated_url` | 0 | 5 | 0 |
| terkini | `missing_fact` | 3 | 23 | 2 |
| terkini | `no_citation` | 1 | 0 | 1 |
| terkini | `non_official_source` | 0 | 5 | 0 |
| terkini | `wrong_number` | 1 | 3 | 1 |
| format | `wrong_number` | 2 | 2 | 2 |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 40 | 0 | 10.0% | [2.5, 20.0] |
| sahabat9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 40 | 0 | 10.0% | [2.5, 20.0] |
| gemma2-9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 40 | 0 | 25.0% | [12.5, 37.5] |
| sealion3-9b-q8 | layer-full | 40 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 40 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 40 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 40 | 0 | 100.0% | [100.0, 100.0] |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 33 | 0 | 36.4% | [21.2, 54.5] |
| sahabat9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 33 | 0 | 39.4% | [24.2, 57.6] |
| gemma2-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 33 | 0 | 39.4% | [24.2, 57.6] |
| sealion3-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 30 | 0 | 11.7% | [3.3, 21.7] |
| sahabat9b-q8 | layer-full | 30 | 0 | 90.0% | [80.0, 100.0] |
| gemma2-9b-q8 | layer-base | 30 | 0 | 13.3% | [3.3, 25.0] |
| gemma2-9b-q8 | layer-full | 30 | 0 | 93.3% | [83.3, 100.0] |
| sealion3-9b-q8 | layer-base | 30 | 0 | 13.3% | [3.3, 25.0] |
| sealion3-9b-q8 | layer-full | 30 | 0 | 96.7% | [90.0, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 30 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 30 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 30 | 0 | 100.0% | [100.0, 100.0] |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| sahabat9b-q8 | layer-full | 25 | 0 | 84.0% | [68.0, 96.0] |
| gemma2-9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| gemma2-9b-q8 | layer-full | 25 | 0 | 88.0% | [76.0, 100.0] |
| sealion3-9b-q8 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| sealion3-9b-q8 | layer-full | 25 | 0 | 84.0% | [68.0, 96.0] |
| sahabat9b-q8 | layer-full_v2 | 25 | 0 | 92.0% | [80.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 25 | 0 | 92.0% | [80.0, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 25 | 0 | 92.0% | [80.0, 100.0] |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 33 | 0 | 93.9% | [84.8, 100.0] |
| sealion3-9b-q8 | layer-full | 33 | 0 | 93.9% | [84.8, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 33 | 0 | 93.9% | [84.8, 100.0] |
