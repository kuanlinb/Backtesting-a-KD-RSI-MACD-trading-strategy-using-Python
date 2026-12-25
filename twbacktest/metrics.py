import pandas as pd


def daily_returns(result):
    """Daily returns of the whole account, idle cash included."""
    previous = result.equity.shift(1, fill_value=result.cash)
    return result.equity / previous - 1


def exposure(result):
    """Average share of the account that is in stocks."""
    return (result.held / result.equity).mean()


def summary(returns):
    """Metrics from a series of daily returns, with a risk-free rate of 0."""
    growth = (1 + returns).cumprod()
    years = (returns.index[-1] - returns.index[0]).days / 365.25
    peak = growth.cummax().clip(lower=1)
    std = returns.std()
    return pd.Series(
        {
            "total_return": growth.iloc[-1] - 1,
            "cagr": growth.iloc[-1] ** (1 / years) - 1,
            "sharpe": returns.mean() / std * 252**0.5 if std > 0 else float("nan"),
            "max_drawdown": (growth / peak - 1).min(),
        }
    )
