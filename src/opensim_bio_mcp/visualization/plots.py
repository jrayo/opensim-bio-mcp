"""Figures generated *only* from a run directory's CSV artifacts.

Plots never call OpenSim and never compute new numbers beyond unit conversion
(m -> cm, m -> mm), so every plotted point is traceable to a CSV row.

Layout: one panel per muscle group (<= 4 muscles each, so the validated
categorical order is never cycled); colour = muscle, line style = condition.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Validated categorical order (light surface), first four slots.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
LINESTYLES = ["-", "--", ":", "-."]
TEXT = "#333333"
GRID = "#e6e6e6"


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _groups(spec: dict) -> list[tuple[str, list[str]]]:
    out = spec["outputs"]
    groups = list(out.get("muscle_groups", {}).items())
    grouped = {m for _, ms in groups for m in ms}
    rest = [m for m in out["muscles"] if m not in grouped]
    for i in range(0, len(rest), 4):
        groups.append((f"other ({i // 4 + 1})" if len(rest) > 4 else "other", rest[i:i + 4]))
    # split any user group larger than 4 so colours are never cycled
    final = []
    for name, ms in groups:
        for i in range(0, len(ms), 4):
            final.append((name if len(ms) <= 4 else f"{name} ({i // 4 + 1})", ms[i:i + 4]))
    return final


def _style(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#999999")
    ax.tick_params(colors=TEXT, labelsize=8)


def _x(row: dict) -> float:
    return float(row["sweep_value_deg"]) if row.get("sweep_value_deg") else float(row["sweep_value_native"])


def _panel_figure(rows, spec, value_key, scale, ylabel, title, out_path, coordinate=None):
    groups = _groups(spec)
    conditions = [c["id"] for c in spec["conditions"]]
    sweep = spec["sweep"]
    xlabel = f"{sweep['coordinate']} ({'deg' if rows and rows[0].get('sweep_value_deg') else 'native unit'})"
    data = defaultdict(list)
    for r in rows:
        if coordinate and r.get("coordinate") != coordinate:
            continue
        data[(r["condition"], r["muscle"])].append((_x(r), float(r[value_key]) * scale))

    n = len(groups)
    fig, axes = plt.subplots(1, n, figsize=(max(7.0, 4.2 * n), 4.2), squeeze=False, sharex=True)
    for ax, (gname, muscles) in zip(axes[0], groups):
        for mi, m in enumerate(muscles):
            for ci, cid in enumerate(conditions):
                pts = sorted(data.get((cid, m), []))
                if not pts:
                    continue
                ax.plot([p[0] for p in pts], [p[1] for p in pts], color=SERIES[mi],
                        linestyle=LINESTYLES[ci % len(LINESTYLES)], linewidth=2,
                        label=m if ci == 0 else None)
        if value_key == "moment_arm_m":
            ax.axhline(0, color="#999999", linewidth=0.8)
        ax.set_title(gname, fontsize=10, color=TEXT)
        ax.set_xlabel(xlabel, fontsize=9, color=TEXT)
        _style(ax)
        ax.legend(fontsize=8, frameon=False, loc="best")
    axes[0][0].set_ylabel(ylabel, fontsize=9, color=TEXT)
    if len(conditions) > 1:
        handles = [plt.Line2D([], [], color="#666666", linestyle=LINESTYLES[i % 4], linewidth=2)
                   for i in range(len(conditions))]
        fig.legend(handles, conditions, loc="lower center", ncol=len(conditions), fontsize=8,
                   frameon=False, title="condition (line style; overlapping lines = identical values)", title_fontsize=8)
    fig.suptitle(title, fontsize=10, color=TEXT)
    fig.tight_layout(rect=(0, 0.1 if len(conditions) > 1 else 0, 1, 0.88))
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_run(run_dir: Path) -> list[str]:
    run_dir = Path(run_dir)
    spec = json.loads((run_dir / "spec.json").read_text())
    model = spec["model"]["ref"]
    figdir = run_dir / "figures"
    figdir.mkdir(exist_ok=True)
    written = []

    lengths = _read_csv(run_dir / "lengths.csv")
    if lengths:
        p = figdir / "musculotendon_length.png"
        _panel_figure(lengths, spec, "musculotendon_length_m", 100.0, "Musculotendon length (cm)",
                      f"Musculotendon length vs {spec['sweep']['coordinate']}\nmodel: {model} (simulated)", p)
        written.append(p)

    arms = _read_csv(run_dir / "moment_arms.csv")
    for coord in spec["outputs"]["moment_arm_coordinates"]:
        p = figdir / f"moment_arm_{coord}.png"
        _panel_figure(arms, spec, "moment_arm_m", 100.0, f"Moment arm about {coord} (cm)",
                      f"Moment arm about {coord} — model: {model} (simulated)\n"
                      f"positive = tension produces a positive generalized force on {coord}",
                      p, coordinate=coord)
        written.append(p)

    fd = [r for r in arms if r.get("abs_diff_m")]
    if fd:
        tol = spec.get("verification", {}).get("moment_arm_abs_tol_m", 1e-4)
        fig, ax = plt.subplots(figsize=(6.5, 3.8))
        nonzero = [r for r in fd if float(r["abs_diff_m"]) > 0.0]
        n_zero = len(fd) - len(nonzero)
        xs = [_x(r) for r in nonzero]
        ys = [float(r["abs_diff_m"]) * 1000.0 for r in nonzero]
        ax.scatter(xs, ys, s=10, color=SERIES[0], alpha=0.6, linewidths=0,
                   label=f"{len(nonzero)} samples (all muscles, conditions)")
        if n_zero:
            ax.text(0.01, 0.02, f"{n_zero} of {len(fd)} samples agree exactly (0) and cannot be shown on a log axis",
                    transform=ax.transAxes, fontsize=8, color=TEXT)
        ax.axhline(tol * 1000.0, color=TEXT, linestyle="--", linewidth=1, label=f"tolerance {tol * 1000:g} mm")
        ax.set_yscale("log")
        ax.set_xlabel(f"{spec['sweep']['coordinate']} (deg)", fontsize=9, color=TEXT)
        ax.set_ylabel("|r_solver − (−dL/dq)| (mm)", fontsize=9, color=TEXT)
        ax.set_title("Moment-arm check: solver vs finite difference of length", fontsize=10, color=TEXT)
        _style(ax)
        ax.legend(fontsize=8, frameon=False)
        fig.tight_layout()
        p = figdir / "moment_arm_fd_residual.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        written.append(p)
    return [w.relative_to(run_dir).as_posix() for w in written]
