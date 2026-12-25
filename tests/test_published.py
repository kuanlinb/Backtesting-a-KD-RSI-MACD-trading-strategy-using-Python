import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent


def test_published_table_is_copied_from_the_notebook():
    notebook = json.loads((ROOT / "notebooks" / "original_2023.ipynb").read_text(encoding="utf-8"))
    cell = next(c for c in notebook["cells"] if "".join(c["source"]).startswith("df = 完整版實作("))
    text = "".join(cell["outputs"][-1]["data"]["text/plain"])
    rows = re.findall(r"(\d{4})\.TW +(\S+) % +\S+ % +(\S+) %", text)
    table = pd.read_csv(ROOT / "data" / "published_2023.csv", dtype={"code": str})
    assert table["code"].tolist() == [r[0] for r in rows]
    assert table["published_return"].fillna(-999).tolist() == [float(r[1].replace("NaN", "-999")) for r in rows]
    assert table["published_buy_and_hold"].tolist() == [float(r[2]) for r in rows]
