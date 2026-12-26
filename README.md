# Backtesting a KD, RSI and MACD trading strategy using Python

[繁體中文](README.zh-TW.md)

**The strategy lost to buy and hold.** From 2013 to 2022 it made 15% on 15 Taiwan stocks. Buying the same stocks and doing nothing made 107%, and the 0050 ETF made 173%. All three pay the same fees and tax and include dividends.

![Growth of the strategy and of buy and hold, 2013 to 2022](results/equity.png)

I wrote the first version for a course in January 2023. Six wrong stock codes alone turn the strategy's 15% into 73%. The main mistakes are listed [below](#what-was-wrong-in-the-2023-version). This is a rebuild of the same idea with the mistakes fixed. The old notebook is kept in [notebooks/original_2023.ipynb](notebooks/original_2023.ipynb).

## Results

2013 to 2022, 15 stocks with the same starting cash in each:

| | Total return | Per year | Sharpe | Max drawdown | Average share in stocks | Round trips |
|---|---:|---:|---:|---:|---:|---:|
| Strategy, close-only KD (as in 2023) | 15.3% | 1.4% | 0.31 | -9.5% | 29% | 19 |
| Same 15 stocks held at 29% (looking back) | 26.4% | 2.4% | 0.57 | -7.5% | 29% | |
| Strategy, standard high/low KD | 24.2% | 2.2% | 0.41 | -16.3% | 22% | 9 |
| Same 15 stocks held at 22% (looking back) | 19.2% | 1.8% | 0.57 | -5.6% | 22% | |
| Buy and hold, 15 stocks | 106.9% | 7.5% | 0.57 | -24.5% | 100% | 15 |
| Buy and hold, 0050 | 172.8% | 10.6% | 0.71 | -34.0% | 100% | 1 |

Total return by period. Each period starts again with cash:

| | 2013-2017 | 2018-2022 |
|---|---:|---:|
| Strategy, close-only KD | 12.7% | 1.8% |
| Strategy, high/low KD | 5.9% | 5.2% |
| Buy and hold, 15 stocks | 44.0% | 37.1% |
| Buy and hold, 0050 | 71.0% | 58.6% |

What I take from this:

- The strategy is in cash most of the time, while these stocks rose on average. The reason is that its buy conditions rarely meet. RSI(6) above 50 means the last six days went up more than down. D is smoothed twice, so D below 20 means that closes were low in their nine-day range in the days before, and it can stay there while the price already recovers. With the 2023 KD, both are true on 340 of 36,761 stock-days (0.9%). Only 34 of those days also have a positive MACD histogram, which makes them buy signals, and 8 of the 34 are at a nine-day closing high ([results/signals.csv](results/signals.csv)).
- As a rough comparison at equal exposure, I also held the same stocks at the strategy's average share every day. This looks back, because the average is only known at the end, and it assumes rebalancing without costs, so nobody could have traded it. The close-only version earns less than this (15.3% against 26.4%). The high/low version earns more (24.2% against 19.2%), but with a lower Sharpe ratio and a drawdown almost three times as deep. China Steel and Delta Electronics alone give about 20 of its 24.2 points.
- By period, the high/low version is ahead both times (5.9% against 5.1% in 2013-2017, 5.2% against 3.8% in 2018-2022). The close-only version is slightly ahead in 2013-2017 (12.7% against 12.0%) and behind in 2018-2022 (1.8% against 4.8%). In both periods both versions have a lower Sharpe ratio and a deeper drawdown ([results/summary.csv](results/summary.csv)).
- This comparison does not show how much of the gap to buy and hold comes from holding cash. Timing, the choice of stocks and their weights differ too.
- With either KD the strategy beats buy and hold on 3 of the 15 stocks: HTC, China Steel and Innolux.
- 19 or 9 trades are too few to say anything about skill. 5 of the 19 close-only trades and 5 of the 9 high/low trades were closed only because the data ended. Changing only the KD formula moves the result from 15.3% to 24.2%, which shows how much it depends on small choices. All trades are in [results/trades.csv](results/trades.csv).
- Other parameters do not save it. I ran 162 combinations of the RSI and KD days, the KD limits, the MACD spans and the KD formula. Over 2013-2022 they make between -2.8% and 77.4%, and none beats buy and hold in any of the three periods. The best one of 2013-2017 made 28.5% there and 4.9% in 2018-2022, where 111 others did better ([results/sensitivity.csv](results/sensitivity.csv)).

