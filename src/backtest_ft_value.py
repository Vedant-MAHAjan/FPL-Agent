"""Backtest for what each extra free transfer is worth: on our real squad going into each past
gameweek, the best plan with k free transfers minus the best plan with k-1, over the same 3-GW
horizon the transfer chooser uses. The k-th marginal gain is what banking up to k transfers buys.

Rebuilds projections from the bootstrap snapshot saved before each deadline (as backtest_captain
does), the squad as it stood after the previous gameweek, and the bank and purchase prices at the
time. Chip weeks are skipped (a wildcard or free hit squad isn't a normal transfer decision).

Run: python src/backtest_ft_value.py [entry_id]
"""

import json
import statistics
import sys

import backtest_captain as bt
import opponent_strength
import projections as proj
import recent_form
from fpl_api import get_bootstrap_static, get_entry_history, get_entry_picks, get_entry_transfers, get_fixtures
from optimizer import optimize_squad, squad_rules_from_bootstrap
from squad_sync import purchase_prices
from transfer import _owned_context

MAX_K = 4


def main():
    entry = int(sys.argv[1]) if len(sys.argv) > 1 else bt.DEFAULT_ENTRY
    fixtures = get_fixtures()
    events = {e["id"]: e for e in get_bootstrap_static()["events"]}
    history = {r["event"]: r for r in get_entry_history(entry)["current"]}
    chips = get_entry_history(entry)["chips"]
    chip_gws = {c["event"] for c in chips}
    freehit_gws = {c["event"] for c in chips if c["name"] == "freehit"}
    transfers = get_entry_transfers(entry)
    # Players kept from the GW1 squad: use the earliest saved price (close enough for sell prices).
    first_snap = json.load(open(bt._snapshot_before(events[2]["deadline_time"])))
    first_price = {e["id"]: e["now_cost"] for e in first_snap["elements"]}
    gains = {k: [] for k in range(1, MAX_K + 1)}
    for gw in sorted(g for g, e in events.items() if g >= 4 and e.get("finished")):
        if gw in chip_gws:
            continue
        snap = bt._snapshot_before(events[gw]["deadline_time"])
        if snap is None:
            continue
        boot = json.load(open(snap))
        blended = recent_form.build_blended_baseline(boot, proj.load_preseason_rate_baseline(bt.RAW_DIR, snap))
        known = [f for f in fixtures if f.get("event") and f["event"] < gw]
        diff = opponent_strength.make_difficulty_fn(opponent_strength.build_team_ratings(known, boot), gw - 1)
        projs = proj.build_multi_gw_projections(boot, fixtures, start_gw=gw, num_gws=3,
                                                rate_baseline=blended, difficulty_fn=diff)
        by_id = {p["id"]: p for p in projs}
        prev = get_entry_picks(entry, gw - 1)
        if (prev.get("active_chip") or "") == "freehit":
            continue  # the squad reverted; skip rather than reconstruct
        squad_ids = [p["element"] for p in prev["picks"]]
        before = [t for t in transfers if t["event"] < gw]
        paid = purchase_prices(squad_ids, before, freehit_gws, lambda pid: first_price.get(pid, 0))
        boot_el = {e["id"]: e for e in boot["elements"]}
        state = {"squad": [{"id": i, "purchase_price": paid[i], "team": boot_el[i]["team"],
                            "element_type": boot_el[i]["element_type"], "web_name": boot_el[i]["web_name"]}
                           for i in squad_ids],
                 "bank": history[gw - 1]["bank"]}
        projs2, owned, sellp = _owned_context(projs, state)
        rules = squad_rules_from_bootstrap(boot)
        best = []
        for k in range(0, MAX_K + 1):
            r = optimize_squad(projs2, rules, owned_ids=owned, sell_price_by_id=sellp, bank=state["bank"],
                               max_transfers=k)
            best.append(r["starting_xi_points"])
        row = [round(best[k] - best[k - 1], 2) for k in range(1, MAX_K + 1)]
        for k, g in enumerate(row, 1):
            gains[k].append(g)
        print(f"GW{gw}: marginal gain of transfer 1..{MAX_K}: {row}")
    print()
    for k, v in gains.items():
        if v:
            print(f"transfer #{k}: mean {statistics.mean(v):.2f}, median {statistics.median(v):.2f} (n={len(v)})")


if __name__ == "__main__":
    main()
