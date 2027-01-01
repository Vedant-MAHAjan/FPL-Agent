"""Unit tests for the chip-aware free-transfer derivation. Pure logic on synthetic history - no
API. Run: python src/squad_sync_test.py
"""

import requests

import squad_sync
from squad_sync import _free_transfers, purchase_prices

BOOT = {"game_settings": {"max_extra_free_transfers": 4}}  # cap = 5


def _hist(transfers_by_gw, chips=None):
    return {
        "current": [{"event": gw, "event_transfers": n} for gw, n in transfers_by_gw.items()],
        "chips": chips or [],
    }


def test_accrues_when_idle():
    # No transfers GW2..GW4 -> FT for GW5 should be 1 (GW2) +1 +1 +1 capped... trace: after GW2=2,
    # GW3=3, GW4=4. (GW1 is the free build, skipped.)
    ft = _free_transfers(_hist({1: 0, 2: 0, 3: 0, 4: 0}), BOOT)
    assert ft == 4, ft


def test_spending_one_each_week_stays_at_one():
    ft = _free_transfers(_hist({1: 0, 2: 1, 3: 1, 4: 1}), BOOT)
    assert ft == 1, ft


def test_wildcard_week_freezes_ft():
    # Idle GW2 -> 2 for GW3; WC GW3 with 10 transfers keeps 2 but earns no +1; idle GW4 -> 3.
    hist = _hist({1: 0, 2: 0, 3: 10, 4: 0}, chips=[{"name": "wildcard", "event": 3}])
    assert _free_transfers(hist, BOOT) == 3, _free_transfers(hist, BOOT)


def test_freehit_week_freezes_ft():
    hist = _hist({1: 0, 2: 1, 3: 11, 4: 0}, chips=[{"name": "freehit", "event": 3}])
    # GW2 spend1 -> 1 for GW3; FH GW3 frozen at 1; idle GW4 -> 2
    assert _free_transfers(hist, BOOT) == 2, _free_transfers(hist, BOOT)


def test_bench_boost_and_triple_captain_still_earn_ft():
    hist = _hist({1: 0, 2: 1, 3: 0, 4: 0}, chips=[{"name": "bboost", "event": 3}, {"name": "3xc", "event": 4}])
    assert _free_transfers(hist, BOOT) == 3, _free_transfers(hist, BOOT)


def test_real_2026_season_gw14_has_three():
    # Our actual GW2-13 transfer counts: WC GW11, BB GW12, idle GW13. Confirmed 3 FT in the app
    # for GW14 (2026-12-04); the old accrue-on-chip rule said 4.
    tx = {1: 0, 2: 1, 3: 1, 4: 0, 5: 2, 6: 1, 7: 0, 8: 2, 9: 1, 10: 1, 11: 0, 12: 0, 13: 0}
    hist = _hist(tx, chips=[{"name": "wildcard", "event": 11}, {"name": "bboost", "event": 12}])
    assert _free_transfers(hist, BOOT) == 3, _free_transfers(hist, BOOT)


def test_caps_at_five():
    ft = _free_transfers(_hist({g: 0 for g in range(1, 12)}), BOOT)
    assert ft == 5, ft  # cap = max_extra(4) + 1


def test_purchase_price_is_what_was_paid_not_todays_price():
    transfers = [{"event": 3, "time": "a", "element_in": 7, "element_in_cost": 55},
                 {"event": 6, "time": "b", "element_in": 7, "element_in_cost": 58}]  # sold and rebought
    paid = purchase_prices([7, 9], transfers, set(), lambda pid: 45)
    assert paid == {7: 58, 9: 45}, paid  # 9 never transferred in -> initial-squad price


def test_free_hit_transfers_are_ignored():
    transfers = [{"event": 4, "time": "a", "element_in": 7, "element_in_cost": 60},
                 {"event": 8, "time": "b", "element_in": 7, "element_in_cost": 64}]  # free-hit week
    assert purchase_prices([7], transfers, {8}, lambda pid: 0) == {7: 60}


def _latest(by_gw, current):
    """Run _latest_picks on fake picks. by_gw values: a chip name, None, or an HTTP error code."""
    def fake(entry_id, gw):
        v = by_gw[gw]
        if isinstance(v, int):
            resp = requests.Response()
            resp.status_code = v
            raise requests.HTTPError(response=resp)
        return {"active_chip": v, "picks": [{"element": gw}]}
    boot = {"events": [{"id": current, "is_current": True}, {"id": current + 1, "is_next": True}]}
    old, squad_sync.get_entry_picks = squad_sync.get_entry_picks, fake
    try:
        latest, squad_gw, picks = squad_sync._latest_picks(1, boot)
        assert picks["picks"][0]["element"] == squad_gw
        return latest, squad_gw
    finally:
        squad_sync.get_entry_picks = old


def test_free_hit_squad_is_not_the_real_squad():
    # Latest week stays 19 (news_digest plans for latest + 1); the squad comes from 18.
    assert _latest({20: 404, 19: "freehit", 18: None}, 19) == (19, 18)


def test_other_chips_keep_their_squad():
    for chip in (None, "wildcard", "bboost", "3xc"):
        assert _latest({20: 404, 19: chip, 18: None}, 19) == (19, 19), chip


def test_api_failure_raises_instead_of_using_an_old_squad():
    try:
        _latest({20: 404, 19: "freehit", 18: 503, 17: None}, 19)
    except requests.HTTPError:
        return
    raise AssertionError("a 503 should not fall back to GW17's squad")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  PASS {t.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    main()
