import json
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture
def cell():
    """The notebook cell that ran the 2023 backtest."""
    notebook = json.loads((ROOT / "notebooks" / "original_2023.ipynb").read_text(encoding="utf-8"))
    return next(c for c in notebook["cells"] if "".join(c["source"]).startswith("df = 完整版實作("))


@pytest.fixture
def table():
    return pd.read_csv(ROOT / "data" / "published_2023.csv", dtype={"code": str})


def test_published_table_is_copied_from_the_notebook(cell, table):
    text = "".join(cell["outputs"][-1]["data"]["text/plain"])
    rows = re.findall(r"(\d{4})\.TW +(\S+) % +\S+ % +(\S+) %", text)
    assert table["code"].tolist() == [r[0] for r in rows]
    assert table["published_return"].fillna(-999).tolist() == [float(r[1].replace("NaN", "-999")) for r in rows]
    assert table["published_buy_and_hold"].tolist() == [float(r[2]) for r in rows]


def test_other_columns_follow_from_the_trade_lists_in_the_notebook(cell, table):
    text = "".join("".join(o["text"]) for o in cell["outputs"] if o["output_type"] == "stream")
    stocks = text.split("淨收益：")[1:]  # one part per stock, in the order of the table
    assert len(stocks) == len(table)
    for stock, row in zip(stocks, table.itertuples(), strict=True):
        # Sells only: the date and the growth of 1 over all trades so far.
        sells = re.findall(r"^\d+ +(\d\d/\d\d) +-\d+ .* (\S+)$", stock, re.MULTILINE)
        assert row.round_trips == len(sells)
        # The 2023 code sold what was left on 12/30, the last day of the data.
        assert row.forced_closes == sum(day == "12/30" for day, _ in sells)
        if sells:
            assert row.cumulative_return == pytest.approx(100 * (float(sells[-1][1]) - 1), abs=0.006)
        else:
            assert pd.isna(row.cumulative_return)
