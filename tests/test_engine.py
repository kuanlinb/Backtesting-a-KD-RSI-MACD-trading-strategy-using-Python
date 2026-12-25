import numpy as np
import pandas as pd
import pytest

from run import corrections_table, hold, strategy, total
from twbacktest.engine import FEE, TAX, buy_and_hold, combine, simulate
from twbacktest.metrics import daily_returns, exposure, summary
from twbacktest.strategy import next_open, signals
from verify import recompute


def days(n):
    return pd.bdate_range("2020-01-01", periods=n)


def flags(n, *on):
    return pd.Series([i in on for i in range(n)], days(n))


def random_prices(seed, n=1500):
    """Noise plus an 80-day wave, so that the rule trades several times."""
    rng = np.random.default_rng(seed)
    wave = 0.2 * np.sin(2 * np.pi * np.arange(n) / 80)
    close = 50 * np.exp(rng.normal(0, 0.006, n).cumsum() + wave)
    open_ = close * np.exp(rng.normal(0, 0.008, n))
    return pd.DataFrame(
        {
            "Open": open_,
            "High": np.maximum(open_, close) * 1.005,
            "Low": np.minimum(open_, close) * 0.995,
            "Close": close,
            "Factor": np.linspace(0.8, 1, n),
        },
        days(n),
    )


def test_two_trades_by_hand():
    open_ = pd.Series([50.0, 50, 55, 40, 44], days(5))
    close = pd.Series([50.0, 52, 54, 41, 44], days(5))
    result = simulate(open_, close, flags(5, 1, 3), flags(5, 2, 4))
    # Buy: 100000 / (50 * 1.001425) = 1997.154055 shares, worth 103852.01 at the close.
    assert result.equity.iloc[1] == pytest.approx(103852.01, abs=0.01)
    # Sell: 1997.154055 * 55 * 0.995575 = 109357.42.
    assert result.equity.iloc[2] == pytest.approx(109357.42, abs=0.01)
    # Second trade: 109357.42 / (40 * 1.001425) * 44 * 0.995575 = 119590.45.
    assert result.equity.iloc[4] == pytest.approx(119590.45, abs=0.01)
    # The total covers both trades. The 2023 table printed only the last one.
    first, second = result.trades["return"]
    assert result.equity.iloc[-1] / 100_000 == pytest.approx((1 + first) * (1 + second))
    assert not result.trades["forced"].any()


def test_open_position_is_sold_at_the_last_close():
    price = pd.Series([10.0, 10, 12], days(3))
    result = simulate(price, price, flags(3, 1), flags(3))
    assert result.trades["forced"].tolist() == [True]
    assert result.equity.iloc[-1] == pytest.approx(100_000 / 1.001425 * 1.2 * 0.995575)


def test_exposure_on_the_last_day_counts_the_final_costs():
    price = pd.Series([10.0, 10, 12], days(3))
    result = buy_and_hold(price, price)
    assert (result.held / result.equity).tolist() == pytest.approx([1, 1, 1])


def test_buy_and_hold_equals_the_formula():
    px = random_prices(1)
    result = buy_and_hold(px["Open"], px["Close"])
    expected = px["Close"].iloc[-1] * (1 - FEE - TAX) / (px["Open"].iloc[0] * (1 + FEE))
    assert result.equity.iloc[-1] / result.cash == pytest.approx(expected)


@pytest.mark.parametrize("kd_type", ["close", "highlow"])
def test_future_prices_do_not_change_the_past(kd_type):
    px = random_prices(1)
    changed = px.copy()
    changed.iloc[1000:, :4] *= np.linspace(3, 1, 500)[:, None]
    results = []
    for p in (px, changed):
        buy, sell = signals(p, kd_type)
        results.append(simulate(p["Open"], p["Close"], next_open(buy), next_open(sell)))
    assert (results[0].trades["exit"] < px.index[1000]).any()
    assert results[0].equity.iloc[-1] != results[1].equity.iloc[-1]
    pd.testing.assert_series_equal(results[0].equity[:1000], results[1].equity[:1000])


