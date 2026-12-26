"""Refresh data/corporate_actions.csv from the Taiwan Stock Exchange.

Run with: python -m twbacktest.actions

The scale column is kept from the old file. It is the traded price divided by Yahoo's price
in the days before each action. Yahoo does not publish it, so it was measured once, as the
median over all these days, and verify.py --twse checks it. New rows need it filled in.
"""

import json
import ssl
import time
import urllib.request

import pandas as pd

from .data import DATA, all_codes, load_actions

BASE = "https://www.twse.com.tw/rwd/zh/"
# Python 3.13 and newer are stricter about certificates, and the root of TWSE's has no key identifier.
TLS = ssl.create_default_context()
TLS.verify_flags &= ~ssl.VERIFY_X509_STRICT


def get(path):
    time.sleep(3)  # the exchange blocks clients that ask too fast
    request = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60, context=TLS) as response:
        answer = json.load(response)
    if answer.get("stat") != "OK":
        raise RuntimeError(f"TWSE answered {answer.get('stat')} for {path}")
    return answer["data"]


def number(text):
    return float(text.replace(",", ""))


def day(text):
    """102年07月15日 or 102/07/15 (year of the republic) -> 2013-07-15"""
    y, m, d = text.strip("*日 ").replace("年", "/").replace("月", "/").split("/")
    return pd.Timestamp(int(y) + 1911, int(m), int(d))


def fetch(codes, first=2013, last=2022):
    rows = []
    for year in range(first, last + 1):
        span = f"startDate={year}0101&endDate={year}1231&response=json"
        for r in get(f"exRight/TWT49U?{span}"):
            if r[1] in codes:
                rows.append((r[1], day(r[0]), "ex-dividend or ex-rights", number(r[3]), number(r[4])))
    span = f"startDate={first}0101&endDate={last}1231&response=json"
    for r in get(f"reducation/TWTAUU?{span}"):  # the address is misspelled by TWSE
        if r[1] in codes:
            rows.append((r[1], day(r[0]), "capital reduction", number(r[3]), number(r[4])))
    # The last close is needed to know the scale of Yahoo's prices after the last action.
    for code in sorted(codes):
        close = number(get(f"afterTrading/STOCK_DAY?date={last}1201&stockNo={code}&response=json")[-1][6])
        rows.append((code, pd.Timestamp(last + 1, 1, 1), "end of data", close, close))
    columns = ["code", "day", "kind", "close_before", "reference"]
    return pd.DataFrame(rows, columns=columns).sort_values(["code", "day"])


if __name__ == "__main__":
    scales = load_actions()[["code", "day", "scale"]]
    table = fetch(set(all_codes())).merge(scales, how="left", on=["code", "day"])
    table.to_csv(DATA / "corporate_actions.csv", index=False, lineterminator="\n")
    print(f"{len(table)} rows written")
