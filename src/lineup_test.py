"""Unit tests for the next-gameweek lineup picker - no API. Run: python src/lineup_test.py
"""

from lineup import pick_lineup

RULES = {"starting_size": 11, "positions": {
    1: {"squad_min_play": 1, "squad_max_play": 1}, 2: {"squad_min_play": 3, "squad_max_play": 5},
    3: {"squad_min_play": 2, "squad_max_play": 5}, 4: {"squad_min_play": 1, "squad_max_play": 3}}}


def _p(pid, pos, next_gw, later=0.0, status="a"):
    return {"id": pid, "web_name": pid, "element_type": pos, "status": status,
            "projected_points": next_gw + later,
            "per_gw": [{"gw": 15, "points": next_gw}, {"gw": 16, "points": later}]}


def _squad(**overrides):
    players = [_p("gk1", 1, 4.0), _p("gk2", 1, 3.0),
               _p("d1", 2, 6.0), _p("d2", 2, 5.5), _p("d3", 2, 5.0), _p("d4", 2, 4.5), _p("d5", 2, 1.0),
               _p("m1", 3, 7.0), _p("m2", 3, 6.5), _p("m3", 3, 6.0), _p("m4", 3, 5.8), _p("m5", 3, 2.0),
               _p("f1", 4, 7.5), _p("f2", 4, 5.6), _p("f3", 4, 3.0)]
    return [overrides.get(p["id"], p) for p in players]


def test_captain_is_best_next_week_not_best_horizon():
    # f1 has the bigger 3-week total, but m1 is better THIS week.
    squad = _squad(f1=_p("f1", 4, 6.0, later=20.0), m1=_p("m1", 3, 7.8))
    lineup = pick_lineup(squad, RULES)
    assert lineup["captain"]["id"] == "m1", lineup["captain"]["id"]
    assert lineup["vice_captain"]["id"] in ("m2", "f1", "d1"), lineup["vice_captain"]["id"]


def test_xi_is_legal_and_best_by_next_week():
    lineup = pick_lineup(_squad(), RULES)
    ids = {p["id"] for p in lineup["starting_xi"]}
    assert len(ids) == 11 and "gk1" in ids and "gk2" not in ids
    assert {"d5", "m5", "f3"}.isdisjoint(ids), ids


def test_bench_outfield_by_next_week_then_backup_gk():
    lineup = pick_lineup(_squad(), RULES)
    assert [p["id"] for p in lineup["bench"]][-1] == "gk2"
    pts = [p["per_gw"][0]["points"] for p in lineup["bench"][:-1]]
    assert pts == sorted(pts, reverse=True), pts


def test_injured_player_never_starts():
    lineup = pick_lineup(_squad(m1=_p("m1", 3, 9.0, status="i")), RULES)
    assert "m1" not in {p["id"] for p in lineup["starting_xi"]}


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  PASS {t.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    main()
