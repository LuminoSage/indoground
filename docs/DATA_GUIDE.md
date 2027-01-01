# How to write and verify IndoGround items

The benchmark is only as credible as its gold answers. This guide is for Krish (and any future contributor).

## The three kinds of gold

| Method | Who makes it | Categories | Verification |
| --- | --- | --- | --- |
| `computed` | Code generators | waktu, format, synthetic periode | Unit tests recompute every gold value independently |
| `synthetic` | Code generators | periode (fictional companies) | Same as computed; company names end in `(fiktif)` |
| `official_source` | Krish, by hand | sumber, terkini, real periode | You open the official document and record where the fact is |

Question wording for `official_source` items may be drafted quickly and polished later, but the gold
values, sources and `verified_by` field are always checked by hand against the official document.

## Writing a question

- Write it the way a real user would type it into a chat app. One question per item.
- Mix registers across the set: about 60% formal, 30% casual, 10% Jakarta slang or Indonesian-English mix.
  Tag `slang` or `campur` when you use them.
- Make time-sensitive questions well posed: name the period or date ("per 30 September 2026",
  "pada November 2026") unless the item tests freshness on purpose.
- No politics, elections, religion, or personal data about private people.

## Verifying a fact (official_source items)

1. Find the fact in an official source: the company's investor-relations page or IDX filing, BPS, BMKG, BI, OJK,
   a ministry or agency site. News articles are leads only; never use them as the gold source.
2. Record the source in `provenance.sources`: `url`, `title`, `publisher`, `published` date, and `locator`
   (page number, table name or section).
3. Copy the exact figure and its unit and period. For money, store the value in rupiah as a number
   (4.65 trillion = 4650000000000) and the period code (`Q3-2026`, `9M-2026`, `1H-2026`, `FY-2025`).
4. For `periode` items, add distractors: the year-to-date value when a quarter is asked, and any value an answer
   could confuse it with.
5. Set `as_of` to the date the fact is true for, `verified_by` to your handle, `verified_on` to today,
   `status` to `ready`.

New items you write by hand take the next free id below `1000` in their category file; ids from
`1001` up belong to the generators. A new draft gets `created_on` (today) so that
`indoground data validate --strict` can flag drafts left open for more than 14 days.
6. If two official sources disagree, do not use the item. Note the conflict in `notes` and retire it.

## Held-out questions

`data/heldout/` tests a layer on questions it was not built with. Write them before the next change to the layer, and
do not run that layer on them, or change it because of them, until it is frozen. After a published run they are known
questions: the next version needs new ones. `indoground data heldout` makes the computed part and the checksums; facts
are verified by hand as above.

`data/heldout_companies/` is the second set, written for layer 0.3 (`indoground data heldout --companies`). Ten of its 40
questions are traps: the report does not hold the answer. Show that in the tests, not only in `reason`: find another set
of quarterly figures that fits every figure of the report and gives another answer.

## Allowed source domains

Kept in `configs/sources_allowlist.yaml`. Start with: `*.go.id` (government and agencies, including bps.go.id,
bmkg.go.id, bnpb.go.id), `bi.go.id`, `ojk.go.id`, `idx.co.id`, and each company's own investor-relations domain
(for example `ioh.co.id` for Indosat). Add a domain only when it is the publisher of record.

## Data you may not publish

- Raw PDFs or long passages from reports. Store links and short facts only.
- BMKG data without credit: BMKG requires apps to name BMKG as the data source.
- Anything with personal data.

## Checklist before marking an item ready

- [ ] The question reads naturally in Indonesian.
- [ ] The gold answer is unambiguous, with unit and period.
- [ ] The source is official, opened by you, with a locator.
- [ ] `as_of` is set for anything time-sensitive.
- [ ] `uv run indoground data validate` passes.
