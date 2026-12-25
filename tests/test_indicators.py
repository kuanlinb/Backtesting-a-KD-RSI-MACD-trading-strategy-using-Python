import numpy as np
import pandas as pd
import pytest

from twbacktest.indicators import kd, macd_hist, rsi


def test_rsi_by_hand():
    # Changes: +2, -1, +3. Over 3 days gains average 5/3 and losses 1/3.
    values = rsi(pd.Series([10.0, 12, 11, 14]), period=3)
    assert values.iloc[1:].tolist() == pytest.approx([100, 100 * 2 / 3, 100 * 5 / 6])


def test_rsi_stays_between_0_and_100():
    # The 2023 function fails this on pandas 3, because its chained assignment does nothing.
    close = pd.Series(100 * np.exp(np.random.default_rng(0).normal(0, 0.02, 500).cumsum()))
    assert rsi(close).iloc[1:].between(0, 100).all()


def test_kd_by_hand():
    high = pd.Series([10.0, 12, 13])
    low = pd.Series([8.0, 9, 11])
    close = pd.Series([9.0, 11, 12])
    k, d = kd(high, low, close, period=2)
    # RSV: (11-8)/(12-8) = 75, then (12-9)/(13-9) = 75.
    assert k.tolist() == pytest.approx([50, 175 / 3, 575 / 9])
    assert d.tolist() == pytest.approx([50, 475 / 9, 1525 / 27])


def test_kd_of_a_flat_window():
    flat = pd.Series([10.0] * 4)
    assert kd(flat, flat, flat)[1].tolist() == [50] * 4
    assert kd(flat, flat, flat, flat=0.0)[1].iloc[-1] < 50  # the 2023 choice


def test_macd_by_hand():
    # With spans 1, 3 and 1 the EMAs have weights 1, 1/2 and 1, so the histogram is 0.
    close = pd.Series([10.0, 14, 12])
    assert macd_hist(close, signal=1, fast=1, slow=3).tolist() == pytest.approx([0, 0, 0])
    # With a signal span of 3: dif = 0, 2, 0 and its EMA = 0, 1, 0.5.
    assert macd_hist(close, signal=3, fast=1, slow=3).tolist() == pytest.approx([0, 1, -0.5])
