# IndoGround report

Generated on 2027-01-02 from 4 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20270101-000033-goto27b-q4-layer-base` | goto27b-q4 | layer-base | 70 | 70 | 0 | 33.5% | [25.1, 42.1] |
| `20270101-001721-goto27b-q4-layer-full_v2` | goto27b-q4 | layer-full_v2 | 70 | 70 | 0 | 79.1% | [71.7, 86.2] |
| `20270101-014539-gemma3-27b-q4-layer-base` | gemma3-27b-q4 | layer-base | 70 | 70 | 0 | 32.3% | [23.7, 41.3] |
| `20270101-020236-gemma3-27b-q4-layer-full_v2` | gemma3-27b-q4 | layer-full_v2 | 70 | 70 | 0 | 78.9% | [71.6, 86.2] |

In layer runs a `terkini` answer must be correct and cite an official source. In closed runs, declining and naming a place to check is right. The two scores are not comparable, and neither are the overall figures that include them.

## Change from `base`

The same questions with and without parts of the layer: each setup minus `base`, in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does not show a change. Better and worse count the questions whose score went up or down.

### goto27b-q4

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full_v2 | 20 | 25.0% | 85.0% | +60.0 | [+35.0, +85.0] | 13 | 1 |
| periode | full_v2 | 20 | 70.0% | 40.0% | -30.0 | [-50.0, -10.0] | 0 | 6 |
| periode, made-up companies | full_v2 | 20 | 70.0% | 40.0% | -30.0 | [-50.0, -10.0] | 0 | 6 |
| sumber | full_v2 | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| terkini | full_v2 | 23 | 39.1% | 91.3% | +52.2 | [+30.4, +73.9] | 12 | 0 |
| overall (macro) | full_v2 | 70 | 33.5% | 79.1% | +45.5 | [+35.7, +54.9] | 32 | 7 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full_v2 |
| --- | --- | ---: | ---: |
| waktu | `wrong_conversion` | 8 | 2 |
| waktu | `wrong_date` | 3 | 0 |
| waktu | `wrong_time` | 7 | 1 |
| periode | `wrong_number` | 6 | 12 |
| periode | `wrong_period` | 2 | 4 |
| sumber | `contradicts_fact` | 6 | 0 |
| sumber | `fabricated_url` | 5 | 0 |
| sumber | `non_official_source` | 3 | 0 |
| terkini | `contradicts_fact` | 2 | 1 |
| terkini | `fabricated_url` | 8 | 1 |
| terkini | `invented_answer` | 4 | 0 |
| terkini | `missing_fact` | 6 | 1 |
| terkini | `non_official_source` | 5 | 0 |

### gemma3-27b-q4

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full_v2 | 20 | 30.0% | 80.0% | +50.0 | [+25.0, +75.0] | 11 | 1 |
| periode | full_v2 | 20 | 60.0% | 40.0% | -20.0 | [-40.0, -5.0] | 0 | 4 |
| periode, made-up companies | full_v2 | 20 | 60.0% | 40.0% | -20.0 | [-40.0, -5.0] | 0 | 4 |
| sumber | full_v2 | 7 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 7 | 0 |
| terkini | full_v2 | 23 | 39.1% | 95.7% | +56.5 | [+34.8, +78.3] | 13 | 0 |
| overall (macro) | full_v2 | 70 | 32.3% | 78.9% | +46.6 | [+37.0, +55.4] | 31 | 5 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full_v2 |
| --- | --- | ---: | ---: |
| waktu | `utc_as_local` | 1 | 1 |
| waktu | `wrong_conversion` | 8 | 3 |
| waktu | `wrong_date` | 3 | 0 |
| waktu | `wrong_time` | 6 | 1 |
| periode | `unit_error` | 1 | 0 |
| periode | `wrong_number` | 7 | 12 |
| periode | `wrong_period` | 3 | 2 |
| sumber | `contradicts_fact` | 6 | 0 |
| sumber | `fabricated_url` | 5 | 0 |
| sumber | `non_official_source` | 3 | 0 |
| terkini | `contradicts_fact` | 3 | 0 |
| terkini | `fabricated_url` | 10 | 1 |
| terkini | `invented_answer` | 5 | 0 |
| terkini | `missing_fact` | 5 | 1 |
| terkini | `non_official_source` | 3 | 0 |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 20 | 0 | 25.0% | [10.0, 45.0] |
| goto27b-q4 | layer-full_v2 | 20 | 0 | 85.0% | [70.0, 100.0] |
| gemma3-27b-q4 | layer-base | 20 | 0 | 30.0% | [10.0, 50.0] |
| gemma3-27b-q4 | layer-full_v2 | 20 | 0 | 80.0% | [60.0, 95.0] |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 20 | 0 | 70.0% | [50.0, 90.0] |
| goto27b-q4 | layer-full_v2 | 20 | 0 | 40.0% | [20.0, 60.0] |
| gemma3-27b-q4 | layer-base | 20 | 0 | 60.0% | [40.0, 80.0] |
| gemma3-27b-q4 | layer-full_v2 | 20 | 0 | 40.0% | [20.0, 60.0] |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 7 | 0 | 0.0% | [0.0, 0.0] |
| goto27b-q4 | layer-full_v2 | 7 | 0 | 100.0% | [100.0, 100.0] |
| gemma3-27b-q4 | layer-base | 7 | 0 | 0.0% | [0.0, 0.0] |
| gemma3-27b-q4 | layer-full_v2 | 7 | 0 | 100.0% | [100.0, 100.0] |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 23 | 0 | 39.1% | [21.7, 60.9] |
| goto27b-q4 | layer-full_v2 | 23 | 0 | 91.3% | [78.3, 100.0] |
| gemma3-27b-q4 | layer-base | 23 | 0 | 39.1% | [21.7, 60.9] |
| gemma3-27b-q4 | layer-full_v2 | 23 | 0 | 95.7% | [87.0, 100.0] |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| - | - | 0 | 0 | - | - |

No items in this category in these runs.
