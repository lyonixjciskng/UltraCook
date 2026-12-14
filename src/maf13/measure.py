"""Local Harness trials. Total tokens are not an invoice or active-context size."""
from statistics import median

def meter(report):
    rows=report.get("records",[])
    counts=[r.get('usage_tokens') for r in rows]
    valid=[n for n in counts if type(n) is int and n>=0]
    starts=[r['startup_ns'] for r in rows if type(r.get('startup_ns')) is int]
    intervals=[(r["started_ns"],r["ended_ns"]) for r in rows if
               type(r.get("started_ns")) is int and type(r.get("ended_ns")) is int
               and 0 <= r["started_ns"] <= r["ended_ns"]]
    return dict(calls=len(rows),returned=sum(r.get('outcome')=='returned' for r in rows),
                measured=len(valid),tokens=sum(valid) if len(valid)==len(rows) else None,
                known_tokens=sum(valid),repairs=len(report.get("repairs",[])),
                startup_median_ms=round(median(starts)/1e6) if starts else None,
                timing_ms=round((max(b for a,b in intervals)-min(a for a,b in intervals))/1e6)
                if intervals and len(intervals)==len(rows) else None)

def compare(before,after):
    """Match like-for-like repeats. Missing inputs or decreased quality block promotion."""
    def index(rows):
        result={}
        for r in rows:
            key=(r["cohort"],r["trial"])
            if not all(isinstance(k,str) and k for k in key) or key in result:
                raise ValueError("invalid_trial")
            result[key]=r
        return result
    a,b=index(before),index(after)
    keys=a.keys()&b.keys()
    metrics=('tokens','calls','repairs','timing_ms')
    def complete(k):
        return all(type(r.get(m)) in (int,float) and 0<=r[m]<float('inf')
                   for r in (a[k],b[k]) for m in metrics)
    matched=[k for k in keys if complete(k)]
    saved={m+'_saved':sum(a[k][m]-b[k][m] for k in matched) for m in metrics}
    suitable=bool(keys) and len(matched)==len(a)==len(b) and all(
        a[k].get('quality')=='accepted' and b[k].get('quality')=='accepted'
        and b[k]['repairs']<=a[k]['repairs'] for k in keys)
    return dict(pairs=len(matched),unpaired=len(a.keys()^b.keys()),incomplete=len(keys)-len(matched),
                eligible=suitable and saved['tokens_saved']>0,**saved)
