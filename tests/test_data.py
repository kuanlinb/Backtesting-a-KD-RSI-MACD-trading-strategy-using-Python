import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from twbacktest import data
from twbacktest.data import load_actions, load_universe

HERE = Path(__file__).parent


def yahoo(index, close, volume=None):
    df = pd.DataFrame({c: close for c in ("Open", "High", "Low", "Close")}, index=pd.DatetimeIndex(index))
    df["Volume"] = volume or [1000] * len(df)
    return df.astype(float)


def actions(*rows, scale=1.0):
    df = pd.DataFrame(rows, columns=["code", "day", "kind", "close_before", "reference"])
    return df.assign(day=pd.to_datetime(df["day"]), scale=scale)


def clean(raw, code, table):
    """data.clean for prices without missing days."""
    return data.clean(raw, code, table, raw.iloc[:0])


def total_return(px):
    value = px["Close"] * px["Factor"]
    return value.iloc[-1] / value.iloc[0]


def test_universe_has_no_duplicates_and_the_right_names():
    universe = load_universe()
    listed = pd.read_csv(HERE / "twse_names.csv", dtype=str).set_index("code")["name_zh"]
    assert universe["code"].is_unique and len(universe) == 15
    assert universe["name_zh"].tolist() == listed[universe["code"]].tolist()


def test_cash_dividend_is_part_of_the_return():
    raw = yahoo(["2020-01-02", "2020-01-03"], [100.0, 95.0])
    table = actions(("1", "2020-01-03", "ex", 100, 95), ("1", "2020-02-01", "end", 95, 95))
    assert total_return(clean(raw, "1", table)) == pytest.approx(1)


def test_capital_reduction_with_refund():
    # AUO in 2022: closed at 14.70, paid 2.00 back, cut 20% of the shares, reference 15.87.
    # Yahoo shows 14.70 / 0.8 = 18.375 on the halted days, with zero volume.
    raw = yahoo(["2022-09-28", "2022-09-29", "2022-10-11"], [18.375, 18.375, 15.87], [5, 0, 5])
    table = actions(("2409", "2022-10-11", "cut", 14.70, 15.87), ("2409", "2022-12-31", "end", 15.87, 15.87),
                    scale=[0.8, 1.0])
    px = clean(raw, "2409", table)
    assert px.index.strftime("%m-%d").tolist() == ["09-28", "10-11"]
    assert total_return(px) == pytest.approx(1)


def test_0050_before_2014_is_rescaled():
    raw = yahoo(["2013-12-31", "2014-01-02"], [58.70, 14.6375])
    end = actions(("0050", "2014-02-01", "end", 58.55, 58.55), scale=4.0)
    px = clean(raw, "0050", end)
    assert total_return(px) == pytest.approx(58.55 / 58.70)
    # Yahoo may lack the first day of 2014, which then comes from the exchange.
    added = yahoo(["2014-01-02"], [58.55])
    later = yahoo(["2013-12-31", "2014-01-03"], [58.70, 14.6375])
    assert data.clean(later, "0050", end, added)["Close"].tolist() == pytest.approx([14.675, 14.6375, 14.6375])
    # Nothing happens if Yahoo repairs the series.
    raw.iloc[0, :4] /= 4
    assert total_return(clean(raw, "0050", end)) == pytest.approx(58.55 / 58.70)


def test_ex_day_on_a_holiday_counts_on_the_next_traded_day():
    raw = yahoo(["2019-08-08", "2019-08-09", "2019-08-12"], [100.0, 100.0, 95.0], [5, 0, 5])
    table = actions(("1", "2019-08-09", "ex", 100, 95), ("1", "2019-09-01", "end", 95, 95))
    assert total_return(clean(raw, "1", table)) == pytest.approx(1)


def test_unexplained_jump_is_rejected():
    raw = yahoo(["2020-01-02", "2020-01-03"], [100.0, 75.0])
    with pytest.raises(ValueError, match="2020-01-03 -25.0%"):
        clean(raw, "1", actions(("1", "2020-02-01", "end", 75, 75)))


def test_missing_last_close_is_rejected():
    with pytest.raises(ValueError, match="no last close"):
        clean(yahoo(["2020-01-02"], [100.0]), "1", actions())


def test_future_prices_do_not_change_the_past():
    index = pd.bdate_range("2020-01-01", periods=30)
    raw = yahoo(index, np.linspace(100, 110, 30).round(2))
    # A 10% stock dividend on day 20, so 1.1 real dollars are 1 Yahoo dollar before it.
    before, last = raw["Close"].iloc[[19, -1]]
    # Three ex-days without a dividend keep the median of the scale check on unchanged days.
    early = [("1", index[i], "ex", c * 1.1, c * 1.1) for i, c in ((2, raw["Close"].iloc[1]), (4, raw["Close"].iloc[3]),
                                                                  (6, raw["Close"].iloc[5]))]
    table = actions(*early, ("1", index[20], "ex", before * 1.1, before), ("1", "2020-12-31", "end", last, last),
                    scale=[1.1] * 4 + [1.0])
    expected = clean(raw, "1", table)
    assert expected["Scale"].tolist() == pytest.approx([1.1] * 20 + [1] * 10)
    # The last close before the stock dividend is the one that Yahoo has wrong for Hon Hai in 2016.
    for day in (10, 19, 20, 29):
        changed = raw.copy()
        changed.iloc[day:, :4] *= 1.0011
        pd.testing.assert_frame_equal(clean(changed, "1", table)[:day], expected[:day])


