import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = {
    "Buy and hold, 0050": "#257de0",
    "Buy and hold, 15 stocks": "#f47230",
    "Strategy, high/low KD": "#00b894",
    "Strategy, close-only KD (2023)": "#6a4ce2",
}
# The two strategy lines end close together, so their labels move apart a little.
SHIFT = {"Strategy, high/low KD": 6, "Strategy, close-only KD (2023)": -6}
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"


def title(curves):
    ends = curves[list(COLORS)].iloc[-1] - 1
    strategies = ends[ends.index.str.startswith("Strategy")]
    holds = ends.drop(strategies.index)
    lost = strategies.max() < holds.min()
    return (
        f"The KD, RSI and MACD strategy {'lost to' if lost else 'did not always lose to'} buy and hold: "
        f"{strategies.min():.0%} to {strategies.max():.0%}, against {holds.min():.0%} to {holds.max():.0%}"
    )


def draw(curves, path):
    """Growth of 1 for the strategy and for buy and hold, over the full period."""
    fig, ax = plt.subplots(figsize=(10, 5.6), facecolor="white")
    for name, color in COLORS.items():
        curve = curves[name]
        ax.plot(curve.index, curve, color=color, linewidth=2, label=name, solid_capstyle="round")
        ax.plot(curve.index[-1], curve.iloc[-1], "o", color=color, markersize=8, markeredgecolor="white")
        ax.annotate(f"{name}  {curve.iloc[-1] - 1:+.0%}", (curve.index[-1], curve.iloc[-1]),
                    xytext=(10, SHIFT.get(name, 0)), textcoords="offset points", va="center", color=INK, fontsize=9)
    ax.set_ylim(0, 1.05 * curves[list(COLORS)].max().max())
    ax.set_xlim(curves.index[0], curves.index[-1])
    ax.set_ylabel("Value of NT$1, idle cash included", color=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    fig.text(0.07, 0.95, title(curves), fontsize=13, fontweight="bold", color=INK)
    fig.text(0.07, 0.905, "15 Taiwan stocks, equal starting cash, 2013 to 2022, after fees and tax, "
             "dividends included", fontsize=10, color=MUTED)
    fig.subplots_adjust(left=0.07, right=0.72, top=0.87, bottom=0.07)
    fig.savefig(path, dpi=150, metadata={"Software": None})
    plt.close(fig)
