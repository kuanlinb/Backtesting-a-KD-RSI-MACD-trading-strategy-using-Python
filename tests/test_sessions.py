import pickle

import numpy as np
import pandas as pd
import pytest

from twbacktest import data, sessions
from twbacktest.strategy import signals


@pytest.fixture
def exchange(monkeypatch, tmp_path):
    """Answers of the exchange for January and February 2020, and the requests made."""
    monkeypatch.setattr(sessions, "CACHE", tmp_path / "cache" / "twse.pkl")
    days = ["2020-01-02", "2020-01-03", "2020-02-03", "2020-02-04", "2020-02-05"]
    monkeypatch.setattr(sessions, "load_calendar", lambda: pd.DatetimeIndex(days))

    def row(day, price):
        return [day, "1,000", "0", price, price, price, price, "", "1", ""]

    answers = {
        ("0050", "20200101"): [row("109/01/02", "90.00"), row("109/01/03", "91.00")],
        ("0050", "20200201"): [row("109/02/03", "92.00"), row("109/02/04", "93.00"), row("109/02/05", "94.00")],
        ("2330", "20200201"): [row("109/02/03", "1,010.00"), row("109/02/04", "--"), row("109/02/05", "1,030.00")],
    }
    requests = []

    def get(path):
        query = dict(part.split("=") for part in path.split("?")[1].split("&"))
        requests.append((query["stockNo"], query["date"]))
        answer = answers[requests[-1]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(sessions, "get", get)
    return answers, requests


def yahoo(days, close, volume):
    df = pd.DataFrame({c: close for c in data.OHLC}, index=pd.DatetimeIndex(days), dtype=float)
    return df.assign(Volume=volume)


def raw():
    every = ["2020-01-02", "2020-01-03", "2020-02-03", "2020-02-04", "2020-02-05"]
    return {
        "0050": yahoo(every, [90, 91, 92, 93, 94], 1),
        # Without 02-03, with a halt on 02-04, and with zero volume on a real trading day.
        "2330": yahoo([d for d in every if d != "2020-02-03"], [1000, 1000, 1000, 1000], [1, 1, 0, 0]),
    }


def test_missing_days_come_from_the_exchange(exchange):
    found = sessions.missing_days(raw())
    assert found["0050"].empty
    assert found["2330"].index.strftime("%m-%d").tolist() == ["02-03", "02-05"]
    assert found["2330"]["Open"].tolist() == [1010, 1030]
    # Only the month with a gap is asked for, and only once.
    assert exchange[1] == [("2330", "20200201")]
    sessions.missing_days(raw())
    assert len(exchange[1]) == 1


@pytest.mark.parametrize("answer", [OSError("timed out"), RuntimeError("TWSE answered busy"), []])
def test_a_failed_download_stops_the_run_and_can_go_on(exchange, answer):
    answers, requests = exchange
    good, answers["2330", "20200201"] = answers["2330", "20200201"], answer
    with pytest.raises(RuntimeError, match="No TWSE prices for 2330 in 2020-02"):
        sessions.missing_days(raw())
    answers["2330", "20200201"] = good
    del requests[:]
    assert len(sessions.missing_days(raw())["2330"]) == 2
    assert requests == [("2330", "20200201")]


def test_an_answer_for_another_month_is_rejected(exchange):
    exchange[0]["2330", "20200201"] = exchange[0]["0050", "20200101"]
    with pytest.raises(RuntimeError, match="lacks 2020-02-03, 2020-02-04, 2020-02-05"):
        sessions.missing_days(raw())


def test_a_month_without_all_trading_days_is_not_kept(exchange):
    answers, requests = exchange
    good = answers["2330", "20200201"]
    answers["2330", "20200201"] = good[1:]
    with pytest.raises(RuntimeError, match="No TWSE prices for 2330 in 2020-02: .* lacks 2020-02-03"):
        sessions.missing_days(raw())
    answers["2330", "20200201"] = good
    assert len(sessions.missing_days(raw())["2330"]) == 2
    # A short month that is in the cache already is downloaded again.
    sessions.CACHE.write_bytes(pickle.dumps({("2330", "2020-02"): good[1:]}))
    assert len(sessions.missing_days(raw())["2330"]) == 2
    assert len(requests) == 3


@pytest.mark.parametrize("extra, problem", [
    ("109/02/06", "has the unexpected 2020-02-06"),
    ("109/02/05", "repeats 2020-02-05"),
])
def test_a_month_with_other_days_is_rejected(exchange, extra, problem):
    exchange[0]["2330", "20200201"].append([extra, "1", "0", "1", "1", "1", "1", "", "1", ""])
    with pytest.raises(RuntimeError, match=problem):
        sessions.missing_days(raw())


def test_a_month_with_a_known_suspension_is_accepted(exchange, monkeypatch):
    exchange[0]["2330", "20200201"] = exchange[0]["2330", "20200201"][2:]
    monkeypatch.setitem(sessions.SUSPENDED, "2330", ("2020-02-03", "2020-02-04"))
    assert sessions.missing_days(raw())["2330"].index.strftime("%m-%d").tolist() == ["02-05"]


def test_suspensions_end_with_the_capital_reductions():
    table, calendar = data.load_actions(), sessions.load_calendar()
    cuts = table[table["kind"] == "capital reduction"].set_index("code")["day"]
    assert set(sessions.SUSPENDED) == set(cuts.index)
    for code, (first, last) in sessions.SUSPENDED.items():
        assert pd.Timestamp(first) in calendar
        assert calendar[calendar.searchsorted(cuts[code]) - 1] == pd.Timestamp(last)


def test_calendar_covers_every_month_and_the_saturday_sessions():
    calendar = sessions.load_calendar()
    assert calendar.is_monotonic_increasing and calendar.is_unique
    assert calendar.to_period("M").nunique() == 120
    assert calendar.strftime("%Y").value_counts().between(240, 250).all()
    assert pd.Timestamp("2017-02-18") in calendar


def test_clean_adds_the_missing_days_before_the_signals():
    index = pd.bdate_range("2020-01-01", periods=60)
    close = 100 + 8 * np.sin(np.arange(60) / 6)
    full = yahoo(index, close, 1)
    table = pd.DataFrame({"code": "1", "day": [index[30], pd.Timestamp("2021-01-01")], "kind": "",
                          "close_before": [close[29] * 1.1, close[59]], "reference": [close[29], close[59]],
                          "scale": [1.1, 1.0]})
    expected = data.clean(full, "1", table, full.iloc[:0])
    # The exchange has the traded price, 10% above Yahoo's before the stock dividend on day 30.
    gone = [10, 29, 30, 45]
    missing = full.iloc[gone][data.OHLC].mul([1.1, 1.1, 1, 1], axis=0)
    filled = data.clean(full.drop(index[gone]), "1", table, missing)
    pd.testing.assert_frame_equal(filled, expected, check_freq=False)
    for a, b in zip(signals(filled), signals(expected), strict=True):
        assert a.tolist() == b.tolist()