## Method

The rule uses the parameters of the 2023 notebook. I did not tune anything: the 162 combinations above are only a check.

- **Buy** when RSI(6) > 50, D < 20 and the MACD histogram (12, 26, 9) > 0, all on the same day.
- **Sell** when RSI(6) < 50, D > 80 and the MACD histogram < 0, all on the same day.
- RSI uses simple averages, as in 2023, not Wilder's smoothing. The indicators use prices adjusted for share changes but not for cash dividends, so a large dividend looks like a fall. The returns include dividends.
- KD uses 9 days. The 2023 notebook used the highest and lowest *close*. The standard KD uses the high and the low. I report both.

How trades are simulated:

- A signal is known after the close and is filled at the next open. If the stock is halted, it is filled at the open when trading resumes.
- Each stock has its own account with the same starting cash. A buy uses all of it, a sell closes the whole position, and shares can be fractional. The 2023 notebook bought one more lot at every signal.
- The fee is 0.1425% on each side, and the tax is 0.3% on sells. Positions still open on the last day are sold at the last close.
- Buy and hold uses the same engine, cash and costs. For 0050 the real tax is 0.1%, which would add about 0.5 points to its return.
- Equity is recorded every day and includes idle cash, which earns nothing. The Sharpe ratio uses a risk-free rate of 0.
- The stocks held at 29% or 22% use the strategy's average share over the whole period, known only afterwards, and are rebalanced every day without extra costs.

### Prices

Prices come from Yahoo Finance through yfinance, and Yahoo has errors for Taiwan stocks. These are handled in [twbacktest/data.py](twbacktest/data.py) and [twbacktest/sessions.py](twbacktest/sessions.py):

- **0050 split.** Yahoo applies the 4-for-1 split of June 2025 only from 2014 on, so 0050 seems to fall 75% on 2014-01-02. Earlier prices are divided by 4.
- **Dividends, rights issues and capital reductions.** Some Yahoo dividends are missing or have the wrong size, for example Acer in July 2017 and 0050 in October 2014. I use the reference prices of the Taiwan Stock Exchange (TWSE) for every ex-day, saved in [data/corporate_actions.csv](data/corporate_actions.csv). Four stocks had a capital reduction: Macronix (2017), Hon Hai (2018), AUO and Innolux (2022).
- **Missing trading days.** Yahoo lacks 14 trading days between 2013 and 2022, 13 for 0050. 11 of them are Saturday sessions. `run.py` takes the prices of these days from TWSE and adds them before it calculates any indicator, so that "the next open" is the real next open. Without them, three trades would end on a different day. The trading days are listed in [data/trading_days.csv](data/trading_days.csv). I took them from TWSE's prices of 0050, and the 20 other stocks have the same days except during their four capital reductions. If TWSE does not answer, or its answer for a month does not have exactly these days, the run stops with a message and does not keep that month.
- **Share changes.** Yahoo's prices are adjusted for stock dividends and capital reductions. The table of ex-days also holds the fixed number that turns Yahoo's price back into the traded price in each interval. I measured these numbers against ten years of TWSE closes. They do not depend on the Yahoo prices of the run. The run compares the closes before the ex-days, and the last close, with the table. When Yahoo rescales a whole series, for example after a new stock dividend, all these closes are off by the same number, and the run scales the series back. It does so only if both halves of these closes and the first month with TWSE prices agree on the number. It stops if the median is off by more than 0.01% and they disagree, or if a single one is still off by more than 0.5%. A smaller change in only a part of a series can go unnoticed.
- **Halted days.** Yahoo repeats the last price with zero volume. These rows are removed, so nothing is traded on them, and the account keeps its last value.
- **Anything else.** The run stops if a daily move is larger than the exchange's price limit.

### Checks

- `python verify.py` repeats the headline returns with separate pandas code. All 12 agree ([results/check_engine.csv](results/check_engine.csv)). It found one bug while I was writing the engine: when RSI was exactly 50, rounding noise could count as a sell signal.
- `python verify.py --twse CODE ...` compares prices with TWSE's own daily prices. I ran it for all 15 stocks and 0050 ([results/check_twse.csv](results/check_twse.csv)). Closes on Yahoo's own days differ by at most 1.8%. Yahoo's opens on 2020-02-04 are wrong, by up to 12%, and I have not repaired them. No trade is filled on that day. On the exchange's prices alone the strategy makes the same 15.3% (close-only KD) and 24.2% (high/low KD). The file also covers the five other companies in the 2023 list, where closes differ by up to 2.9% and the open of 2020-02-04 by up to 20%.
- The tests cover the indicators and trades worked out by hand, look-ahead in the signals and in the price repairs, and each price repair.

