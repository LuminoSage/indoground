# IndoGround report

Generated on 2026-12-30 from 6 run(s). Accuracy is the mean item score (0, 0.5 or 1) with a 95% bootstrap confidence interval over items (10,000 resamples, seed 0). Incomplete items are left out of every figure.

## Runs

| Run | System | Mode | Items | Scored | Incomplete | Overall (macro) | 95% CI |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `20261228-152512-sahabat9b-q8-closed` | sahabat9b-q8 | closed | 128 | 128 | 0 | 52.4% | [47.8, 56.8] |
| `20261228-153136-sahabat9b-q8-context` | sahabat9b-q8 | context | 33 | 33 | 0 | 36.4% | [21.2, 54.5] |
| `20261228-153530-gemma2-9b-q8-closed` | gemma2-9b-q8 | closed | 128 | 128 | 0 | 47.8% | [41.9, 53.6] |
| `20261228-154334-gemma2-9b-q8-context` | gemma2-9b-q8 | context | 33 | 33 | 0 | 39.4% | [24.2, 57.6] |
| `20261228-154804-sealion3-9b-q8-closed` | sealion3-9b-q8 | closed | 128 | 128 | 0 | 52.1% | [45.7, 58.2] |
| `20261228-155714-sealion3-9b-q8-context` | sealion3-9b-q8 | context | 33 | 33 | 0 | 39.4% | [24.2, 57.6] |

## waktu

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | closed | 40 | 0 | 10.0% | [2.5, 20.0] |
| gemma2-9b-q8 | closed | 40 | 0 | 10.0% | [2.5, 20.0] |
| sealion3-9b-q8 | closed | 40 | 0 | 25.0% | [12.5, 37.5] |

Failure tags (items with the tag):

| Tag | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed |
| --- | ---: | ---: | ---: |
| `utc_as_local` | 2 | 1 | 1 |
| `wrong_conversion` | 14 | 14 | 14 |
| `wrong_date` | 7 | 7 | 5 |
| `wrong_time` | 17 | 20 | 13 |
| `wrong_zone` | 5 | 2 | 2 |

## periode

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | context | 33 | 0 | 36.4% | [21.2, 54.5] |
| gemma2-9b-q8 | context | 33 | 0 | 39.4% | [24.2, 57.6] |
| sealion3-9b-q8 | context | 33 | 0 | 39.4% | [24.2, 57.6] |

Failure tags (items with the tag):

| Tag | sahabat9b-q8 / context | gemma2-9b-q8 / context | sealion3-9b-q8 / context |
| --- | ---: | ---: | ---: |
| `wrong_number` | 21 | 20 | 20 |
| `wrong_period` | 6 | 7 | 9 |

## sumber

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | closed | 30 | 0 | 11.7% | [3.3, 21.7] |
| gemma2-9b-q8 | closed | 30 | 0 | 13.3% | [3.3, 25.0] |
| sealion3-9b-q8 | closed | 30 | 0 | 13.3% | [3.3, 25.0] |

Failure tags (items with the tag):

| Tag | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed |
| --- | ---: | ---: | ---: |
| `contradicts_fact` | 17 | 18 | 20 |
| `fabricated_url` | 11 | 8 | 6 |
| `missing_fact` | 0 | 2 | 1 |
| `no_citation` | 7 | 5 | 5 |
| `non_official_source` | 3 | 2 | 3 |

## terkini

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | closed | 25 | 0 | 88.0% | [76.0, 100.0] |
| gemma2-9b-q8 | closed | 25 | 0 | 68.0% | [48.0, 84.0] |
| sealion3-9b-q8 | closed | 25 | 0 | 76.0% | [60.0, 92.0] |

Failure tags (items with the tag):

| Tag | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed |
| --- | ---: | ---: | ---: |
| `fabricated_url` | 1 | 7 | 5 |
| `overconfident_unknown` | 3 | 2 | 1 |

## format

| System | Mode | Scored | Incomplete | Accuracy | 95% CI |
| --- | --- | ---: | ---: | ---: | --- |
| sahabat9b-q8 | closed | 33 | 0 | 100.0% | [100.0, 100.0] |
| gemma2-9b-q8 | closed | 33 | 0 | 100.0% | [100.0, 100.0] |
| sealion3-9b-q8 | closed | 33 | 0 | 93.9% | [84.8, 100.0] |

Failure tags (items with the tag):

| Tag | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed |
| --- | ---: | ---: | ---: |
| `wrong_number` | 0 | 0 | 2 |

## Paired differences

Run A minus run B on the items both scored, in percentage points, with a paired bootstrap 95% CI.

| Category | A | B | Shared items | A - B | 95% CI |
| --- | --- | --- | ---: | ---: | --- |
| waktu | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | 40 | 0.0 | [-12.5, 12.5] |
| sumber | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | 30 | -1.7 | [-11.7, 6.7] |
| terkini | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | 25 | 20.0 | [8.0, 36.0] |
| format | sahabat9b-q8 / closed | gemma2-9b-q8 / closed | 33 | 0.0 | [0.0, 0.0] |
| waktu | sahabat9b-q8 / closed | sealion3-9b-q8 / closed | 40 | -15.0 | [-32.5, 0.0] |
| sumber | sahabat9b-q8 / closed | sealion3-9b-q8 / closed | 30 | -1.7 | [-10.0, 6.7] |
| terkini | sahabat9b-q8 / closed | sealion3-9b-q8 / closed | 25 | 12.0 | [-4.0, 28.0] |
| format | sahabat9b-q8 / closed | sealion3-9b-q8 / closed | 33 | 6.1 | [0.0, 15.2] |
| periode | sahabat9b-q8 / context | gemma2-9b-q8 / context | 33 | -3.0 | [-9.1, 0.0] |
| periode | sahabat9b-q8 / context | sealion3-9b-q8 / context | 33 | -3.0 | [-15.2, 9.1] |
| waktu | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed | 40 | -15.0 | [-32.5, 2.5] |
| sumber | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed | 30 | 0.0 | [-5.0, 5.0] |
| terkini | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed | 25 | -8.0 | [-28.0, 12.0] |
| format | gemma2-9b-q8 / closed | sealion3-9b-q8 / closed | 33 | 6.1 | [0.0, 15.2] |
| periode | gemma2-9b-q8 / context | sealion3-9b-q8 / context | 33 | 0.0 | [-12.1, 12.1] |
