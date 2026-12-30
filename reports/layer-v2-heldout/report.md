# IndoGround report

Generated on 2026-12-30 from 9 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20261230-004913-sahabat9b-q8-layer-base` | sahabat9b-q8 | layer-base | 70 | 70 | 0 | 30.2% | [22.0, 38.6] |
| `20261230-005335-sahabat9b-q8-layer-full` | sahabat9b-q8 | layer-full | 70 | 70 | 0 | 75.3% | [67.7, 82.7] |
| `20261230-010144-sahabat9b-q8-layer-full_v2` | sahabat9b-q8 | layer-full_v2 | 70 | 70 | 0 | 76.4% | [68.9, 83.8] |
| `20261230-012509-gemma2-9b-q8-layer-base` | gemma2-9b-q8 | layer-base | 70 | 70 | 0 | 29.0% | [20.9, 37.1] |
| `20261230-013137-gemma2-9b-q8-layer-full` | gemma2-9b-q8 | layer-full | 70 | 70 | 0 | 75.3% | [67.7, 82.8] |
| `20261230-015731-gemma2-9b-q8-layer-full_v2` | gemma2-9b-q8 | layer-full_v2 | 70 | 70 | 0 | 76.4% | [68.9, 83.8] |
| `20261230-022144-sealion3-9b-q8-layer-base` | sealion3-9b-q8 | layer-base | 70 | 70 | 0 | 29.3% | [21.0, 37.7] |
| `20261230-022915-sealion3-9b-q8-layer-full` | sealion3-9b-q8 | layer-full | 70 | 70 | 0 | 71.8% | [61.2, 81.4] |
| `20261230-025203-sealion3-9b-q8-layer-full_v2` | sealion3-9b-q8 | layer-full_v2 | 70 | 70 | 0 | 76.4% | [68.9, 83.8] |

In layer runs a `terkini` answer must be correct and cite an official source. In closed runs, declining and naming a place to check is right. The two scores are not comparable, and neither are the overall figures that include them.

## Change from `base`

The same questions with and without parts of the layer: each setup minus `base`, in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does not show a change. Better and worse count the questions whose score went up or down.

### sahabat9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full | 20 | 15.0% | 75.0% | +60.0 | [+40.0, +80.0] | 12 | 0 |
| waktu | full_v2 | 20 | 15.0% | 75.0% | +60.0 | [+40.0, +80.0] | 12 | 0 |
| periode | full | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +15.0] | 3 | 5 |
| periode | full_v2 | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +15.0] | 3 | 5 |
| periode, made-up companies | full | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +15.0] | 3 | 5 |
| periode, made-up companies | full_v2 | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +15.0] | 3 | 5 |
| sumber | full | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| sumber | full_v2 | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| terkini | full | 23 | 60.9% | 91.3% | +30.4 | [+13.0, +47.8] | 7 | 0 |
| terkini | full_v2 | 23 | 60.9% | 95.7% | +34.8 | [+17.4, +56.5] | 8 | 0 |
| overall (macro) | full | 70 | 30.2% | 75.3% | +45.1 | [+35.3, +54.9] | 29 | 5 |
| overall (macro) | full_v2 | 70 | 30.2% | 76.4% | +46.2 | [+36.4, +56.0] | 30 | 5 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `utc_as_local` | 1 | 0 | 0 |
| waktu | `wrong_conversion` | 10 | 4 | 4 |
| waktu | `wrong_date` | 3 | 0 | 0 |
| waktu | `wrong_time` | 7 | 1 | 1 |
| periode | `wrong_number` | 11 | 13 | 13 |
| periode | `wrong_period` | 5 | 0 | 0 |
| sumber | `contradicts_fact` | 7 | 0 | 0 |
| sumber | `fabricated_url` | 2 | 0 | 0 |
| sumber | `no_citation` | 1 | 0 | 0 |
| terkini | `contradicts_fact` | 1 | 0 | 0 |
| terkini | `fabricated_url` | 1 | 0 | 0 |
| terkini | `invented_answer` | 1 | 0 | 0 |
| terkini | `missing_fact` | 7 | 2 | 1 |
| terkini | `no_citation` | 4 | 2 | 1 |

### gemma2-9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full | 20 | 10.0% | 75.0% | +65.0 | [+40.0, +90.0] | 14 | 1 |
| waktu | full_v2 | 20 | 10.0% | 75.0% | +65.0 | [+40.0, +90.0] | 14 | 1 |
| periode | full | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +20.0] | 3 | 5 |
| periode | full_v2 | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +20.0] | 3 | 5 |
| periode, made-up companies | full | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +20.0] | 3 | 5 |
| periode, made-up companies | full_v2 | 20 | 45.0% | 35.0% | -10.0 | [-35.0, +20.0] | 3 | 5 |
| sumber | full | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| sumber | full_v2 | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| terkini | full | 23 | 60.9% | 91.3% | +30.4 | [+13.0, +47.8] | 7 | 0 |
| terkini | full_v2 | 23 | 60.9% | 95.7% | +34.8 | [+17.4, +56.5] | 8 | 0 |
| overall (macro) | full | 70 | 29.0% | 75.3% | +46.4 | [+35.8, +56.4] | 31 | 6 |
| overall (macro) | full_v2 | 70 | 29.0% | 76.4% | +47.4 | [+36.7, +57.6] | 32 | 6 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `wrong_conversion` | 10 | 4 | 4 |
| waktu | `wrong_date` | 3 | 0 | 0 |
| waktu | `wrong_time` | 8 | 1 | 1 |
| periode | `wrong_number` | 11 | 13 | 13 |
| periode | `wrong_period` | 4 | 0 | 0 |
| sumber | `contradicts_fact` | 7 | 0 | 0 |
| sumber | `fabricated_url` | 1 | 0 | 0 |
| sumber | `no_citation` | 1 | 0 | 0 |
| terkini | `contradicts_fact` | 1 | 0 | 0 |
| terkini | `fabricated_url` | 3 | 1 | 1 |
| terkini | `missing_fact` | 7 | 2 | 1 |
| terkini | `no_citation` | 1 | 1 | 0 |

### sealion3-9b-q8

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full | 20 | 15.0% | 75.0% | +60.0 | [+40.0, +80.0] | 12 | 0 |
| waktu | full_v2 | 20 | 15.0% | 75.0% | +60.0 | [+40.0, +80.0] | 12 | 0 |
| periode | full | 20 | 50.0% | 35.0% | -15.0 | [-40.0, +10.0] | 2 | 5 |
| periode | full_v2 | 20 | 50.0% | 35.0% | -15.0 | [-40.0, +10.0] | 2 | 5 |
| periode, made-up companies | full | 20 | 50.0% | 35.0% | -15.0 | [-40.0, +10.0] | 2 | 5 |
| periode, made-up companies | full_v2 | 20 | 50.0% | 35.0% | -15.0 | [-40.0, +10.0] | 2 | 5 |
| sumber | full | 7 | 0.0% | 85.7% | +85.7 | [+57.1, +100.0] | 6 | 0 |
| sumber | full_v2 | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| terkini | full | 23 | 52.2% | 91.3% | +39.1 | [+21.7, +60.9] | 9 | 0 |
| terkini | full_v2 | 23 | 52.2% | 95.7% | +43.5 | [+21.7, +65.2] | 10 | 0 |
| overall (macro) | full | 70 | 29.3% | 71.8% | +42.5 | [+30.5, +53.5] | 29 | 5 |
| overall (macro) | full_v2 | 70 | 29.3% | 76.4% | +47.1 | [+37.4, +56.6] | 31 | 5 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full | full_v2 |
| --- | --- | ---: | ---: | ---: |
| waktu | `wrong_conversion` | 10 | 4 | 4 |
| waktu | `wrong_date` | 3 | 0 | 0 |
| waktu | `wrong_time` | 7 | 1 | 1 |
| periode | `wrong_number` | 10 | 13 | 13 |
| periode | `wrong_period` | 5 | 1 | 1 |
| sumber | `contradicts_fact` | 6 | 0 | 0 |
| sumber | `fabricated_url` | 2 | 0 | 0 |
| sumber | `missing_fact` | 0 | 1 | 0 |
| sumber | `no_citation` | 0 | 1 | 0 |
| terkini | `contradicts_fact` | 2 | 0 | 0 |
| terkini | `fabricated_url` | 6 | 1 | 1 |
| terkini | `invented_answer` | 1 | 0 | 0 |
| terkini | `missing_fact` | 6 | 2 | 1 |
| terkini | `no_citation` | 0 | 1 | 0 |
| terkini | `non_official_source` | 2 | 0 | 0 |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 20 | 0 | 15.0% | [0.0, 30.0] |
| sahabat9b-q8 | layer-full | 20 | 0 | 75.0% | [55.0, 90.0] |
| sahabat9b-q8 | layer-full_v2 | 20 | 0 | 75.0% | [55.0, 90.0] |
| gemma2-9b-q8 | layer-base | 20 | 0 | 10.0% | [0.0, 25.0] |
| gemma2-9b-q8 | layer-full | 20 | 0 | 75.0% | [55.0, 90.0] |
| gemma2-9b-q8 | layer-full_v2 | 20 | 0 | 75.0% | [55.0, 90.0] |
| sealion3-9b-q8 | layer-base | 20 | 0 | 15.0% | [0.0, 30.0] |
| sealion3-9b-q8 | layer-full | 20 | 0 | 75.0% | [55.0, 90.0] |
| sealion3-9b-q8 | layer-full_v2 | 20 | 0 | 75.0% | [55.0, 90.0] |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 20 | 0 | 45.0% | [25.0, 65.0] |
| sahabat9b-q8 | layer-full | 20 | 0 | 35.0% | [15.0, 55.0] |
| sahabat9b-q8 | layer-full_v2 | 20 | 0 | 35.0% | [15.0, 55.0] |
| gemma2-9b-q8 | layer-base | 20 | 0 | 45.0% | [25.0, 65.0] |
| gemma2-9b-q8 | layer-full | 20 | 0 | 35.0% | [15.0, 55.0] |
| gemma2-9b-q8 | layer-full_v2 | 20 | 0 | 35.0% | [15.0, 55.0] |
| sealion3-9b-q8 | layer-base | 20 | 0 | 50.0% | [30.0, 70.0] |
| sealion3-9b-q8 | layer-full | 20 | 0 | 35.0% | [15.0, 55.0] |
| sealion3-9b-q8 | layer-full_v2 | 20 | 0 | 35.0% | [15.0, 55.0] |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 7 | 0 | 0.0% | [0.0, 0.0] |
| sahabat9b-q8 | layer-full | 7 | 0 | 100.0% | [100.0, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 7 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-base | 7 | 0 | 0.0% | [0.0, 0.0] |
| gemma2-9b-q8 | layer-full | 7 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 7 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | layer-base | 7 | 0 | 0.0% | [0.0, 0.0] |
| sealion3-9b-q8 | layer-full | 7 | 0 | 85.7% | [57.1, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 7 | 0 | 100.0% | [100.0, 100.0] |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | layer-base | 23 | 0 | 60.9% | [39.1, 78.3] |
| sahabat9b-q8 | layer-full | 23 | 0 | 91.3% | [78.3, 100.0] |
| sahabat9b-q8 | layer-full_v2 | 23 | 0 | 95.7% | [87.0, 100.0] |
| gemma2-9b-q8 | layer-base | 23 | 0 | 60.9% | [39.1, 78.3] |
| gemma2-9b-q8 | layer-full | 23 | 0 | 91.3% | [78.3, 100.0] |
| gemma2-9b-q8 | layer-full_v2 | 23 | 0 | 95.7% | [87.0, 100.0] |
| sealion3-9b-q8 | layer-base | 23 | 0 | 52.2% | [30.4, 73.9] |
| sealion3-9b-q8 | layer-full | 23 | 0 | 91.3% | [78.3, 100.0] |
| sealion3-9b-q8 | layer-full_v2 | 23 | 0 | 95.7% | [87.0, 100.0] |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| - | - | 0 | 0 | - | - |

No items in this category in these runs.
