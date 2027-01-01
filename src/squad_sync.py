"""Sync data/memory/squad_state.json from the live FPL API for one entry.

The weekly pipeline reasons about the *real* current squad, so this pulls the latest set team,
bank, chip usage, and a best-effort free-transfer count straight from the public API - the state
file is never hand-maintained (and never silently stale). purchase_price comes from the transfers
endpoint (element_in_cost of the player's latest transfer in), or his GW1 price for a player kept
from the initial squad - not from now_cost at sync time, which drifts whenever prices move between
the transfer and the sync (that put a wildcard £0.1m over budget).
"""
import argparse

import requests

import memory
from fpl_api import get_bootstrap_static, get_element_summary, get_entry_history, get_entry_picks, get_entry_transfers


def _latest_picks(entry_id: int, bootstrap: dict):
    """(latest gw with a team set, gw the real squad comes from, that gw's picks). The two differ
    after a free hit: its squad lasts one week, so the real one is the team from the week before."""
    events = bootstrap["events"]
    cur = next((e["id"] for e in events if e.get("is_current")), None)
    nxt = next((e["id"] for e in events if e.get("is_next")), None)
    start = max([g for g in (cur, nxt) if g] or [1])
    latest = None
    for gw in range(start, 0, -1):
        try:
            picks = get_entry_picks(entry_id, gw)
        except requests.HTTPError as e:
            # Only "no team yet" may walk back; any other failure would silently return an old squad.
            if e.response is not None and e.response.status_code == 404:
                continue
            raise
        if not picks.get("picks"):
            continue
        latest = latest or gw
        if picks.get("active_chip") != "freehit":
            return latest, gw, picks
    raise RuntimeError(f"no set picks found for entry {entry_id}")


def free_transfer_trail(history: dict, bootstrap: dict) -> list:
    """Free transfers gameweek by gameweek, derived from transfer history (the public API doesn't
    expose FT directly). One row per played GW: FT available going in, transfers made, chip.

    FPL rule: a wildcard or free hit keeps the saved free transfers but earns no +1 that week,
    so the bank is frozen. (Adding +1 on chip weeks overstated FT by one after GW11's wildcard.)
    """
    cap = bootstrap["game_settings"]["max_extra_free_transfers"] + 1
    chip_by_gw = {c["event"]: c.get("name") for c in history.get("chips", [])}
    ft = 1  # available for the first transfer-eligible gw
    trail = []
    for row in sorted(history.get("current", []), key=lambda r: r["event"]):
        gw, made = row["event"], row["event_transfers"]
        chip = chip_by_gw.get(gw)
        if gw == 1:
            continue  # GW1 is the free, unlimited initial build
        trail.append({"gw": gw, "ft_available": ft, "transfers": made, "chip": chip})
        if chip in ("wildcard", "freehit"):
            continue  # bank frozen: nothing spent, nothing earned
        ft = min(cap, max(0, ft - made) + 1)
    trail.append({"gw": None, "ft_available": ft, "transfers": None, "chip": None})
    return trail


def _free_transfers(history: dict, bootstrap: dict) -> int:
    return free_transfer_trail(history, bootstrap)[-1]["ft_available"]


def format_trail(trail: list) -> str:
    def cell(r):
        chip = f" {r['chip']}" if r["chip"] else ""
        return f"GW{r['gw']}:{r['ft_available']}ft/{r['transfers']}tx{chip}"
    return " -> ".join(cell(r) for r in trail[:-1]) + f" => next GW: {trail[-1]['ft_available']} FT"


def _chip_inventory(bootstrap: dict, history: dict) -> dict:
    windows = memory.chip_windows_from_bootstrap(bootstrap)
    chips = {k: {**w, "available": True, "used_gw": None} for k, w in windows.items()}
    for used in history.get("chips", []):
        for k, c in chips.items():
            if c["name"] == used["name"] and c["available"] and c["start_event"] <= used["event"] <= c["stop_event"]:
                c["available"] = False
                c["used_gw"] = used["event"]
                break
    return chips


def purchase_prices(squad_ids, transfers: list, freehit_gws: set, initial_price) -> dict:
    """id -> price actually paid. Latest transfer in wins; free-hit weeks are ignored because that
    squad reverts. Players never transferred in were in the initial squad: initial_price(id)."""
    paid = {}
    for t in sorted(transfers, key=lambda t: (t["event"], t["time"])):
        if t["event"] not in freehit_gws:
            paid[t["element_in"]] = t["element_in_cost"]
    return {pid: paid[pid] if pid in paid else initial_price(pid) for pid in squad_ids}


def _gw1_price(pid: int) -> int:
    hist = get_element_summary(pid)["history"]
    return hist[0]["value"] if hist else None


def sync_squad_state(entry_id: int) -> dict:
    bootstrap = get_bootstrap_static()
    el = {e["id"]: e for e in bootstrap["elements"]}
    history = get_entry_history(entry_id)
    gw, squad_gw, picks = _latest_picks(entry_id, bootstrap)
    eh = picks["entry_history"]

    freehit_gws = {c["event"] for c in history.get("chips", []) if c["name"] == "freehit"}
    paid = purchase_prices([p["element"] for p in picks["picks"]], get_entry_transfers(entry_id),
                           freehit_gws, _gw1_price)

    squad = []
    for p in picks["picks"]:
        e = el[p["element"]]
        squad.append({
            "id": e["id"], "web_name": e["web_name"], "team": e["team"],
            "element_type": e["element_type"],
            "purchase_price": paid[e["id"]] if paid[e["id"]] is not None else e["now_cost"],
        })

    cap = next((p["element"] for p in picks["picks"] if p["is_captain"]), None)
    vice = next((p["element"] for p in picks["picks"] if p["is_vice_captain"]), None)
    trail = free_transfer_trail(history, bootstrap)
    ft = trail[-1]["ft_available"]

    state = {
        "as_of_gw": gw,
        "entry_id": entry_id,
        "squad": squad,
        "bank": eh["bank"],
        "team_value": eh["value"],
        "free_transfers": ft,
        "free_transfer_trail": format_trail(trail),
        "max_banked_free_transfers": bootstrap["game_settings"]["max_extra_free_transfers"],
        "captain_id": cap,
        "vice_captain_id": vice,
        "chips": _chip_inventory(bootstrap, history),
        "synced_from": f"entry/{entry_id}/event/{squad_gw}/picks",
    }
    memory._save_squad_state(state)
    return state


def main():
    ap = argparse.ArgumentParser(description="Sync squad_state.json from the live FPL API.")
    ap.add_argument("entry_id", type=int)
    args = ap.parse_args()
    s = sync_squad_state(args.entry_id)
    el = {e["id"]: e for e in get_bootstrap_static()["elements"]}
    print(f"Synced entry {s['entry_id']} as of GW{s['as_of_gw']} ({s['synced_from']})")
    print(f"  bank £{s['bank']/10:.1f}m · value £{s['team_value']/10:.1f}m · "
          f"free transfers {s['free_transfers']} (best-effort - verify)")
    print(f"  squad: {', '.join(el[p['id']]['web_name'] for p in s['squad'])}")
    used = [(k, c['used_gw']) for k, c in s['chips'].items() if not c['available']]
    print(f"  chips used: {used or 'none'}")


if __name__ == "__main__":
    main()
