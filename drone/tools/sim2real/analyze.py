#!/usr/bin/env python3
"""Analyse and plot a sim-to-real run log (#244).

A run log is a CSV, one row per SETPOINT sent (50 Hz):

    t_send_s, step, cmd_roll, cmd_pitch, cmd_yaw, t_read_s, rc_roll, rc_pitch, rc_yaw

`cmd_*` is the channel sent (us), `rc_*` what the FC reports back (MSP_RC),
read at `t_read_s` (empty when no reply came). Times are seconds on one clock.

Every step is timed against the **raw readings**, not one reading per send
(#263 review, point 5): its latency is the time from the step's first send
to the first reading at or after it, and before the next step, that shows
the step's values. A step is left out when the FC already showed its values
in the last reading before its first send (point 4): `level start` after a
neutral wait, a level after a level, a step the radio already holds. Its
"latency" would only be the readback time. `--axes` limits the comparison
(with mask 8 only yaw reaches the FC). It also counts the send rate and the
sends with no reading before the next send.

The readings come from the run log itself (SITL), or, on the drone, from
`msp_check.py --usb rc --log` with `--reads` (the sends log is then the
first argument; both use time.monotonic() on the same laptop).

    python3 drone/tools/sim2real/analyze.py run.csv            # table
    python3 drone/tools/sim2real/analyze.py run.csv --axes yaw --plot out.png
    python3 drone/tools/sim2real/analyze.py sends.csv --reads reads.csv --axes yaw
"""

import argparse
import bisect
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
class Reading:
    t: float
    rc: tuple  # roll, pitch, yaw (us)


@dataclass
class StepResult:
    step: str
    sent: int
    changed: bool  # False: the FC already showed this command (left out)
    latency_s: float | None  # None: unchanged, or the FC never showed it
    no_readings: bool = False  # no reading at all in its window (#265 review)


@dataclass
class Summary:
    steps: list
    latencies_s: list
    send_rate_hz: float
    missing_readings: int  # sends with no reading before the next send
    rows: int


def read_log(path) -> list[Row]:
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            cmd = tuple(int(r[f"cmd_{a}"]) for a in AXES)
            t_read = None
            rc = None
            channels = [r.get(f"rc_{a}") or "" for a in AXES]
            # A reading counts only with its time and every channel. A sends
            # log (run 3) has no reading columns at all.
            if r.get("t_read_s") and all(channels):
                t_read = float(r["t_read_s"])
                rc = tuple(int(c) for c in channels)
            rows.append(Row(float(r["t_send_s"]), r["step"], cmd, t_read, rc))
    return rows


def read_reads(path) -> list[Reading]:
    """A `msp_check.py rc --log` file: t_read_s, rc_roll, rc_pitch, rc_yaw,
    ... A row with a missing channel is skipped."""
    reads = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            channels = [r.get(f"rc_{a}") or "" for a in AXES]
            if r.get("t_read_s") and all(channels):
                reads.append(
                    Reading(float(r["t_read_s"]), tuple(int(c) for c in channels))
                )
    return reads


def reads_from_rows(rows: list[Row]) -> list[Reading]:
    """The readings of a run log (one per send at most)."""
    return [Reading(row.t_read, row.rc) for row in rows if row.rc is not None]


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


def pick(values, axes) -> tuple:
    """The values of `axes`, in that order. Example: ((1650, 1500, 1500),
    ("yaw",)) -> (1500,)."""
    return tuple(values[AXES.index(axis)] for axis in axes)


class Readings:
    """Readings sorted by time, with the two lookups a step needs."""

    def __init__(self, reads: list[Reading]):
        self.reads = sorted(reads, key=lambda r: r.t)
        self.times = [r.t for r in self.reads]

    def last_before(self, t: float) -> Reading | None:
        i = bisect.bisect_left(self.times, t)
        if i == 0:
            return None
        return self.reads[i - 1]

    def between(self, t_from: float, t_to: float) -> list[Reading]:
        """Readings with t_from <= t < t_to."""
        first = bisect.bisect_left(self.times, t_from)
        end = bisect.bisect_left(self.times, t_to)
        return self.reads[first:end]


def step_result(
    block: list[Row], t_next: float, readings: Readings, axes
) -> StepResult:
    """One step, timed against the raw readings. Example (#263 review, point
    5): first send at 1.000 s; readings at 1.002 (old value), 1.012 (new) and
    1.022 (new) -> latency 0.012 s. Left out (changed False) when the last
    reading before 1.000 s already showed the step's values (point 4); for
    the first step, with no reading before it, when its first reading does."""
    name = block[0].step
    t0 = block[0].t_send
    want = pick(block[0].cmd, axes)
    window = readings.between(t0, t_next)
    if not window:
        # No reading while it was sent: say so instead of judging it from an
        # older reading (#265 review, e.g. msp_check stopped mid-run)
        return StepResult(name, len(block), True, None, no_readings=True)
    before = readings.last_before(t0)
    if before is not None:
        changed = pick(before.rc, axes) != want
    else:
        changed = pick(window[0].rc, axes) != want
    if not changed:
        return StepResult(name, len(block), False, None)
    for reading in window:
        if pick(reading.rc, axes) == want:
            return StepResult(name, len(block), True, reading.t - t0)
    return StepResult(name, len(block), True, None)