## How to run

Python 3.11 or newer:

```
pip install -e ".[test]"
python run.py
python verify.py
pytest
```

The first `python run.py` takes about 20 minutes, because it asks TWSE for one month of one stock at a time, about 300 times, with a pause of 3 seconds. If it stops, run it again and it goes on from there. `python run.py --refresh` downloads the Yahoo prices again. Both scripts overwrite `results/`, so `git diff results` shows any difference from the published numbers. Raw prices are not in this repository. The download date, package versions and a checksum of the cleaned prices are in [results/run_info.json](results/run_info.json). Yahoo changes past prices now and then, so a later run can differ slightly.

## What was wrong in the 2023 version

| Mistake in 2023 | Effect |
|---|---|
| The "return rate" column shows only the last trade of each stock, not all trades. | Wrong for 5 of the 12 different stocks that traded. Compounded over all its trades, Cathay Financial is -33.4%, not -26.4%, and China Steel is 27.8%, not 0.3%. ([data/published_2023.csv](data/published_2023.csv)) |
| Six of the 15 codes are other companies. For example 2409 is AUO, not HTC, and 2337 (Macronix) is listed twice under two names. | With the 2023 list, Macronix counted twice, the strategy makes 73.4% and buy and hold 155.3%. With the right codes: 15.3% and 106.9%. |
| Buy and hold ignores dividends. | On Yahoo's split-adjusted prices alone, buy and hold makes 42.6% instead of 106.9%. This leaves out dividends, but also rights issues and the cash paid back in two capital reductions. |
| The strategy's percentage ignores idle cash, so it cannot be compared with buy and hold. | Most of the strategy's money sits in cash: only 29% is in stocks on average. |
| A "100%" win rate for 9 different stocks. | 7 of the 9 had one trade. Counting each code once, there were 19 round trips, and 6 of them were closed only because the data ended. With Macronix (2337) counted twice, as in the table of 2023, it is 20 and 7. I no longer report a win rate per stock. |
| KD uses closing prices instead of high and low. | 15.3% with the 2023 formula, 24.2% with the standard one. |
| Trades are filled at the same close that gives the signal. | Small: 14.9% instead of 15.3%. |
| The README mentions only the 0.1425% fee. The code also charged the 0.3% sell tax. | Small: 15.8% without the tax. |
| The README says to buy when MACD crosses the signal line. The code only checks which side it is on. | The text was wrong. The rule above is what the code did and still does. |
| The code breaks on pandas 3. RSI goes wrong without an error, then KD and the backtest stop with one. | Rewritten, and tested with pandas 2.2.0 and 3.1.2. |
| The two result tables for 30-minute data do not match each other. | Dropped. Yahoo keeps only about 60 days of that data, so I cannot repeat it. |

The returns of the rebuilt version in the right column come from putting one mistake back at a time ([results/corrections.csv](results/corrections.csv)).

The corrected codes follow the Chinese names in the 2023 report: 2498 HTC, 3481 Innolux (formerly Chi Mei), 6505 Formosa Petrochemical, 1402 Far Eastern New Century, 2347 Synnex and 2912 President Chain Store. The English list in the old README also named the wrong company for three of them: MediaTek for HTC, Largan for Synnex and Uni-President Enterprises for President Chain Store. The old README also had 2883 for Cathay Financial, which is 2882. The full list is in [data/universe.csv](data/universe.csv).

## Limitations

- **There is survivorship bias.** The list was made after the ten years had ended, from companies that were still listed. That probably makes buy and hold look better than it would have for someone choosing in 2013, and it can affect the strategy too. I have not checked that each one was the largest of its industry in the Taiwan 50 in 2013.
- There are very few trades, one market and one ten-year period.
- Fills at the open assume there is someone to trade with. One buy, HTC on 2013-07-31, falls on a day when the price stayed at one level after a sharp fall.
- Slippage, minimum fees and lot sizes are ignored.
- Dividends are reinvested at the ex-day reference price, and rights issues are valued at the same reference price.

This was a course project. It is not investment advice.
