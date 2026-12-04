"""Compute behavioural patterns from the collected top-100 data and print a report.

Run src/top100_scan.py first (populates the cache). Everything here reads cache.
"""

import os
import statistics as st
from collections import Counter, defaultdict

import top100_scan as scan

CHIP_LABEL = {
    "bboost": "Bench Boost",
    "3xc": "Triple Captain",
    "wildcard": "Wildcard",
    "freehit": "Free Hit",
    "manager": "Assistant Manager",
}


def build():
    d = scan.collect(100)
    bs, gws = d["bs"], d["finished_gws"]
    el = {e["id"]: e for e in bs["elements"]}
    teams = {t["id"]: t["short_name"] for t in bs["teams"]}

    def pname(pid):
        e = el.get(pid, {})
        return e.get("web_name", str(pid))

    # live points per element per gw
    live_pts = {}
    for gw in gws:
        live_pts[gw] = {
            e["id"]: e["stats"]["total_points"] for e in d["live"][gw]["elements"]
        }

    rows = []  # flat per entry/gw
    per_entry = defaultdict(dict)
    for ent in d["entries"]:
        eid = ent["entry"]
        h = d["hist"][eid]
        chips_by_gw = {c["event"]: c["name"] for c in h.get("chips", [])}
        cur = {r["event"]: r for r in h["current"]}
        for gw in gws:
            hp = cur.get(gw)
            pk = d["picks"].get((eid, gw))
            if not hp or not pk:
                continue
            cap_id, cap_mult, vice_id = None, 1, None
            bench_ids = []
            for p in pk["picks"]:
                if p["is_captain"]:
                    cap_id, cap_mult = p["element"], p["multiplier"]
                if p.get("is_vice_captain"):
                    vice_id = p["element"]
                if p["position"] >= 12:
                    bench_ids.append(p["element"])
            row = {
                "eid": eid,
                "name": ent["player_name"],
                "gw": gw,
                "points": hp["points"],
                "overall_rank": hp["overall_rank"],
                "transfers": hp["event_transfers"],
                "hit": hp["event_transfers_cost"],
                "bench_pts": hp["points_on_bench"],
                "value": hp["value"] / 10,
                "bank": hp["bank"] / 10,
                "chip": chips_by_gw.get(gw),
                "cap_id": cap_id,
                "cap_mult": cap_mult,
                "cap_pts": live_pts[gw].get(cap_id, 0),
                "starting_ids": [p["element"] for p in pk["picks"] if p["position"] <= 11],
                "bench_ids": bench_ids,
            }
            rows.append(row)
            per_entry[eid][gw] = row
    return d, bs, gws, el, teams, pname, live_pts, rows, per_entry


def pct(n, d):
    return f"{100*n/d:.0f}%" if d else "n/a"


def line(c="─", n=64):
    print(c * n)


