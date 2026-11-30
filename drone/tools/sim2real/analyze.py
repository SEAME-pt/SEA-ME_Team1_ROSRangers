#!/usr/bin/env python3
"""Analyse and plot a sim-to-real run log (#244).

A run log is a CSV, one row per SETPOINT sent (50 Hz):

    t_send_s, step, cmd_roll, cmd_pitch, cmd_yaw, t_read_s, rc_roll, rc_pitch, rc_yaw

`cmd_*` is the channel sent (us), `rc_*` what the FC reports back (MSP_RC),
read at `t_read_s` (empty when no reply came). Times are seconds on one clock.

For every step it finds the first reading where the FC shows the step's
values, and the time from the step's first send to that reading: the
command-to-FC latency. It also counts the send rate and the missing readings.

    python3 drone/tools/sim2real/analyze.py run.csv            # table
    python3 drone/tools/sim2real/analyze.py run.csv --plot out.png
"""

import argparse
import csv
import statistics
from dataclasses import dataclass

AXES = ("roll", "pitch", "yaw")


@dataclass
class Row:
    t_send: float
    step: str
    cmd: tuple
    t_read: float | None
    rc: tuple | None


@dataclass
class StepResult:
    step: str
    sent: int
    latency_s: float | None  # None: the FC never showed the step's values


@dataclass
class Summary:
    steps: list
    latencies_s: list
    send_rate_hz: float
    missing_readings: int
    rows: int


def read_log(path) -> list[Row]:
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            cmd = tuple(int(r[f"cmd_{a}"]) for a in AXES)
            t_read = None
            rc = None
            if r["t_read_s"]:
                t_read = float(r["t_read_s"])
                rc = tuple(int(r[f"rc_{a}"]) for a in AXES)
            rows.append(Row(float(r["t_send_s"]), r["step"], cmd, t_read, rc))
    return rows


def split_steps(rows: list[Row]) -> list[list[Row]]:
    """Consecutive rows with the same step name and command: one block per
    step, so two "level" steps in a row of the script stay apart only when
    another step sits between them (they always do)."""
    blocks = []
    for row in rows:
        same_step = blocks and blocks[-1][0].step == row.step
        if same_step and blocks[-1][0].cmd == row.cmd:
            blocks[-1].append(row)
        else:
            blocks.append([row])
    return blocks


def step_result(block: list[Row]) -> StepResult:
    """Latency: first reading equal to the step's command, minus the step's
    first send. Example: first send at 2.000 s, first matching reading at
    2.012 s -> 0.012 s."""
    start = block[0].t_send
    want = block[0].cmd
    for row in block:
        if row.rc == want:
            return StepResult(block[0].step, len(block), row.t_read - start)
    return StepResult(block[0].step, len(block), None)


def percentile(values, fraction):
    """Nearest-rank percentile. Example: 100 values, 0.99 -> the 99th smallest."""
    ordered = sorted(values)
    rank = max(1, round(fraction * len(ordered)))
    return ordered[rank - 1]


def summarize(rows: list[Row]) -> Summary:
    results = [step_result(block) for block in split_steps(rows)]
    latencies = [r.latency_s for r in results if r.latency_s is not None]
    duration = rows[-1].t_send - rows[0].t_send
    rate = 0.0
    if duration > 0:
        rate = (len(rows) - 1) / duration
    missing = sum(1 for row in rows if row.rc is None)
    return Summary(results, latencies, rate, missing, len(rows))


def report(summary: Summary) -> str:
    lines = [
        f"{summary.rows} setpoints, {summary.send_rate_hz:.1f} Hz, "
        f"{summary.missing_readings} without a reading"
    ]
    if summary.latencies_s:
        ms = [s * 1000 for s in summary.latencies_s]
        lines.append(
            f"command -> FC latency over {len(ms)} steps: median "
            f"{statistics.median(ms):.1f} ms, p99 {percentile(ms, 0.99):.1f} ms, "
            f"max {max(ms):.1f} ms"
        )
    never = [r.step for r in summary.steps if r.latency_s is None]
    if never:
        lines.append(f"never reached the FC: {', '.join(never)}")
    return "\n".join(lines)


def plot(rows: list[Row], out_path):
    """Commanded and read-back channel per axis over time, one panel each."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t0 = rows[0].t_send
    fig, panels = plt.subplots(len(AXES), 1, sharex=True, figsize=(10, 7))
    for i, axis in enumerate(AXES):
        panel = panels[i]
        panel.step(
            [r.t_send - t0 for r in rows],
            [r.cmd[i] for r in rows],
            where="post",
            label="sent",
        )
        read = [r for r in rows if r.rc is not None]
        panel.plot(
            [r.t_read - t0 for r in read],
            [r.rc[i] for r in read],
            ".",
            markersize=2,
            label="FC (MSP_RC)",
        )
        panel.set_ylabel(f"{axis} (us)")
        panel.legend(loc="upper right")
    panels[-1].set_xlabel("time (s)")
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", help="run log CSV")
    ap.add_argument("--plot", metavar="PNG", help="also write a plot")
    args = ap.parse_args(argv)
    rows = read_log(args.log)
    if not rows:
        raise SystemExit(f"{args.log}: no rows")
    print(report(summarize(rows)))
    if args.plot:
        plot(rows, args.plot)
        print(f"plot: {args.plot}")


if __name__ == "__main__":
    main()
