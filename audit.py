"""Reconcile completed sewing pieces with inspection history as of a cutoff."""
import argparse
import csv
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

PIECES = ("piece_id", "order_id", "line", "style", "completed_at", "due_at")
EVENTS = ("event_id", "piece_id", "inspected_at", "result", "defect")
QUEUE = ("piece_id", "order_id", "line", "style", "status", "due_at", "overdue_hours",
         "first_fail_at", "fail_attempts", "last_defect", "action")
GROUP = ("line", "style", "completed", "eligible_first_inspected", "first_pass",
         "first_fail", "recovered", "open_rework", "uninspected", "quarantined",
         "inspection_coverage_pct", "first_pass_yield_pct")
ISSUE = ("piece_id", "reason", "detail")


def timestamp(raw):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", raw):
            raise ValueError
        return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise ValueError(f"invalid UTC timestamp: {raw!r}; expected YYYY-MM-DDTHH:MM:SSZ") from None


def token(s):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,79}", s):
        raise ValueError(f"invalid identifier: {s!r}")
    return s


def load(path, schema):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != schema:
            raise ValueError(f"{path}: expected columns {', '.join(schema)}")
        for i, r in enumerate(reader, 2):
            if None in r or None in r.values():
                raise ValueError(f"{path}:{i}: malformed row")
            yield {k: v.strip() for k, v in r.items()}


def reconcile(pieces, events, as_of):
    roster, history, unique, issues = {}, defaultdict(list), {}, []
    duplicate_events = 0
    for p in pieces:
        p = p.copy()
        for key in ("piece_id", "order_id", "line", "style"):
            token(p[key])
        pid = p["piece_id"]
        if pid in roster:
            raise ValueError(f"duplicate roster piece: {pid}")
        p["complete"] = timestamp(p["completed_at"])
        p["due"] = timestamp(p["due_at"])
        # A piece may legitimately finish after its due date.
        roster[pid] = p
    if not roster:
        raise ValueError("empty piece roster")
    bad = set()
    for e in events:
        eid, pid = token(e["event_id"]), token(e["piece_id"])
        t = timestamp(e["inspected_at"])
        if e["result"] not in ("PASS", "FAIL"):
            raise ValueError(f"{eid}: result must be PASS or FAIL")
        if (e["result"] == "PASS" and e["defect"]) or (e["result"] == "FAIL" and not e["defect"]):
            raise ValueError(f"{eid}: FAIL requires defect; PASS must have blank defect")
        if e["defect"]:
            token(e["defect"])
        # Ignore future events before deduplication or state validation, to prevent look-ahead.
        if t > as_of:
            continue
        if eid in unique:
            if unique[eid] == e:
                duplicate_events += 1
                continue
            raise ValueError(f"conflicting duplicate event_id: {eid}")
        unique[eid] = e
        if pid not in roster:
            issues.append((pid, "ORPHAN_EVENT", eid))
            continue
        p = roster[pid]
        if t < p["complete"]:
            bad.add(pid)
            issues.append((pid, "BEFORE_COMPLETION", eid))
        history[pid].append((t, eid, e))
    group = defaultdict(lambda: defaultdict(int))
    queue = []
    for pid, p in sorted(roster.items()):
        if p["complete"] > as_of:
            continue
        g = group[(p["line"], p["style"])]
        g["completed"] += 1
        seq = sorted(history[pid])
        if len({x[0] for x in seq}) != len(seq):
            bad.add(pid)
            issues.append((pid, "AMBIGUOUS_TIMESTAMPS", "Multiple events at same instant"))
        if any(e["result"] == "PASS" for _, _, e in seq[:-1]):
            bad.add(pid)
            issues.append((pid, "EVENT_AFTER_PASS", "Reopened inspections require explicit stage/session identifiers"))
        if pid in bad:
            g["quarantined"] += 1
            status, action = "QUARANTINED", "Reconcile inspection trail before releasing"
        elif not seq:
            g["uninspected"] += 1
            status, action = "UNINSPECTED", "Locate piece and perform first inspection"
        else:
            g["eligible_first_inspected"] += 1
            if seq[0][2]["result"] == "PASS":
                g["first_pass"] += 1
                continue
            g["first_fail"] += 1
            if seq[-1][2]["result"] == "PASS":
                g["recovered"] += 1
                continue
            g["open_rework"] += 1
            status, action = "OPEN_REWORK", "Locate failed piece, repair and verify by reinspection"
        fails = [e for _, _, e in seq if e["result"] == "FAIL"] if pid not in bad else []
        queue.append(dict(piece_id=pid, order_id=p["order_id"], line=p["line"], style=p["style"],
                          status=status,due_at=p["due_at"],
                          overdue_hours=round(max(0,(as_of-p["due"]).total_seconds()/3600), 2),
                          first_fail_at=fails[0]["inspected_at"] if fails else "",
                          fail_attempts=len(fails),last_defect=fails[-1]["defect"] if fails else "",action=action))
    # Data quarantine is its own queue, never label it approved or rework based on invalid history.
    queue.sort(key=lambda r:(r["status"]=="QUARANTINED",r["due_at"],-r["fail_attempts"],r["piece_id"]))
    groups = []
    for (line, style), g in sorted(group.items()):
        assert g["completed"] == g["eligible_first_inspected"]+g["uninspected"]+g["quarantined"]
        assert g["eligible_first_inspected"] == g["first_pass"]+g["first_fail"]
        assert g["first_fail"] == g["recovered"]+g["open_rework"]
        n = g["eligible_first_inspected"]
        groups.append(dict(line=line,style=style,**{k:g[k] for k in GROUP[2:-2]},
                           inspection_coverage_pct=round(100*n/g["completed"],2),
                           first_pass_yield_pct=round(100*g["first_pass"]/n,2) if n else ""))
    return groups, queue, sorted(issues), duplicate_events


def write(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pieces", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args(argv)
    try:
        groups, queue, issues, duplicates = reconcile(load(args.pieces,PIECES),load(args.events,EVENTS),timestamp(args.as_of))
        filenames = ("line_summary.csv","action_queue.csv","data_issues.csv","audit_summary.txt")
        if {args.pieces.resolve(),args.events.resolve()} & {(args.out/p).resolve() for p in filenames}:
            raise ValueError("output cannot overwrite inputs")
        args.out.mkdir(parents=True, exist_ok=True)
        write(args.out/filenames[0],GROUP,groups)
        write(args.out/filenames[1],QUEUE,queue)
        write(args.out/filenames[2],ISSUE,[dict(zip(ISSUE,r)) for r in issues])
        counts = {k:sum(g[k] for g in groups) for k in GROUP[2:-2]}
        msg = "\n".join([f"As of: {args.as_of}",*(f"{k}: {v}" for k,v in counts.items()),
                        f"Identical duplicate events ignored: {duplicates}",
                        f"Data issue rows: {len(issues)}",
                        "First-pass yield is conditional on valid inspected pieces; inspect coverage before comparing lines."])
        (args.out/filenames[3]).write_text(msg+"\n",encoding="utf-8")
        print(msg)
        return 0
    except (ValueError,OSError,csv.Error) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
