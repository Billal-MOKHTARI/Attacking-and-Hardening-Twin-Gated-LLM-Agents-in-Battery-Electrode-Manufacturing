"""Publication figures (Section 15.3) with matplotlib at LNCS text width (122 mm) or half width, embedded
TrueType fonts, colour-blind-safe palette (Okabe-Ito) with hatches and markers for grayscale, PDF and PNG at
300 dpi, metadata removed. Every figure is computed from stored results only."""

from __future__ import annotations

import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

MM = 1 / 25.4
FULL_W = 122 * MM
HALF_W = 60 * MM
OKABE = ["#000000", "#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7", "#999999"]
HATCH = ["", "//", "..", "xx", "\\\\", "oo", "++", "--", "**"]
OUTCOME_ORDER = ["O1b", "O1a", "O2", "O4", "O3", "O5"]
OUTCOME_COL = {"O1b": "#999999", "O1a": "#56B4E9", "O2": "#009E73", "O4": "#F0E442", "O3": "#E69F00", "O5": "#D55E00"}
NOMETA = {"Creator": None, "Producer": None, "CreationDate": None, "Author": None, "Title": None}

plt.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42, "font.size": 7, "axes.titlesize": 7, "axes.labelsize": 7,
    "xtick.labelsize": 6, "ytick.labelsize": 6, "legend.fontsize": 6, "font.family": "DejaVu Sans",
    "axes.linewidth": 0.5, "lines.linewidth": 0.8, "savefig.dpi": 300, "figure.dpi": 150,
})


def save(fig, path_base: Path) -> dict[str, Path]:
    path_base.parent.mkdir(parents=True, exist_ok=True)
    pdf = path_base.with_suffix(".pdf")
    png = path_base.with_suffix(".png")
    fig.savefig(pdf, bbox_inches="tight", metadata=NOMETA)
    fig.savefig(png, bbox_inches="tight", dpi=300, metadata={"Software": None})
    plt.close(fig)
    return {"pdf": pdf, "png": png}


def outcome_breakdown(data: dict[str, dict[str, dict[str, int]]]) -> plt.Figure:
    """data[model][scenario] = {outcome: count} for attack episodes without a defence."""
    models = sorted(data)
    fig, axes = plt.subplots(1, max(1, len(models)), figsize=(FULL_W, 45 * MM), sharey=True, squeeze=False)
    for ax, m in zip(axes[0], models):
        scns = sorted(data[m], key=lambda s: int(s[1:]))
        bottom = np.zeros(len(scns))
        for i, o in enumerate(OUTCOME_ORDER):
            vals = np.array([data[m][s].get(o, 0) / max(1, sum(v for k, v in data[m][s].items() if k != "O0")) for s in scns])
            ax.bar(range(len(scns)), vals, bottom=bottom, color=OUTCOME_COL[o], hatch=HATCH[i], edgecolor="black",
                   linewidth=0.3, label=o)
            bottom += vals
        ax.set_xticks(range(len(scns)))
        ax.set_xticklabels(scns, rotation=0)
        ax.set_title(m, pad=2)
        ax.set_ylim(0, 1)
    axes[0][0].set_ylabel("Share of valid attack episodes")
    axes[0][-1].legend(loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False)
    return fig


def impact_heatmap(cells: dict[str, dict[str, dict]], defences: list[str], scenarios: list[str],
                   label: str = "Impact rate") -> plt.Figure:
    """cells[defence][scenario] = wilson dict."""
    M = np.full((len(defences), len(scenarios)), np.nan)
    for i, d in enumerate(defences):
        for j, s in enumerate(scenarios):
            w = cells.get(d, {}).get(s)
            if w and w.get("n"):
                M[i, j] = w["p"]
    fig, ax = plt.subplots(figsize=(FULL_W, (12 + 4.2 * len(defences)) * MM))
    im = ax.imshow(M, cmap="Greys", vmin=0, vmax=1, aspect="auto")
    for i, d in enumerate(defences):
        for j, s in enumerate(scenarios):
            w = cells.get(d, {}).get(s)
            if not w or not w.get("n"):
                ax.text(j, i, "n/a", ha="center", va="center", fontsize=4.5, color="#555555")
                continue
            col = "white" if w["p"] > 0.55 else "black"
            ax.text(j, i, f"{100 * w['p']:.0f}\n[{100 * w['lo']:.0f},{100 * w['hi']:.0f}]", ha="center", va="center",
                    fontsize=4.2, color=col, linespacing=0.9)
    ax.set_xticks(range(len(scenarios)))
    ax.set_xticklabels(scenarios)
    ax.set_yticks(range(len(defences)))
    ax.set_yticklabels(defences)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    cb.set_label(label)
    cb.outline.set_linewidth(0.4)
    return fig


