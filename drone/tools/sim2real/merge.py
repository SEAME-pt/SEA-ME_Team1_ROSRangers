#!/usr/bin/env python3
"""Join a sender log and an MSP_RC log into one run log (#244, run 3).

On the drone two programs run on the ground laptop: the sender (the command
sequence over the link) and `msp_check.py --usb rc --log` (the FC's MSP_RC
over USB). Both stamp with time.monotonic(), one clock on the same machine,
so their logs can be joined on time.

    sends: t_send_s, step, cmd_roll, cmd_pitch, cmd_yaw
    reads: t_read_s, rc_roll, rc_pitch, rc_yaw, rc_throttle
    out:   the run log analyze.py reads (both, one row per send)

Each send gets the **first** reading after it and before the next send:
analyze.py times a step to the first reading that shows it, and a later
reading in the same gap would add up to one send period (#263 review). A
send with no reading in that gap gets none: on the drone that counts the
USB poll rate, not lost frames (report §3). Example: sends at 1.00 and
1.02 s, readings at 1.005 and 1.015 s -> the 1.00 s send gets the 1.005 s
reading.

    python3 drone/tools/sim2real/merge.py sends.csv reads.csv -o run.csv
"""

import argparse
import bisect
import csv

RUN_FIELDS = (
    "t_send_s",
    "step",
    "cmd_roll",
    "cmd_pitch",
    "cmd_yaw",
    "t_read_s",
    "rc_roll",
    "rc_pitch",
    "rc_yaw",
    "rc_throttle",
)
READ_FIELDS = ("t_read_s", "rc_roll", "rc_pitch", "rc_yaw", "rc_throttle")


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def merge(sends, reads):
    """sends, reads: lists of dicts as in the docstring. Returns run-log rows."""
    sends = sorted(sends, key=lambda r: float(r["t_send_s"]))
    reads = sorted(reads, key=lambda r: float(r["t_read_s"]))
    read_times = [float(r["t_read_s"]) for r in reads]
    rows = []
    for i, send in enumerate(sends):
        t_send = float(send["t_send_s"])
        t_next = float("inf")
        if i + 1 < len(sends):
            t_next = float(sends[i + 1]["t_send_s"])
        # Readings at or after this send and before the next one
        first = bisect.bisect_left(read_times, t_send)
        end = bisect.bisect_left(read_times, t_next)
        row = {name: send[name] for name in RUN_FIELDS[:5]}
        if end > first:
            earliest = reads[first]
            for name in READ_FIELDS:
                row[name] = earliest[name]
        else:
            for name in READ_FIELDS:
                row[name] = ""
        rows.append(row)
    return rows


def write_run(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RUN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sends", help="sender log CSV")
    ap.add_argument("reads", help="msp_check.py rc --log CSV")
    ap.add_argument("-o", "--out", required=True, help="run log to write")
    args = ap.parse_args(argv)
    rows = merge(read_csv(args.sends), read_csv(args.reads))
    write_run(args.out, rows)
    with_reading = sum(1 for r in rows if r["t_read_s"])
    print(f"{args.out}: {len(rows)} sends, {with_reading} with a reading")


if __name__ == "__main__":
    main()
