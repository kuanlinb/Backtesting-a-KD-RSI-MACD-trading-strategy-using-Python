# Backtesting a KD, RSI and MACD trading strategy using Python

[繁體中文](README.zh-TW.md)

**The strategy lost to buy and hold.** From 2013 to 2022 it made 15% on 15 Taiwan stocks. Buying the same stocks and doing nothing made 107%, and the 0050 ETF made 173%. All three pay the same fees and tax and include dividends.

![Growth of the strategy and of buy and hold, 2013 to 2022](results/equity.png)

I wrote the first version for a course in January 2023. It had several mistakes, listed [below](#what-was-wrong-in-the-2023-version). This is a rebuild of the same idea with the mistakes fixed. The old notebook is kept in [notebooks/original_2023.ipynb](notebooks/original_2023.ipynb).

## Results

2013 to 2022, 15 stocks with the same starting cash in each:

| | Total return | Per year | Sharpe | Max drawdown | Average share in stocks | Round trips |
|---|---:|---:|---:|---:|---:|---:|
| Strategy, close-only KD (as in 2023) | 14.6% | 1.4% | 0.30 | -9.6% | 28% | 19 |
| Same 15 stocks held at 28% | 25.4% | 2.3% | 0.58 | -7.3% | 28% | |
| Strategy, standard high/low KD | 23.9% | 2.2% | 0.38 | -16.3% | 23% | 9 |
| Same 15 stocks held at 23% | 20.4% | 1.9% | 0.58 | -5.9% | 23% | |
| Buy and hold, 15 stocks | 106.9% | 7.5% | 0.58 | -24.5% | 100% | 15 |
| Buy and hold, 0050 | 172.8% | 10.6% | 0.71 | -34.0% | 100% | 1 |

Total return by period. Each period starts again with cash:

| | 2013-2017 | 2018-2022 |
|---|---:|---:|
| Strategy, close-only KD | 12.1% | 2.2% |
| Strategy, high/low KD | 5.9% | 4.9% |
| Buy and hold, 15 stocks | 44.0% | 37.1% |
| Buy and hold, 0050 | 71.0% | 58.6% |

What I take from this:

- The strategy is in cash most of the time, and that explains most of the gap. RSI above 50 means the price has been rising, while D below 20 means it is near its recent low. Both rarely happen on the same day: with the 2023 KD, on 335 of 36,551 stock-days (0.9%). Only 33 of those days also have a positive MACD histogram, which makes them buy signals.
- To compare at equal exposure, I also held the same stocks at the strategy's average share every day. The close-only version still loses (14.6% against 25.4%). The high/low version earns a bit more (23.9% against 20.4%), but with a lower Sharpe ratio and a drawdown more than twice as deep. China Steel and Delta Electronics alone give about 20 of its 23.9 points.
- The same comparison by period is mixed. In 2013-2017 both versions earn slightly more than the same stocks at equal exposure (12.1% against 11.1% close-only, 5.9% against 5.1% high/low). In 2018-2022 the close-only version earns less (2.2% against 4.8%) and the high/low version about the same (4.9%). In both periods both versions have a lower Sharpe ratio and a deeper drawdown ([results/summary.csv](results/summary.csv)).
- With either KD the strategy beats buy and hold on 3 of the 15 stocks: HTC, China Steel and Innolux.
- 19 or 9 trades are too few to say anything about skill. 5 of the 19 close-only trades and 6 of the 9 high/low trades were closed only because the data ended. Changing only the KD formula moves the result from 14.6% to 23.9%, which shows how much it depends on small choices. All trades are in [results/trades.csv](results/trades.csv).

## Method

The rule uses the parameters of the 2023 notebook. I did not tune anything.

- **Buy** when RSI(6) > 50, D < 20 and the MACD histogram (12, 26, 9) > 0, all on the same day.
- **Sell** when RSI(6) < 50, D > 80 and the MACD histogram < 0, all on the same day.
- KD uses 9 days. The 2023 notebook used the highest and lowest *close*. The standard KD uses the high and the low. I report both.

How trades are simulated:

- A signal is known after the close and is filled at the next open. If the stock is halted, it is filled at the open when trading resumes.
- Each stock has its own account with the same starting cash. A buy uses all of it, a sell closes the whole position, and shares can be fractional. The 2023 notebook bought one more lot at every signal.
- The fee is 0.1425% on each side, and the tax is 0.3% on sells. Positions still open on the last day are sold at the last close.
- Buy and hold uses the same engine, cash and costs. For 0050 the real tax is 0.1%, which would add about 0.5 points to its return.
- Equity is recorded every day and includes idle cash, which earns nothing. The Sharpe ratio uses a risk-free rate of 0.
- The stocks held at 28% or 23% are rebalanced every day without extra costs.

### Prices

Prices come from Yahoo Finance through yfinance, and Yahoo has errors for Taiwan stocks. These are handled in [twbacktest/data.py](twbacktest/data.py):

- **0050 split.** Yahoo applies the 4-for-1 split of June 2025 only from 2014 on, so 0050 seems to fall 75% on 2014-01-02. Earlier prices are divided by 4.
- **Dividends, rights issues and capital reductions.** Some Yahoo dividends are missing or have the wrong size, for example Acer in July 2017 and 0050 in October 2014. I use the reference prices of the Taiwan Stock Exchange (TWSE) for every ex-day, saved in [data/corporate_actions.csv](data/corporate_actions.csv). Four stocks had a capital reduction: Macronix (2017), Hon Hai (2018), AUO and Innolux (2022).
- **Halted days.** Yahoo repeats the last price with zero volume. These rows are removed, so nothing is traded on them, and the account keeps its last value.
- **Anything else.** The run stops if a daily move is larger than the exchange's price limit.

### Checks

- `python verify.py` repeats the headline returns with separate pandas code. All 12 agree ([results/check_engine.csv](results/check_engine.csv)). It found one bug while I was writing the engine: when RSI was exactly 50, rounding noise could count as a sell signal.
- `python verify.py --twse CODE ...` compares prices with TWSE's own daily prices. I ran it for all 15 stocks and 0050 ([results/check_twse.csv](results/check_twse.csv)). Closes differ by at most 1.8%. Yahoo has a few wrong opens, up to 12% off, mostly on 2020-02-04, and lacks 13 or 14 trading days per stock, mostly Saturday sessions. On the exchange's prices the strategy makes 15.3% (close-only KD) and 24.2% (high/low KD) instead of 14.6% and 23.9%, so the conclusion does not change.
- The tests cover the indicators and trades worked out by hand, look-ahead, and each price repair.

## How to run

Python 3.11 or newer:

```
pip install -e ".[test]"
python run.py        # downloads prices once, then writes results/
python verify.py
pytest               # needs no network
```

`python run.py --refresh` downloads the prices again. Raw Yahoo prices are not in this repository. The download date, package versions and a checksum of the cleaned prices are in [results/run_info.json](results/run_info.json). Yahoo changes past prices now and then, so a later run can differ slightly.

## What was wrong in the 2023 version

| Mistake in 2023 | Effect |
|---|---|
| The "return rate" column shows only the last trade of each stock, not all trades. | Wrong for 5 of the 12 stocks that traded. Cathay Financial was -26.4% and should be -33.4%. China Steel was 0.3% and should be 27.8%. ([data/published_2023.csv](data/published_2023.csv)) |
| Six of the 15 codes are other companies. For example 2409 is AUO, not HTC, and 2337 (Macronix) is listed twice under two names. | With the 2023 list, Macronix counted twice, the strategy makes 72.7% and buy and hold 155.3%. With the right codes: 14.6% and 106.9%. |
| Buy and hold ignores dividends. | Without dividends, buy and hold makes 42.6% instead of 106.9%. |
| The strategy's percentage ignores idle cash, so it cannot be compared with buy and hold. | The strategy has only 28% of its money in stocks on average. |
| A "100%" win rate for 9 stocks. | 7 of the 9 had one trade. There were 19 round trips in total, and 6 of them were closed only because the data ended. I no longer report a win rate per stock. |
| KD uses closing prices instead of high and low. | 14.6% with the 2023 formula, 23.9% with the standard one. |
| Trades are filled at the same close that gives the signal. | Small: 14.1% instead of 14.6%. |
| The README mentions only the 0.1425% fee. The code also charged the 0.3% sell tax. | Small: 15.0% without the tax. |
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