def main():
    d, bs, gws, el, teams, pname, live_pts, rows, per_entry = build()
    N = len({r["eid"] for r in rows})
    out = []

    def emit(s=""):
        print(s)
        out.append(s)

    emit("=" * 64)
    emit(f" TOP-100 OVERALL — BEHAVIOURAL SCAN  (2026/27, GW1–{max(gws)})")
    emit(f" Sample: {N} managers · finished GWs analysed: {gws}")
    emit("=" * 64)

    # ---- 0. Survivorship / luck framing ----
    # Where were today's top 100 ranked after GW1?
    g1 = [per_entry[e].get(1) for e in per_entry if per_entry[e].get(1)]
    r1 = [r["overall_rank"] for r in g1]
    in_top100_gw1 = sum(1 for x in r1 if x <= 100)
    in_top10k_gw1 = sum(1 for x in r1 if x <= 10000)
    emit("\n■ SURVIVORSHIP / LUCK FRAMING")
    emit(f"  These are the top 100 *after 3 GWs* — a high-variance snapshot.")
    emit(f"  Of today's top 100, ranked in the top 100 after GW1: {in_top100_gw1}")
    emit(f"  ... ranked in the top 10k after GW1:                 {in_top10k_gw1}")
    emit(f"  ... median GW1 overall rank of today's leaders:      {int(st.median(r1)):,}")
    emit(f"  Takeaway: leadership this early is dominated by short-run variance;")
    emit(f"  most of today's top 100 were nowhere near the top after week 1.")

    # ---- 1. Points distribution per GW ----
    emit("\n■ POINTS DISTRIBUTION (within the top 100)")
    for gw in gws:
        pts = [r["points"] for r in rows if r["gw"] == gw]
        emit(f"  GW{gw}: mean {st.mean(pts):.1f} · median {int(st.median(pts))} · "
             f"range {min(pts)}–{max(pts)} · stdev {st.pstdev(pts):.1f}")
    tot = defaultdict(int)
    for r in rows:
        tot[r["eid"]] += r["points"]
    allt = sorted(tot.values(), reverse=True)
    emit(f"  Cumulative (3 GW): leader {allt[0]} · #100 {allt[-1]} · "
         f"spread just {allt[0]-allt[-1]} pts across the entire top 100")

    # ---- 2. Captaincy ----
    emit("\n■ CAPTAINCY — convergence & returns")
    for gw in gws:
        caps = [r for r in rows if r["gw"] == gw]
        c = Counter(pname(r["cap_id"]) for r in caps)
        top_cap, top_n = c.most_common(1)[0]
        # effective captain points delivered (raw pts of captained player)
        cap_returns = [r["cap_pts"] for r in caps]
        modal_pts = next(r["cap_pts"] for r in caps if pname(r["cap_id"]) == top_cap)
        emit(f"  GW{gw}: {pct(top_n, len(caps))} captained {top_cap} "
             f"(scored {modal_pts}) · {len(c)} distinct captains · "
             f"avg captain haul {st.mean(cap_returns):.1f} pts")
        # runner-up captain
        if len(c.most_common()) > 1:
            ru, run = c.most_common(2)[1]
            emit(f"        2nd choice: {ru} ({pct(run,len(caps))})")

    # ---- 3. Chips ----
    emit("\n■ CHIP USAGE in GW1–3 (aggressive early play)")
    chip_gw = Counter()
    chip_type = Counter()
    chippers = set()
    for r in rows:
        if r["chip"]:
            chip_gw[(CHIP_LABEL.get(r["chip"], r["chip"]), r["gw"])] += 1
            chip_type[CHIP_LABEL.get(r["chip"], r["chip"])] += 1
            chippers.add(r["eid"])
    if chip_type:
        for ch, n in chip_type.most_common():
            byg = ", ".join(f"GW{g}:{c}" for (cc, g), c in sorted(chip_gw.items()) if cc == ch)
            emit(f"  {ch}: {n} managers ({pct(n,N)}) — {byg}")
    emit(f"  Managers who have burned ≥1 chip already: {len(chippers)} ({pct(len(chippers),N)})")
    emit(f"  'Powder-dry' managers (no chip yet):        {N-len(chippers)} ({pct(N-len(chippers),N)})")

    # ---- 4. Transfers & hits ----
    emit("\n■ TRANSFER BEHAVIOUR & HITS")
    for gw in gws:
        g = [r for r in rows if r["gw"] == gw]
        tr = sum(r["transfers"] for r in g)
        hitters = [r for r in g if r["hit"] > 0]
        emit(f"  GW{gw}: {tr} transfers total ({tr/len(g):.1f}/mgr) · "
             f"{len(hitters)} took a hit ({pct(len(hitters),len(g))}) · "
             f"{sum(r['hit'] for r in g)} pts spent on hits")
    tot_hits = defaultdict(int)
    tot_tr = defaultdict(int)
    for r in rows:
        tot_hits[r["eid"]] += r["hit"]
        tot_tr[r["eid"]] += r["transfers"]
    no_hit = sum(1 for e in per_entry if tot_hits[e] == 0)
    set_forget = sum(1 for e in per_entry if tot_tr[e] == 0 and not any(per_entry[e][g].get("chip") for g in per_entry[e]))
    emit(f"  Took ZERO hits across 3 GW:  {no_hit} ({pct(no_hit,N)})")
    emit(f"  Pure set-and-forget (0 transfers, 0 chips): {set_forget}")
    emit(f"  Most hits by one manager: -{max(tot_hits.values())} pts")

    # ---- 5. Bench waste ----
    emit("\n■ BENCH MANAGEMENT (points left on bench)")
    for gw in gws:
        bp = [r["bench_pts"] for r in rows if r["gw"] == gw]
        emit(f"  GW{gw}: avg {st.mean(bp):.1f} · max {max(bp)} left on bench")
    tot_bench = defaultdict(int)
    for r in rows:
        if r["chip"] != "bboost":
            tot_bench[r["eid"]] += r["bench_pts"]
    emit(f"  Total bench pts forfeited (excl. BB weeks): avg {st.mean(tot_bench.values()):.1f}/mgr, "
         f"worst {max(tot_bench.values())}")

    # ---- 6. Team value ----
    emit("\n■ TEAM VALUE (price-rise capture)")
    v1 = {e: per_entry[e][min(gws)]["value"] for e in per_entry if min(gws) in per_entry[e]}
    v_last = {e: per_entry[e][max(gws)]["value"] for e in per_entry if max(gws) in per_entry[e]}
    deltas = [v_last[e] - v1[e] for e in v_last if e in v1]
    emit(f"  Avg squad value now: £{st.mean(v_last.values()):.1f}m · "
         f"avg value gained since GW1: £{st.mean(deltas):+.1f}m · best £{max(deltas):+.1f}m")

    # ---- 7. Template / effective ownership ----
    emit("\n■ TEMPLATE — most-owned by the top 100 (effective ownership)")
    own = Counter()
    eff = Counter()  # counts captain twice
    for gw in [max(gws)]:  # snapshot at latest GW squad
        for r in rows:
            if r["gw"] != gw:
                continue
            for pid in r["starting_ids"]:
                own[pid] += 1
                eff[pid] += 1
            for pid in r["bench_ids"]:
                own[pid] += 1
            eff[r["cap_id"]] += 1  # captain double
    emit(f"  (squads as fielded in GW{max(gws)})")
    for pid, n in own.most_common(12):
        e = el[pid]
        crowd = e.get("selected_by_percent", "0")
        emit(f"    {pct(n,N):>4} top-100  vs {float(crowd):>4.1f}% overall  "
             f"{pname(pid):<16} {teams.get(e['team'],''):<4} £{e['now_cost']/10:.1f}m")
    # biggest elite differentials vs the crowd
    emit("  Elite edge (owned far more by top-100 than by the crowd):")
    diffs = []
    for pid, n in own.items():
        crowd = float(el[pid].get("selected_by_percent", "0"))
        elite = 100 * n / N
        if elite >= 25:
            diffs.append((elite - crowd, pid, elite, crowd))
    for d_, pid, elite, crowd in sorted(diffs, reverse=True)[:6]:
        emit(f"    +{d_:4.0f} pts of ownership: {pname(pid):<16} "
             f"{elite:.0f}% top-100 vs {crowd:.1f}% crowd")

    # ---- 8. Luck proxies ----
    emit("\n■ LUCK vs SKILL PROXIES")
    # (a) how much of a good GW is just captain variance
    for gw in gws:
        g = [r for r in rows if r["gw"] == gw]
        cap_share = st.mean(r["cap_pts"] * (r["cap_mult"] - 1) / max(r["points"], 1) for r in g)
        emit(f"  GW{gw}: captain's *bonus* multiplier accounted for "
             f"{cap_share*100:.0f}% of the average score")
    # (b) activity vs rank movement
    climb = []
    for e in per_entry:
        if 1 in per_entry[e] and max(gws) in per_entry[e]:
            dr = per_entry[e][1]["overall_rank"] - per_entry[e][max(gws)]["overall_rank"]
            climb.append((tot_tr[e], dr))
    active = [c[1] for c in climb if c[0] >= 3]
    passive = [c[1] for c in climb if c[0] <= 1]
    if active and passive:
        emit(f"  Rank climb GW1→GW{max(gws)}: active movers (≥3 transfers) "
             f"gained {int(st.mean(active)):,} places on avg;")
        emit(f"                              quiet managers (≤1) gained {int(st.mean(passive)):,}.")
    # (c) bench luck
    hauls_benched = sum(1 for r in rows if r["bench_pts"] >= 9 and r["chip"] != "bboost")
    emit(f"  Instances of a manager benching a ≥9-pt hauler: {hauls_benched} "
         f"(the pure-luck tax of bench order)")

    # ---- 9. Outliers ----
    emit("\n■ OUTLIERS")
    # highest single GW
    hi = max(rows, key=lambda r: r["points"])
    lo = min(rows, key=lambda r: r["points"])
    emit(f"  Best single GW: {hi['points']} pts (GW{hi['gw']}) — {hi['name']}")
    emit(f"  Worst single GW in the top 100: {lo['points']} pts (GW{lo['gw']}) — {lo['name']}")
    # most differential squad (lowest avg ownership overlap with template)
    template = {pid for pid, _ in own.most_common(15)}
    maverick = []
    for r in rows:
        if r["gw"] == max(gws):
            overlap = len(set(r["starting_ids"] + r["bench_ids"]) & template)
            maverick.append((overlap, r["name"], r["eid"]))
    mav = min(maverick)
    emit(f"  Most differential squad: only {mav[0]}/15 template players — {mav[1]}")
    conf = max(maverick)
    emit(f"  Most template squad:     {conf[0]}/15 template players — {conf[1]}")
    # earliest chip
    early = [r for r in rows if r["chip"]]
    if early:
        e0 = min(early, key=lambda r: r["gw"])
        emit(f"  Earliest chip: {CHIP_LABEL.get(e0['chip'],e0['chip'])} in GW{e0['gw']} — {e0['name']}")

    line("=")
    with open(os.path.join(scan.CACHE_DIR, "report.txt"), "w") as f:
        f.write("\n".join(out))


if __name__ == "__main__":
    main()
