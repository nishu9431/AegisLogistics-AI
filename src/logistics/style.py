"""One chart style for every figure. Colours are a colour-blind-checked set."""
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

from logistics.config import ROOT

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
DIVERGING = LinearSegmentedColormap.from_list("blue_grey_red", ["#1757ac", "#84b9f3", "#efefef", "#f3a09c", "#b52a2c"])


def use() -> None:
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "font.size": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "axes.titlelocation": "left",
        "axes.titlesize": 11, "axes.titlecolor": INK, "axes.grid": True, "axes.grid.axis": "y",
        "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": .8, "lines.linewidth": 2,
        "xtick.color": MUTED, "ytick.color": MUTED, "xtick.major.size": 0, "ytick.major.size": 0,
        "legend.frameon": False,
    })


def save(fig, name: str) -> None:
    folder = ROOT / "docs" / "figures"
    folder.mkdir(parents=True, exist_ok=True)
    fig.savefig(folder / f"{name}.png", facecolor="white")
