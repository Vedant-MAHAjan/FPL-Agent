"""Captain choice with an ownership tie-break.

Relative to the field, your gain from a player is (your multiplier - field effective ownership) x
his points, so swapping captain from A to B changes your expected gain by exactly B's points minus
A's: ownership cancels out of the expected comparison. What ownership changes is variance - a
low-owned captain moves your rank further either way. So expected points decide; within noise the
HIGHER-owned option wins, which keeps rank risk low while the season plan is template-first.
Backtest GW2-16: higher-owned within 1.0 scored 113 captain points, lower-owned within 0.5 scored 93.
"""

# Next-gameweek projected points treated as a tie (captaincy is picked on next week only, see lineup.py).
# Picked from the backtest above, so partly fitted to it - re-check as weeks accumulate.
CAPTAIN_TIE = 1.0


def choose_captain(candidates: list, tie: float = CAPTAIN_TIE) -> dict:
    """candidates: [{'id', 'web_name', 'projected_points', 'ownership'}] for the starting XI.
    Returns the highest-owned candidate within `tie` of the top projection."""
    best = max(c["projected_points"] for c in candidates)
    close = [c for c in candidates if best - c["projected_points"] <= tie]
    return max(close, key=lambda c: (c["ownership"], c["projected_points"]))


def captain_table(starting_xi: list, ownership_by_id: dict, n: int = 3, points=None) -> list:
    """Top n captain options from the XI with projection and ownership, best projection first.
    points(player) picks the projection to rank on (default: the horizon total)."""
    points = points or (lambda p: p["projected_points"])
    rows = [{"id": p["id"], "web_name": p["web_name"], "projected_points": points(p),
             "ownership": ownership_by_id.get(p["id"], 0.0)} for p in starting_xi]
    return sorted(rows, key=lambda r: -r["projected_points"])[:n]
