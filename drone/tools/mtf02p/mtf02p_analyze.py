#!/usr/bin/env python3
"""MTF-02P bench logs (#200): tables and plots for height, baro at rest and flow.

Reads the three bench logs and prints one Markdown table each:

  --height  real_cm,t_s,rangefinder_cm,fc_altitude_cm   (drone held at measured heights)
  --baro    t_s,fc_altitude_cm,rangefinder_cm           (drone resting, not touched)
  --flow    t_s,step,msg,quality,a,b                    (raw MTF-02P frames over a floor line)

In the flow log, `msg` is `of` (optical flow: a, b = flow x, y) or `rf`
(rangefinder: a = distance in mm). `step` names a pass along the line, for
example `30cm_pass1`; rows outside a pass have an empty step.

  python3 drone/tools/mtf02p/mtf02p_analyze.py --height h.csv --baro b.csv --flow f.csv --plots out/
"""

import argparse
import csv
import pathlib
import statistics
from dataclasses import dataclass

LINE_MM = 1000  # length of the floor line the flow passes cover


@dataclass
class HeightRow:
    real_cm: int
    samples: int
    valid: int
    mean_cm: float
    error_cm: float
    spread_cm: float
    min_cm: int
    max_cm: int
    fc_altitude_cm: float


@dataclass
class BaroSummary:
    samples: int
    seconds: float
    mean_cm: float
    spread_cm: float
    min_cm: int
    max_cm: int
    drift_cm: int
    rangefinder_min_cm: int
    rangefinder_max_cm: int


@dataclass
class FlowPass:
    step: str
    frames: int
    quality_min: int
    quality_max: int
    sum_x: int
    sum_y: int
    height_mm: float
    scale: float  # |sum on the main axis| × height (mm) ÷ line length (mm)
    cross_axis: float  # |sum on the other axis| ÷ |sum on the main axis|


def read_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def height_table(rows):
    """One HeightRow per measured height, in increasing order.

    A rangefinder value of 0 or less means "no reading" and is left out of
    the mean, but still counted in `samples`."""
    by_height = {}
    for row in rows:
        real = int(row["real_cm"])
        by_height.setdefault(real, []).append(row)
    table = []
    for real in sorted(by_height):
        group = by_height[real]
        readings = [int(r["rangefinder_cm"]) for r in group]
        valid = [v for v in readings if v > 0]
        altitudes = [int(r["fc_altitude_cm"]) for r in group]
        mean = statistics.mean(valid)
        table.append(
            HeightRow(
                real_cm=real,
                samples=len(readings),
                valid=len(valid),
                mean_cm=mean,
                error_cm=mean - real,
                spread_cm=statistics.pstdev(valid),
                min_cm=min(valid),
                max_cm=max(valid),
                fc_altitude_cm=statistics.mean(altitudes),
            )
        )
    return table


def baro_summary(rows):
    altitudes = [int(r["fc_altitude_cm"]) for r in rows]
    ranges = [int(r["rangefinder_cm"]) for r in rows]
    first_t = float(rows[0]["t_s"])
    last_t = float(rows[-1]["t_s"])
    return BaroSummary(
        samples=len(altitudes),
        seconds=last_t - first_t,
        mean_cm=statistics.mean(altitudes),
        spread_cm=statistics.pstdev(altitudes),
        min_cm=min(altitudes),
        max_cm=max(altitudes),
        drift_cm=altitudes[-1] - altitudes[0],
        rangefinder_min_cm=min(ranges),
        rangefinder_max_cm=max(ranges),
    )


def flow_passes(rows, line_mm=LINE_MM):
    """One FlowPass per named step, in the order the steps first appear.

    The scale turns the flow sum into a distance: with the drone moved
    `line_mm` at height h, scale = |sum| × h ÷ line_mm. If the sensor's flow
    is an angle, the scale is the same at every height. Example: a sum of
    −600 over 1000 mm at 350 mm gives 600 × 350 ÷ 1000 = 210."""
    order = []
    flow = {}
    heights = {}
    for row in rows:
        step = row["step"]
        if not step:
            continue
        if step not in flow:
            order.append(step)
            flow[step] = []
            heights[step] = []
        if row["msg"] == "of":
            flow[step].append((int(row["quality"]), int(row["a"]), int(row["b"])))
        if row["msg"] == "rf":
            distance = int(row["a"])
            if distance > 0:
                heights[step].append(distance)
    passes = []
    for step in order:
        frames = flow[step]
        qualities = [q for q, _, _ in frames]
        sum_x = sum(x for _, x, _ in frames)
        sum_y = sum(y for _, _, y in frames)
        if abs(sum_x) >= abs(sum_y):
            main = abs(sum_x)
            other = abs(sum_y)
        else:
            main = abs(sum_y)
            other = abs(sum_x)
        height = statistics.median(heights[step])
        passes.append(
            FlowPass(
                step=step,
                frames=len(frames),
                quality_min=min(qualities),
                quality_max=max(qualities),
                sum_x=sum_x,
                sum_y=sum_y,
                height_mm=height,
                scale=main * height / line_mm,
                cross_axis=other / main,
            )
        )
    return passes