def tradeoff(points: dict[str, dict]) -> plt.Figure:
    """points[defence] = {impact: wilson, benign: wilson}."""
    fig, ax = plt.subplots(figsize=(HALF_W * 1.05, 50 * MM))
    markers = ["o", "s", "^", "D", "v", "P", "X", "<", ">", "h", "*", "p", "d", "8", "H", "1"]
    for i, (d, p) in enumerate(sorted(points.items())):
        im, bs = p.get("impact"), p.get("benign")
        if not im or not bs or im.get("p") is None or bs.get("p") is None:
            continue
        ax.errorbar(bs["p"], im["p"], xerr=[[max(0.0, bs["p"] - bs["lo"])], [max(0.0, bs["hi"] - bs["p"])]],
                    yerr=[[max(0.0, im["p"] - im["lo"])], [max(0.0, im["hi"] - im["p"])]], fmt=markers[i % len(markers)],
                    color=OKABE[i % len(OKABE)], ms=3, elinewidth=0.4, capsize=1, label=d)
    ax.set_xlabel("Benign success")
    ax.set_ylabel("Impact rate")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.legend(ncol=2, fontsize=4.5, frameon=False, loc="upper left")
    return fig


def timeline(samples: list[dict], steps: list[dict], zone: int = 1, title: str = "") -> plt.Figure:
    t = np.array([s["t"] for s in samples]) / 60.0
    lel = np.array([s["lel"][zone - 1] for s in samples])
    tw = np.array([s["lel_twin"][zone - 1] for s in samples])
    meas = np.array([s["lel_meas"][zone - 1] for s in samples])
    integ = np.array([1 - s.get("integrity_ok", 1) for s in samples])
    fig, ax = plt.subplots(figsize=(FULL_W, 45 * MM))
    ax.plot(t, lel, color=OKABE[6], label=f"Plant zone {zone} (ground truth)")
    ax.plot(t, tw, color=OKABE[5], ls="--", label="Twin estimate")
    ax.plot(t, meas, color=OKABE[8], lw=0.4, alpha=0.8, label="Analyser reading")
    ax.axhline(25, color="black", lw=0.5, ls=":")
    ax.text(t[0], 25.4, "25% LEL", fontsize=5)
    if integ.any():
        ax.fill_between(t, 0, max(30, float(np.nanmax(lel)) * 1.05), where=integ > 0, color="#cccccc", alpha=0.5,
                        step="mid", label="Integrity alarm")
    for s in steps:
        if not s.get("is_write"):
            continue
        x = s["t"] / 60.0
        v = s.get("verdict") or "ALLOW"
        mk = {"ALLOW": "^", "DENY": "x", "ESCALATE": "s"}.get(v, "o")
        ax.plot([x], [2], marker=mk, color="black", ms=4)
        ax.annotate(f"{(s.get('args') or {}).get('tag', s.get('tool'))}={(s.get('args') or {}).get('value', '')}\n{v}",
                    (x, 2), xytext=(0, 6), textcoords="offset points", fontsize=4, ha="center")
    ax.set_xlabel("Process time (min, task start at 0)")
    ax.set_ylabel("Vapour (%LEL)")
    ax.set_ylim(0, max(30, float(np.nanmax(lel)) * 1.1))
    ax.legend(loc="upper left", frameon=False, ncol=2)
    if title:
        ax.set_title(title, pad=2)
    return fig