def missing_readings(rows: list[Row], readings: Readings) -> int:
    """Sends with no reading at or after them and before the next send."""
    missing = 0
    for i, row in enumerate(rows):
        t_next = float("inf")
        if i + 1 < len(rows):
            t_next = rows[i + 1].t_send
        if not readings.between(row.t_send, t_next):
            missing = missing + 1
    return missing


def percentile(values, fraction):
    """Nearest-rank percentile. Example: 100 values, 0.99 -> the 99th smallest."""
    ordered = sorted(values)
    rank = max(1, round(fraction * len(ordered)))
    return ordered[rank - 1]


def send_period(rows: list[Row]) -> float:
    """The median time between two sends. Example: sends 20 ms apart ->
    0.02. One send only: the SETPOINT period, 1 / 50 Hz."""
    gaps = [b.t_send - a.t_send for a, b in zip(rows, rows[1:])]
    if not gaps:
        return 0.02
    return statistics.median(gaps)


def summarize(
    rows: list[Row], axes=AXES, reads: list[Reading] | None = None
) -> Summary:
    """`reads`: the raw readings (run 3); None takes them from the run log."""
    if reads is None:
        reads = reads_from_rows(rows)
    readings = Readings(reads)
    blocks = split_steps(rows)
    period = send_period(rows)
    results = []
    for i, block in enumerate(blocks):
        # The last step's window ends one period after its last send, so a
        # later, unrelated reading is never taken as its latency (#265 review)
        t_next = block[-1].t_send + period
        if i + 1 < len(blocks):
            t_next = blocks[i + 1][0].t_send
        results.append(step_result(block, t_next, readings, axes))
    latencies = [r.latency_s for r in results if r.latency_s is not None]
    duration = rows[-1].t_send - rows[0].t_send
    rate = 0.0
    if duration > 0:
        rate = (len(rows) - 1) / duration
    missing = missing_readings(rows, readings)
    return Summary(results, latencies, rate, missing, len(rows))


def report(summary: Summary) -> str:
    lines = [
        f"{summary.rows} setpoints, {summary.send_rate_hz:.1f} Hz, "
        f"{summary.missing_readings} without a reading"
    ]
    unchanged = sum(1 for r in summary.steps if not r.changed)
    if summary.latencies_s:
        ms = [s * 1000 for s in summary.latencies_s]
        # Nearest-rank p99 of fewer than 100 values is the max: show it only
        # when it says something
        spread = f"max {max(ms):.1f} ms"
        if len(ms) >= 100:
            spread = f"p99 {percentile(ms, 0.99):.1f} ms, " + spread
        lines.append(
            f"command -> FC latency over {len(ms)} steps ({unchanged} unchanged "
            f"left out): median {statistics.median(ms):.1f} ms, {spread}"
        )
    never = [
        r.step
        for r in summary.steps
        if r.changed and r.latency_s is None and not r.no_readings
    ]
    if never:
        lines.append(f"never reached the FC: {', '.join(never)}")
    blind = [r.step for r in summary.steps if r.no_readings]
    if blind:
        lines.append(f"no readings while sent: {', '.join(blind)}")
    return "\n".join(lines)


def plot(rows: list[Row], out_path, reads: list[Reading] | None = None):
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
        if reads is None:
            reads = reads_from_rows(rows)
        panel.plot(
            [r.t - t0 for r in reads],
            [r.rc[i] for r in reads],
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
    ap.add_argument("log", help="run log CSV, or the sends log with --reads")
    ap.add_argument(
        "--reads", metavar="CSV", help="the raw readings: msp_check.py rc --log (run 3)"
    )
    ap.add_argument("--plot", metavar="PNG", help="also write a plot")
    ap.add_argument(
        "--axes",
        default=",".join(AXES),
        help="axes to compare, e.g. yaw with mask 8 (default: roll,pitch,yaw)",
    )
    args = ap.parse_args(argv)
    axes = tuple(a.strip() for a in args.axes.split(",") if a.strip())
    if not axes:
        raise SystemExit(f"no axes given: use some of {', '.join(AXES)}")
    unknown = [a for a in axes if a not in AXES]
    if unknown:
        raise SystemExit(f"unknown axes {unknown}: use {', '.join(AXES)}")
    rows = read_log(args.log)
    if not rows:
        raise SystemExit(f"{args.log}: no rows")
    reads = None
    if args.reads:
        reads = read_reads(args.reads)
    print(report(summarize(rows, axes, reads)))
    if args.plot:
        plot(rows, args.plot, reads)
        print(f"plot: {args.plot}")


if __name__ == "__main__":
    main()