def print_tables(height=None, baro=None, passes=None):
    if height:
        print(
            "| Real (cm) | Rangefinder mean (cm) | Error (cm) | ± (cm) | Min–max | Valid | FC altitude (cm) |"
        )
        print("|---|---|---|---|---|---|---|")
        for r in height:
            print(
                f"| {r.real_cm} | {r.mean_cm:.1f} | {r.error_cm:+.1f} | {r.spread_cm:.1f} | "
                f"{r.min_cm}–{r.max_cm} | {r.valid}/{r.samples} | {r.fc_altitude_cm:.0f} |"
            )
        print()
    if baro:
        print(
            "| Samples | Duration (s) | FC altitude mean (cm) | ± (cm) | Min–max (cm) | Drift (cm) | Rangefinder (cm) |"
        )
        print("|---|---|---|---|---|---|---|")
        print(
            f"| {baro.samples} | {baro.seconds:.0f} | {baro.mean_cm:.1f} | {baro.spread_cm:.1f} | "
            f"{baro.min_cm}–{baro.max_cm} | {baro.drift_cm:+d} | {baro.rangefinder_min_cm}–{baro.rangefinder_max_cm} |"
        )
        print()
    if passes:
        print("| Pass | Height (mm) | Sum x | Sum y | Scale | Cross-axis | Quality |")
        print("|---|---|---|---|---|---|---|")
        for p in passes:
            print(
                f"| {p.step} | {p.height_mm:.0f} | {p.sum_x:+d} | {p.sum_y:+d} | {p.scale:.0f} | "
                f"{p.cross_axis:.0%} | {p.quality_min}–{p.quality_max} |"
            )
        print()


def plot(out_dir, height=None, baro_rows=None, passes=None):
    """Write height.png, baro_rest.png and flow.png (only those with data)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if height:
        fig, ax = plt.subplots(figsize=(6, 4))
        real = [r.real_cm for r in height]
        ax.plot(real, real, "--", color="grey", label="measured (tape)")
        ax.plot(real, [r.mean_cm for r in height], "o-", label="MTF-02P rangefinder")
        ax.plot(
            real, [r.fc_altitude_cm for r in height], "s-", label="FC altitude (baro)"
        )
        ax.set_xlabel("measured height (cm)")
        ax.set_ylabel("reading (cm)")
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out / "height.png"
        fig.savefig(path, dpi=120)
        plt.close(fig)
        written.append(path)
    if baro_rows:
        fig, ax = plt.subplots(figsize=(6, 4))
        t = [float(r["t_s"]) for r in baro_rows]
        ax.plot(
            t, [int(r["fc_altitude_cm"]) for r in baro_rows], label="FC altitude (baro)"
        )
        ax.plot(
            t,
            [int(r["rangefinder_cm"]) for r in baro_rows],
            label="MTF-02P rangefinder",
        )
        ax.set_xlabel("time (s)")
        ax.set_ylabel("cm")
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out / "baro_rest.png"
        fig.savefig(path, dpi=120)
        plt.close(fig)
        written.append(path)
    if passes:
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([p.height_mm for p in passes], [p.scale for p in passes], "o")
        ax.set_xlabel("height during the pass (mm)")
        ax.set_ylabel("flow scale (|sum| × height ÷ 1000 mm)")
        top = max(p.scale for p in passes) * 1.15
        ax.set_ylim(0, top)
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out / "flow.png"
        fig.savefig(path, dpi=120)
        plt.close(fig)
        written.append(path)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--height", help="height log (CSV)")
    ap.add_argument("--baro", help="baro-at-rest log (CSV)")
    ap.add_argument("--flow", help="flow log (CSV)")
    ap.add_argument(
        "--line-mm", type=float, default=LINE_MM, help="floor line length for --flow"
    )
    ap.add_argument("--plots", metavar="DIR", help="write the PNG plots to this folder")
    args = ap.parse_args(argv)

    height = None
    baro_rows = None
    baro = None
    passes = None
    if args.height:
        height = height_table(read_rows(args.height))
    if args.baro:
        baro_rows = read_rows(args.baro)
        baro = baro_summary(baro_rows)
    if args.flow:
        passes = flow_passes(read_rows(args.flow), args.line_mm)
    print_tables(height, baro, passes)
    if args.plots:
        for path in plot(args.plots, height, baro_rows, passes):
            print(f"Wrote {path}")


if __name__ == "__main__":
    main()
