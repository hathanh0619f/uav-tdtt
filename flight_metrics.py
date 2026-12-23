"""Pure metrics shared by the recorder, history, HUD and reports."""
import math


def efficiency(energy_wh, distance_m):
    if distance_m <= 0:
        return None
    return round(energy_wh * 1000 / distance_m, 2)


def energy_label(metrics):
    value = metrics.get("wh_per_km")
    if value is None:
        watts = metrics.get("mean_power_w")
        return "—" if watts is None else f"{watts:.1f} W (TB)"
    return f"{value:.2f} Wh/km"


def pid_windows(records):
    """Split at commands, disarm, landing and gaps. Do not score a ramp as a step."""
    sections = []
    group = []
    prev = None
    start_z = None
    for row in records:
        active = row.get("mode") not in ("DISARMED","IDLE_ARMED","LAND","RTL_DESCEND","CRASHED")
        gap = prev is not None and row["time_s"] - prev["time_s"] > .5
        if group and (gap or not active or abs(row["target_alt_m"]-group[0]["target_alt_m"]) > .05):
            sections.append((start_z, group))
            group = []
        if active:
            if not group:
                start_z = row["alt_m"] if gap or prev is None else prev["alt_m"]
            group.append(row)
        prev = row
    if group:
        sections.append((start_z,group))
    return [_measure(z, rows) for z,rows in sections
            if len(rows)>=10 and rows[-1]["time_s"]-rows[0]["time_s"]>=1.9999]


def _measure(z0,rows):
    ref = rows[0]["target_alt_m"]
    t0, t1 = rows[0]["time_s"],rows[-1]["time_s"]
    step = ref-z0
    err = [ref-r["alt_m"] for r in rows]
    steady = [e for e,r in zip(err,rows) if r["time_s"]>=t1-1]
    signs=[e>0 for e in err if abs(e)>.12]
    result = dict(start_s=t0,end_s=t1,target_m=ref, rise_time_s=None,
                  settling_time_s=None,overshoot_pct=None,
                  direction="giữ" if abs(step)<2 else ("tăng" if step>0 else "giảm"),
                  steady_err_m=round(sum(steady)/len(steady),3),
                  oscillations=sum(a!=b for a,b in zip(signs,signs[1:])),
                  rmse_m=round(math.sqrt(sum(e*e for e in err)/len(err)),3))
    if abs(step)>=2:
        response=[1-e/step for e in err]
        def crossing(level):
            return next((r["time_s"] for r,v in zip(rows,response) if v>=level),None)
        lo,hi=crossing(.1),crossing(.9)
        if hi is not None:
            result["rise_time_s"]=round(hi-lo,3)
        result["overshoot_pct"]=round(max(0.,max(response)-1)*100,2)
        last=max((i for i,e in enumerate(err) if abs(e)>.05*abs(step)),default=-1)
        if last+1<len(rows) and t1-rows[last+1]["time_s"]>=.5:
            result["settling_time_s"]=round(rows[last+1]["time_s"]-t0,3)
    return result
