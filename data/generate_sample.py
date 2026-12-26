"""Deterministic synthetic fixtures, not real factory records."""
import csv
from pathlib import Path
root=Path(__file__).parent
def write(name,header,rows):
    with (root/name).open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f,lineterminator="\n"); w.writerow(header); w.writerows(rows)
def t(h): return f"2026-12-01T{h}:00Z"
pieces=[(f"P{i:02}", "ORDER-1" if i<8 else "ORDER-2","L1" if i<8 else "L2","SHIRT",t("08:00"),t("12:00" if i<8 else "16:00")) for i in range(1,13)]
pieces.append(("P13","ORDER-2","L2","SHIRT",t("18:00"),t("20:00")))
events=[]
def event(pid,hm,result,defect=""):
    events.append((f"E{len(events)+1:02}",pid,t(hm),result,defect))
event("P01","09:00","PASS")
event("P02","09:05","FAIL","OPEN-SEAM")
event("P02","10:00","PASS")
event("P03","09:10","FAIL","PUCKERING")
event("P03","10:30","FAIL","PUCKERING")
event("P04","09:15","PASS")
event("P05","09:20","FAIL","OPEN-SEAM")
event("P06","09:30","PASS")
event("P08","09:35","PASS")
event("P09","09:40","FAIL","SKIPPED-STITCH")
event("P09","17:00","PASS") # future relative to 14:00
event("P10","09:50","PASS")
event("P10","10:00","FAIL","OPEN-SEAM") # invalid post-pass
event("P11","10:15","PASS")
event("P12","07:55","FAIL","OPEN-SEAM") # before completion
event("P99","11:00","FAIL","PUCKERING") # orphan
events.append(events[3])
write("pieces.csv",("piece_id","order_id","line","style","completed_at","due_at"),pieces)
write("inspections.csv",("event_id","piece_id","inspected_at","result","defect"),list(reversed(events)))
