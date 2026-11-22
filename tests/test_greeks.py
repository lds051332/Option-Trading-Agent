from math import exp

from option_desk.chain.greeks import (
    abs_put_delta,
    call_delta,
    call_price,
    implied_vol,
    option_greeks,
    put_delta,
    put_price,
)


def test_atm_put_delta_near_half():
    delta = put_delta(100.0, 100.0, 30 / 365.0, 0.20, r=0.0, q=0.0)
    assert delta is not None
    assert abs(delta - (-0.5)) < 0.03


def test_otm_put_abs_delta_less_than_atm():
    atm = abs_put_delta(100.0, 100.0, 7 / 365.0, 0.40, r=0.05)
    otm = abs_put_delta(100.0, 90.0, 7 / 365.0, 0.40, r=0.05)
    assert atm is not None and otm is not None
    assert otm < atm


def test_invalid_inputs_return_none():
    assert put_delta(0, 100, 0.02, 0.2) is None
    assert put_delta(100, 100, 0, 0.2) is None
    assert put_delta(100, 100, 0.02, 0) is None


def test_atm_call_delta_near_half():
    delta = call_delta(100.0, 100.0, 30 / 365.0, 0.20, r=0.0, q=0.0)
    assert delta is not None
    assert abs(delta - 0.5) < 0.03


def test_otm_call_delta_less_than_atm():
    atm = call_delta(100.0, 100.0, 7 / 365.0, 0.40, r=0.05)
    otm = call_delta(100.0, 110.0, 7 / 365.0, 0.40, r=0.05)
    assert atm is not None and otm is not None
    assert otm < atm


def test_implied_vol_roundtrip_call():
    t = 7 / 365.0
    price = call_price(100.0, 103.0, t, 0.40, r=0.04)
    assert price is not None
    recovered = implied_vol("C", 100.0, 103.0, t, price, r=0.04)
    assert recovered is not None
    assert abs(recovered - 0.40) < 0.01


def test_implied_vol_rejects_below_intrinsic():
    t = 7 / 365.0
    assert implied_vol("C", 100.0, 90.0, t, 0.10, r=0.04) is None


def test_greeks_match_price_functions_and_parity():
    t = 30 / 365.0
    call = option_greeks("C", 100.0, 105.0, t, 0.35, r=0.04, q=0.01)
    put = option_greeks("P", 100.0, 105.0, t, 0.35, r=0.04, q=0.01)
    assert call is not None and put is not None
    assert abs(call.price - call_price(100.0, 105.0, t, 0.35, 0.04, 0.01)) < 1e-12
    assert abs(put.price - put_price(100.0, 105.0, t, 0.35, 0.04, 0.01)) < 1e-12
    assert abs((call.delta - put.delta) - exp(-0.01 * t)) < 1e-12
    assert abs(call.gamma - put.gamma) < 1e-12
    assert abs(call.vega - put.vega) < 1e-12
    assert call.theta < 0


def test_greeks_agree_with_finite_differences():
    t, iv, h = 20 / 365.0, 0.40, 0.01
    g = option_greeks("P", 100.0, 95.0, t, iv, r=0.04)
    assert g is not None
    up = put_price(100.0 + h, 95.0, t, iv, 0.04)
    down = put_price(100.0 - h, 95.0, t, iv, 0.04)
    assert abs(g.delta - (up - down) / (2 * h)) < 1e-5
    assert abs(g.gamma - (up - 2 * g.price + down) / (h * h)) < 1e-3
    vol_up = put_price(100.0, 95.0, t, iv + 0.01, 0.04)
    assert abs(g.vega - (vol_up - g.price)) < 1e-3
    tomorrow = put_price(100.0, 95.0, t - 1 / 365.0, iv, 0.04)
    assert abs(g.theta - (tomorrow - g.price)) < 2e-3


def test_greeks_undefined_inputs():
    assert option_greeks("C", 100.0, 100.0, 0.0, 0.3) is None
    assert option_greeks("P", 100.0, 100.0, 0.1, 0.0) is None
