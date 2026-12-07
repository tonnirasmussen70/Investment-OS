"""Local observation history; cloud filesystem durability is not guaranteed."""
import json
import os
import tempfile
from pathlib import Path

def record_observations(path, results, weights):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    records=json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not isinstance(records,list):
        raise ValueError("Ugyldigt historikformat")
    for ticker,r in results.items():
        if not r.get("date") or r["status"]=="BLOCKED":
            continue
        row=dict(ticker=ticker,weights=dict(weights),**{k:r.get(k) for k in ("date","price","status","formation","phase","score")})
        prior=next((x for x in reversed(records) if x["ticker"]==ticker and x.get("weights")==weights),None)
        if prior and (prior["status"],prior["formation"],prior.get("phase"))==(row["status"],row["formation"],row["phase"]):
            continue
        if row not in records:
            records.append(row)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".radar-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(records,f,ensure_ascii=False,indent=2,allow_nan=False)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return records
