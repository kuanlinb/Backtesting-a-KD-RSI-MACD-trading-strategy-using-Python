from pathlib import Path

import pandas as pd
import pytest

from twbacktest.data import clean, load_actions, load_universe

HERE = Path(__file__).parent


def yahoo(index, close, volume=None):
    df = pd.DataFrame({c: close for c in ("Open", "High", "Low", "Close")}, index=pd.DatetimeIndex(index))
    df["Volume"] = volume or [1000] * len(df)
    return df.astype(float)


def actions(*rows):
    df = pd.DataFrame(rows, columns=["code", "day", "kind", "close_before", "reference"])
    return df.assign(day=pd.to_datetime(df["day"]))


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
    table = actions(("2409", "2022-10-11", "cut", 14.70, 15.87), ("2409", "2022-12-31", "end", 15.87, 15.87))
    px = clean(raw, "2409", table)
    assert px.index.strftime("%m-%d").tolist() == ["09-28", "10-11"]
    assert total_return(px) == pytest.approx(1)


def test_0050_before_2014_is_rescaled():
    raw = yahoo(["2013-12-31", "2014-01-02"], [58.70, 14.6375])
    end = actions(("0050", "2014-02-01", "end", 58.55, 58.55))
    px = clean(raw, "0050", end)
    assert total_return(px) == pytest.approx(58.55 / 58.70)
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


def test_capital_reductions_are_in_the_table():
    table = load_actions()
    cuts = table[table["kind"] == "capital reduction"]
    assert set(zip(cuts["code"], cuts["day"].dt.strftime("%Y-%m-%d"), strict=True)) == {
        ("2337", "2017-08-28"), ("2317", "2018-10-26"), ("2409", "2022-10-11"), ("3481", "2022-10-11"),
    }
