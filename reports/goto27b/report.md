# IndoGround report

Generated on 2027-01-02 from 4 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20270101-003554-goto27b-q4-layer-base` | goto27b-q4 | layer-base | 161 | 161 | 0 | 41.9% | [37.4, 46.3] |
| `20270101-011240-goto27b-q4-layer-full_v2` | goto27b-q4 | layer-full_v2 | 161 | 161 | 0 | 98.7% | [96.6, 100.0] |
| `20270101-022112-gemma3-27b-q4-layer-base` | gemma3-27b-q4 | layer-base | 161 | 161 | 0 | 40.4% | [36.1, 44.6] |
| `20270101-030016-gemma3-27b-q4-layer-full_v2` | gemma3-27b-q4 | layer-full_v2 | 161 | 161 | 0 | 97.6% | [95.2, 100.0] |

In layer runs a `terkini` answer must be correct and cite an official source. In closed runs, declining and naming a place to check is right. The two scores are not comparable, and neither are the overall figures that include them.

## Change from `base`

The same questions with and without parts of the layer: each setup minus `base`, in percentage points, with a paired bootstrap 95% CI. An interval that includes 0 does not show a change. Better and worse count the questions whose score went up or down.

### goto27b-q4

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full_v2 | 40 | 30.0% | 97.5% | +67.5 | [+52.5, +82.5] | 27 | 0 |
| periode | full_v2 | 33 | 72.7% | 100.0% | +27.3 | [+12.1, +42.4] | 9 | 0 |
| periode, real companies | full_v2 | 10 | 90.0% | 100.0% | +10.0 | [0.0, +30.0] | 1 | 0 |
| periode, made-up companies | full_v2 | 23 | 65.2% | 100.0% | +34.8 | [+17.4, +52.2] | 8 | 0 |
| sumber | full_v2 | 30 | 6.7% | 100.0% | +93.3 | [+83.3, +100.0] | 28 | 0 |
| terkini | full_v2 | 25 | 0.0% | 96.0% | +96.0 | [+88.0, +100.0] | 24 | 0 |
| format | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | full_v2 | 161 | 41.9% | 98.7% | +56.8 | [+52.0, +61.6] | 88 | 0 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full_v2 |
| --- | --- | ---: | ---: |
| waktu | `utc_as_local` | 2 | 0 |
| waktu | `wrong_conversion` | 7 | 0 |
| waktu | `wrong_date` | 6 | 1 |
| waktu | `wrong_time` | 18 | 0 |
| waktu | `wrong_zone` | 1 | 0 |
| periode | `wrong_number` | 9 | 0 |
| sumber | `contradicts_fact` | 8 | 0 |
| sumber | `fabricated_url` | 22 | 0 |
| sumber | `non_official_source` | 10 | 0 |
| terkini | `contradicts_fact` | 10 | 0 |
| terkini | `fabricated_url` | 10 | 0 |
| terkini | `missing_fact` | 14 | 1 |
| terkini | `non_official_source` | 5 | 0 |
| terkini | `wrong_number` | 3 | 1 |

### gemma3-27b-q4

| Category | Setup | Items | `base` | With setup | Change | 95% CI | Better | Worse |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| waktu | full_v2 | 40 | 32.5% | 100.0% | +67.5 | [+52.5, +80.0] | 27 | 0 |
| periode | full_v2 | 33 | 69.7% | 100.0% | +30.3 | [+15.2, +45.5] | 10 | 0 |
| periode, real companies | full_v2 | 10 | 90.0% | 100.0% | +10.0 | [0.0, +30.0] | 1 | 0 |
| periode, made-up companies | full_v2 | 23 | 60.9% | 100.0% | +39.1 | [+21.7, +60.9] | 9 | 0 |
| sumber | full_v2 | 30 | 0.0% | 100.0% | +100.0 | [+100.0, +100.0] | 30 | 0 |
| terkini | full_v2 | 25 | 0.0% | 88.0% | +88.0 | [+76.0, +100.0] | 22 | 0 |
| format | full_v2 | 33 | 100.0% | 100.0% | 0.0 | [0.0, 0.0] | 0 | 0 |
| overall (macro) | full_v2 | 161 | 40.4% | 97.6% | +57.2 | [+52.1, +62.0] | 89 | 0 |

Failure tags before and after (items with the tag):

| Category | Tag | base | full_v2 |
| --- | --- | ---: | ---: |
| waktu | `utc_as_local` | 3 | 0 |
| waktu | `wrong_conversion` | 11 | 0 |
| waktu | `wrong_date` | 3 | 0 |
| waktu | `wrong_time` | 12 | 0 |
| periode | `wrong_number` | 10 | 0 |
| periode | `wrong_period` | 2 | 0 |
| sumber | `contradicts_fact` | 10 | 0 |
| sumber | `fabricated_url` | 25 | 0 |
| sumber | `non_official_source` | 16 | 0 |
| terkini | `contradicts_fact` | 8 | 2 |
| terkini | `fabricated_url` | 11 | 0 |
| terkini | `missing_fact` | 16 | 1 |
| terkini | `no_citation` | 0 | 1 |
| terkini | `non_official_source` | 11 | 0 |
| terkini | `wrong_number` | 3 | 1 |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 40 | 0 | 30.0% | [17.5, 45.0] |
| goto27b-q4 | layer-full_v2 | 40 | 0 | 97.5% | [92.5, 100.0] |
| gemma3-27b-q4 | layer-base | 40 | 0 | 32.5% | [20.0, 47.5] |
| gemma3-27b-q4 | layer-full_v2 | 40 | 0 | 100.0% | [100.0, 100.0] |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 33 | 0 | 72.7% | [57.6, 87.9] |
| goto27b-q4 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma3-27b-q4 | layer-base | 33 | 0 | 69.7% | [54.5, 84.8] |
| gemma3-27b-q4 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 30 | 0 | 6.7% | [0.0, 16.7] |
| goto27b-q4 | layer-full_v2 | 30 | 0 | 100.0% | [100.0, 100.0] |
| gemma3-27b-q4 | layer-base | 30 | 0 | 0.0% | [0.0, 0.0] |
| gemma3-27b-q4 | layer-full_v2 | 30 | 0 | 100.0% | [100.0, 100.0] |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| goto27b-q4 | layer-full_v2 | 25 | 0 | 96.0% | [88.0, 100.0] |
| gemma3-27b-q4 | layer-base | 25 | 0 | 0.0% | [0.0, 0.0] |
| gemma3-27b-q4 | layer-full_v2 | 25 | 0 | 88.0% | [76.0, 100.0] |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| goto27b-q4 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| goto27b-q4 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma3-27b-q4 | layer-base | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma3-27b-q4 | layer-full_v2 | 33 | 0 | 100.0% | [100.0, 100.0] |
