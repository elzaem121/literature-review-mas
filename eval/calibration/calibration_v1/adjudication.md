# calibration_v1: label adjudication (2026-11-29)

The owner changed four of their own labels (the first three on 2026-11-29 and i11 later the same day, after reviewing the judges' disagreements) after seeing both judges' calibration results (the numbers in
`eval/reports/2b_block_a.md`). The original labels are kept in `labels_original.csv` next to `labels.csv` in the data
folder. Because these labels were adjusted after the judges' verdicts were known, `calibration_v1` can no longer be
read as an untouched test: `calibration_v2` was built as that test but the owner chose not to label it; v1 is both development and test set (`docs/decisions.md`).

| Item | Original | Now | Reason (the owner's) |
| --- | --- | --- | --- |
| i20 | supported | partial | The value says 201; the text says 200 |
| i18 | supported | unsupported | The value says "teenage"; the text is children aged 8-12, "pre-adolescent" |
| i16 | supported | unsupported | The chunks do not address limitations at all |
| i11 | supported | partial | The judge was right (the owner's review of the 7 disagreements) |