@pytest.mark.parametrize("scale", [1.1, float("nan")], ids=["other scale", "no scale"])
def test_scale_that_does_not_fit_the_exchange_is_rejected(scale):
    table = actions(("1", "2020-02-01", "end", 100, 100), scale=scale)
    with pytest.raises(ValueError, match="1: Yahoo's closes times the scale are"):
        clean(yahoo(["2020-01-02"], [100.0]), "1", table)


def three_ex_days():
    """Ten days at 100, and an exchange table with a reference close before days 3, 6 and the end."""
    index = pd.bdate_range("2020-01-01", periods=10)
    table = actions(("1", index[3], "ex", 100, 100), ("1", index[6], "ex", 100, 100),
                    ("1", "2020-02-01", "end", 100, 100))
    return yahoo(index, [100.0] * 10), table


@pytest.mark.parametrize("number", [1.00298, 1.02])
def test_rescaling_of_a_whole_series_is_undone(number):
    raw, table = three_ex_days()
    day = raw.index[[5]]  # as if Yahoo lacked it: the exchange's own price is not rescaled
    rescaled = raw.drop(day)
    rescaled[data.OHLC] /= number
    pd.testing.assert_frame_equal(data.clean(rescaled, "1", table, raw), clean(raw, "1", table), check_freq=False)


@pytest.mark.parametrize("first", [2, 3])
def test_rescaling_of_a_part_of_a_series_is_rejected(first):
    # Two or all three of the closes agree on 0.996. Undoing that would change the days before them.
    raw, table = three_ex_days()
    exchange = raw.iloc[:2].copy()
    raw.iloc[first:, :4] *= 0.996
    with pytest.raises(ValueError, match="1: .* 0.996000 times the exchange's"):
        data.clean(raw, "1", table, exchange)


def test_one_slightly_wrong_close_is_accepted():
    raw, table = three_ex_days()
    raw.iloc[2, :4] *= 1.002  # Yahoo's largest error in a reference close is 0.23%
    assert len(clean(raw, "1", table)) == 10
    raw.iloc[2, :4] *= 1.004
    with pytest.raises(ValueError, match="1: .* 1.0060 times .* before 2020-01-06"):
        clean(raw, "1", table)


def test_wrong_close_on_a_day_from_the_exchange_is_rejected():
    raw, table = three_ex_days()
    day = raw.index[[2]]
    with pytest.raises(ValueError, match="1: .* 0.9800 times .* before 2020-01-06"):
        data.clean(raw.drop(day), "1", table, raw.loc[day] * 0.98)


def test_prices_that_all_come_from_the_exchange_need_no_scale_check():
    raw, table = three_ex_days()
    halted = raw.assign(Volume=0.0)
    pd.testing.assert_frame_equal(data.clean(halted, "1", table, raw), clean(raw, "1", table), check_freq=False)
    # With some of Yahoo's prices left, but none of the reference closes, the scale cannot be checked.
    days = raw.index[[2, 5, 9]]
    with pytest.raises(ValueError, match="1: Yahoo has none of the closes"):
        data.clean(raw.drop(days), "1", table, raw.loc[days])


def test_scale_follows_the_stock_dividends_of_hon_hai():
    # 10%, 12%, 5% and 10% in stock, then one share in five cancelled in October 2018.
    table = load_actions().query("code == '2317' and day >= '2013' and day < '2019'")
    change = (table["scale"] / table["scale"].shift(-1)).iloc[:-1]
    expected = [1.1, 1.12, 1.05, 1.1, 1, 1]
    assert change.tolist() == pytest.approx(expected, abs=1e-5)
    assert table["scale"].iloc[-1] == 0.8


def test_an_interrupted_save_keeps_the_old_cache(tmp_path, monkeypatch):
    path = tmp_path / "cache" / "x.pkl"
    data.save(path, "old")

    def half(self, content):
        with open(self, "wb") as file:
            file.write(content[:5])
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", half)
        with pytest.raises(KeyboardInterrupt):
            data.save(path, "new")
    assert pickle.loads(path.read_bytes()) == "old"
    data.save(path, "new")
    assert pickle.loads(path.read_bytes()) == "new"
    assert list(path.parent.iterdir()) == [path]


def test_capital_reductions_are_in_the_table():
    table = load_actions()
    cuts = table[table["kind"] == "capital reduction"]
    assert set(zip(cuts["code"], cuts["day"].dt.strftime("%Y-%m-%d"), strict=True)) == {
        ("2337", "2017-08-28"), ("2317", "2018-10-26"), ("2409", "2022-10-11"), ("3481", "2022-10-11"),
    }