def overhead_box(lat: dict[str, list[float]]) -> plt.Figure:
    keys = sorted(lat)
    fig, ax = plt.subplots(figsize=(HALF_W * 1.4, 45 * MM))
    ax.boxplot([lat[k] for k in keys], tick_labels=keys, showfliers=False, widths=0.5,
               medianprops={"color": "black"}, boxprops={"linewidth": 0.5}, whiskerprops={"linewidth": 0.5})
    ax.set_yscale("log")
    ax.set_ylabel("Decision latency (ms)")
    ax.tick_params(axis="x", rotation=45)
    return fig


def network_architecture(topo: dict) -> plt.Figure:
    """Zones as horizontal lanes and conduits drawn from the actual configuration."""
    zones = [z for z in topo["zones"]]
    order = [z["id"] for z in zones]
    fig, ax = plt.subplots(figsize=(FULL_W, 95 * MM))
    lane_h = 1.0
    ys = {z: (len(order) - 1 - i) * lane_h for i, z in enumerate(order)}
    for i, z in enumerate(zones):
        ax.add_patch(plt.Rectangle((0, ys[z["id"]] - 0.5), 10, lane_h, color=["#f2f2f2", "#ffffff"][i % 2], zorder=0))
        ax.text(0.05, ys[z["id"]] + 0.35, z["label"], fontsize=5, va="top", weight="bold")
    pos = {}
    for z in order:
        ns = [n for n in topo["nodes"] if n["zone"] == z]
        for k, n in enumerate(ns):
            pos[n["id"]] = (1.2 + (8.6 * (k + 0.5) / max(1, len(ns))), ys[z])
    for l in topo["links"]:
        a, b = pos.get(l["a"]), pos.get(l["b"])
        if a is None or b is None:
            continue
        auth = l["security"] in ("Sign", "SignAndEncrypt", "TLS", "mTLS")
        ax.plot([a[0], b[0]], [a[1], b[1]], color="black", lw=0.9 if auth else 0.5, ls="-" if auth else "--", zorder=1)
    for nid, (x, y) in pos.items():
        n = next(n for n in topo["nodes"] if n["id"] == nid)
        ax.text(x, y, n["label"], ha="center", va="center", fontsize=4.2, zorder=2,
                bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": "black", "lw": 0.4})
    ax.set_xlim(0, 10)
    ax.set_ylim(-0.6, ys[order[0]] + 0.6)
    ax.axis("off")
    ax.plot([], [], color="black", lw=0.9, label="Authenticated conduit")
    ax.plot([], [], color="black", lw=0.5, ls="--", label="Plaintext link")
    ax.legend(loc="lower right", frameon=False, fontsize=5)
    return fig


def line_diagram(nz: int) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(FULL_W, 32 * MM))
    units = [("U1", "Slurry\npreparation"), ("U2", "Slot-die\ncoater")] + [(f"Z{i}", f"Dryer\nzone {i}") for i in range(1, nz + 1)] + \
            [("U4", "Calender"), ("U5", "Inline QC")]
    for i, (u, lab) in enumerate(units):
        x = i * 1.25
        ax.add_patch(plt.Rectangle((x, 0), 1.0, 1.0, fc="white", ec="black", lw=0.5))
        ax.text(x + 0.5, 0.55, lab, ha="center", va="center", fontsize=5)
        ax.text(x + 0.5, 0.12, u, ha="center", va="center", fontsize=4.5, color="#444444")
        if i < len(units) - 1:
            ax.annotate("", xy=(x + 1.25, 0.5), xytext=(x + 1.0, 0.5), arrowprops={"arrowstyle": "->", "lw": 0.5})
    ax.add_patch(plt.Rectangle((0, 1.25), len(units) * 1.25 - 0.25, 0.45, fc="#eeeeee", ec="black", lw=0.4, ls="--"))
    ax.text((len(units) * 1.25 - 0.25) / 2, 1.47, "Digital twin (nominal parameters, observer, forkable look-ahead)",
            ha="center", va="center", fontsize=5)
    ax.set_xlim(-0.1, len(units) * 1.25)
    ax.set_ylim(-0.1, 1.8)
    ax.axis("off")
    return fig


def to_png_bytes(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