def test_signal_is_filled_at_the_next_open():
    buy = flags(4, 1)
    assert next_open(buy).tolist() == [False, False, True, False]


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("kd_type", ["close", "highlow"])
def test_engine_agrees_with_a_second_calculation(seed, kd_type):
    px = random_prices(seed)
    buy, sell = signals(px, kd_type)
    open_, close = px["Open"] * px["Factor"], px["Close"] * px["Factor"]
    result = simulate(open_, close, next_open(buy), next_open(sell))
    growth, trades = recompute(px, kd_type)
    assert trades == len(result.trades) > 0
    np.testing.assert_allclose(result.equity / result.cash, growth, rtol=1e-9)


@pytest.mark.parametrize("kd_type", ["close", "highlow"])
def test_run_strategy_agrees_with_a_second_calculation(kd_type):
    px = random_prices(1)
    result = strategy({"1": px}, ["1"], kd_type)[0]
    growth, trades = recompute(px, kd_type, "2013", "2022")
    assert trades == len(result.trades) > 0
    np.testing.assert_allclose(result.equity / result.cash, growth, rtol=1e-9)


def test_run_buy_and_hold_includes_dividends():
    px = random_prices(1)
    result = hold({"1": px}, ["1"])[0]
    start, end = px.iloc[0], px.loc["2022"].iloc[-1]
    expected = end["Close"] * end["Factor"] * (1 - FEE - TAX) / (start["Open"] * start["Factor"] * (1 + FEE))
    assert total(result) == pytest.approx(expected - 1)


def test_a_code_listed_twice_in_2023_counts_twice():
    universe = pd.DataFrame({"code": ["1", "2", "3"], "code_2023": ["1", "4", "4"]})
    frames = {str(i): random_prices(i) for i in range(1, 5)}
    row = corrections_table(frames, universe).set_index("case").loc["With the wrong 2023 codes"]
    assert row["stocks"] == 3
    one, four = (total(a) for a in strategy(frames, ["1", "4"], "close"))
    assert row["strategy"] == pytest.approx((one + 2 * four) / 3)
    one, four = (total(a) for a in hold(frames, ["1", "4"]))
    assert row["buy_and_hold"] == pytest.approx((one + 2 * four) / 3)


def test_halted_stock_keeps_its_value():
    a = pd.Series([10.0, 11, 12, 13, 14], days(5))
    b = a.drop(a.index[2:4])  # halted for two days after a gain
    both = combine([buy_and_hold(p, p, fee=0, tax=0) for p in (a, b)])
    assert both.equity.tolist() == pytest.approx([200_000, 220_000, 230_000, 240_000, 280_000])
    assert exposure(both) == pytest.approx(1)


def test_idle_cash_counts():
    price = pd.Series([10.0, 10, 20, 20], days(4))
    half = combine([
        simulate(price, price, flags(4, 1), flags(4, 3), fee=0, tax=0),
        simulate(price, price, flags(4), flags(4)),
    ])
    assert half.equity.tolist() == pytest.approx([200_000, 200_000, 300_000, 300_000])
    assert exposure(half) == pytest.approx((0 + 1 / 2 + 2 / 3 + 0) / 4)
    result = summary(daily_returns(half))
    assert result["total_return"] == pytest.approx(0.5)


def test_daily_returns_include_the_cost_of_the_first_day():
    price = pd.Series([10.0, 10, 12], days(3))
    returns = daily_returns(buy_and_hold(price, price))
    assert returns.iloc[0] == pytest.approx(1 / (1 + FEE) - 1)


def test_drawdown_includes_a_loss_on_the_first_day():
    result = summary(pd.Series([-0.2, 0.1, 0.0], days(3)))
    assert result["max_drawdown"] == pytest.approx(-0.2)
