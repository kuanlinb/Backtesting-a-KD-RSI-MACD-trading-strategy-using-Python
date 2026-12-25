import numpy as np
import pandas as pd

from twbacktest import strategy


def test_rsi_of_exactly_50_gives_no_signal(monkeypatch):
    # Let KD and MACD agree with both sides, so that only RSI decides.
    n = 7
    monkeypatch.setattr(strategy, "macd_hist", lambda close: pd.Series(1.0, close.index))
    monkeypatch.setattr(strategy, "kd", lambda h, low, close, flat: (None, pd.Series(10.0, close.index)))
    rng = np.random.default_rng(0)
    for _ in range(200):
        # The same total rise and fall, with the float32 noise of Yahoo's prices.
        steps = rng.permutation([0.1, 0.2, 0.3, -0.1, -0.2, -0.3])
        close = 174.3 + np.concatenate([[0], steps.cumsum()])
        prices = pd.DataFrame({"Close": close.astype("float32").astype(float)}, pd.RangeIndex(n))
        buy, _ = strategy.signals(prices)
        assert not buy.iloc[-1]
