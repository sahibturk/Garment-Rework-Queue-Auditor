# Garment Rework Queue Auditor

Offline, piece-level sewing quality reconciliation for apparel production supervisors, industrial engineers and MIS analysts. The goal is to find pieces that still need repair or inspection before the dispatch deadline, without counting repeated checks as new pieces.

## Problem
The ILO's [Lean Manufacturing Techniques for Garments Industry](https://www.ilo.org/media/420056/download), pp. 101 and 120, documents sewing inspection/repair loops and first-time-through quality metrics. India's [Study for Capacity Building for Apparel Industry, Annexure 9](https://citiindia.org/pdf-uploads/resources/Garment-Study-Annexures-26.02.2018.pdf), p. 127, discusses rework, rejection and inspection documentation. Conventional QA reports often count inspection events instead of individual pieces; a repeat repair can therefore distort the denominator. This batch auditor addresses a narrower decision: which completed pieces have evidence of passing, which remain open, and which records must be reconciled before use?

## Run it

Python 3.11+; standard library only, no API or paid software.

```
git clone https://github.com/sahibturk/Garment-Rework-Queue-Auditor.git
cd Garment-Rework-Queue-Auditor
python audit.py --pieces data/pieces.csv --events data/inspections.csv --as-of 2026-12-01T14:00:00Z --out output
python -m unittest discover -s tests -v
```

Open `output/action_queue.csv` and `output/line_summary.csv` in Excel or any CSV viewer. The included [sample outputs](examples/) use synthetic records. Regenerate input with `python data/generate_sample.py`.

## Sample

At 14:00 UTC there are 12 completed pieces: 5 passed on the first check, 1 recovered from rework, 3 still need rework, 1 has no inspection, and 2 have invalid history. One repeated export event is ignored. A future pass is excluded. The queue contains four actionable pieces and two data quarantines, and the orphan event appears separately in data issues.

| Line | Completed | Valid inspected | First pass | Open rework | Quarantined | Coverage | FPY |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| L1 | 7 | 6 | 3 | 2 | 0 | 85.71% | 50% |
| L2 | 5 | 3 | 2 | 1 | 2 | 60% | 66.67% |

L2's apparently higher FPY must be interpreted with its lower valid inspection coverage. The tool does not rank worker performance.

## Input contract

UTF-8 CSVs with exact header order, no personal information. All timestamps are UTC, strict ISO format YYYY-MM-DDTHH:MM:SSZ. IDs and defect codes must start with an alphanumeric character and contain only alphanumeric characters, spaces, ., _, or - (max 80 chars).

- pieces.csv: piece_id (unique), order_id, line, style, completed_at (sewing completion), due_at (local operational deadline converted to UTC).
- inspections.csv: event_id (unique across source, repeated identical export is allowed), piece_id, inspected_at, result (PASS/FAIL), defect (required for FAIL, empty for PASS).

Use one row per serialized piece and all inspection attempts for the same sewing acceptance gate. If your factory only has bundle-level records, do not create fictitious piece identities; use a bundle-aware system instead. Chronological history can arrive out of order. Future events and future pieces are excluded from the cutoff. Historical snapshots reflect event occurrence time, not ingestion time, so late-arriving records can change historical results.

## Reconciliation and decision rules

- Completed = valid first inspected + uninspected + quarantined.
- Valid first inspected = first pass + first fail. First fail = recovered + open rework.
- Coverage = valid first inspected / completed. FPY = first pass / valid first inspected; blank when denominator is zero.
- A fail followed by one or more fails stays open; a subsequent pass closes the piece. Events before completion, equal timestamps and events after a pass quarantine the piece.
- Exact duplicate event IDs are deduplicated; conflicting IDs and invalid fields fail the batch. Orphan events are recorded for reconciliation.
- Action queue is ordered by due date, repeated failures and piece ID, with quarantines last. Overdue hours are elapsed clock hours, not production shift hours. It does not schedule repair labor or establish shipment eligibility.

## Limitations

Not a certification or buyer AQL sampling tool. Cannot infer defect causes, prove repairs were performed, handle multiple inspection gates without a stage identifier, or measure final shipment yield. Data omissions require human investigation. The 11 tests cover replay, duplicate handling, denominator integrity, quarantine, future exclusion and offline CLI. CI covers Python 3.11–3.13. All examples are synthetic and released with code under MIT.

