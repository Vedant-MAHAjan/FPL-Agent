"""This week's lineup for a fixed 15: starting XI, bench order, captain and vice-captain, picked on
the NEXT gameweek's projection only.

The squad itself is chosen on a multi-week horizon (a bought player stays for weeks), but the XI and
the armband are re-picked every week, so later fixtures shouldn't sway them. Backtest GW2-14: the
next-week captain scored 98 vs 88 for the 3-week captain (see backtest_captain.py).
"""

from itertools import product

UNAVAILABLE_STATUSES = ("i", "s", "u", "n")
GK = 1


def next_gw_points(player: dict) -> float:
    per_gw = player.get("per_gw") or []
    return per_gw[0]["points"] if per_gw else 0.0


def pick_lineup(squad: list, rules: dict) -> dict:
    """Best legal XI by next-gameweek points; bench outfielders in descending order, backup GK last;
    captain = top next-week projection, vice = second."""
    pos = rules["positions"]
    pts = {p["id"]: (next_gw_points(p) if p.get("status") not in UNAVAILABLE_STATUSES else -1.0)
           for p in squad}
    by_pos = {t: sorted((p for p in squad if p["element_type"] == t), key=lambda p: -pts[p["id"]])
              for t in pos}
    outfield = [t for t in pos if t != GK]
    best, best_xi = None, None
    ranges = [range(pos[t]["squad_min_play"], pos[t]["squad_max_play"] + 1) for t in outfield]
    for counts in product(*ranges):
        if sum(counts) + pos[GK]["squad_min_play"] != rules["starting_size"]:
            continue
        xi = by_pos[GK][:pos[GK]["squad_min_play"]]
        for t, n in zip(outfield, counts):
            xi += by_pos[t][:n]
        total = sum(pts[p["id"]] for p in xi)
        if best is None or total > best:
            best, best_xi = total, xi
    xi_ids = {p["id"] for p in best_xi}
    bench = [p for p in squad if p["id"] not in xi_ids]
    bench = (sorted((p for p in bench if p["element_type"] != GK), key=lambda p: -pts[p["id"]])
             + [p for p in bench if p["element_type"] == GK])
    ranked = sorted(best_xi, key=lambda p: -pts[p["id"]])
    return {
        "starting_xi": best_xi,
        "bench": bench,
        "captain": ranked[0],
        "vice_captain": ranked[1],
        "next_gw_points": round(best + pts[ranked[0]["id"]], 2),
    }


def with_next_gw_lineup(result: dict, rules: dict) -> dict:
    """An optimizer result with its XI, bench and armbands re-picked for the coming gameweek."""
    return {**result, **pick_lineup(result["squad"], rules)}
