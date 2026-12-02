"""Plays the sim-to-real command sequence in time (#244, run 3).

`ground_link.py` key `p` starts a SequencePlayer. The player only picks the
step for each SETPOINT tick; `ground_link.py` sends it as mode 1 and writes
one row per send to the sends log, which `analyze.py --reads` times against
`msp_check.py --usb rc --log`. Both use time.monotonic(), so the two logs
share one clock.

Neither ever arms: the operator sends the ESP ARM (`a`) first, so run 3
complies with REQ-SAF-023 as written (#265 review).
"""

import csv

import sequence

SENDS_FIELDS = ("t_send_s", "step", "cmd_roll", "cmd_pitch", "cmd_yaw")


class SequencePlayer:
    def __init__(self, steps=None):
        self.steps = steps if steps is not None else sequence.steps()
        self.started_at = None

    def start(self, now: float) -> None:
        self.started_at = now

    def stop(self) -> None:
        self.started_at = None

    @property
    def playing(self) -> bool:
        return self.started_at is not None

    def current(self, now: float):
        """The step active `now`, or None when not playing or past the end.
        Example: steps of 2 s then 1 s, started at 10.0: 11.9 -> the first,
        12.0 -> the second, 13.0 -> None."""
        if self.started_at is None:
            return None
        elapsed = now - self.started_at
        if elapsed < 0:
            return None
        end = 0.0
        for step in self.steps:
            end = end + step.seconds
            if elapsed < end:
                return step
        return None


def sends_row(t_send: float, step) -> dict:
    """One sends-log row: the send's time and the channels the ESP makes of
    the step (expected_rc, AETR). Example: step "roll +300" sent at 5.0 s ->
    {"t_send_s": "5.000000", "step": "roll +300", "cmd_roll": 1650,
    "cmd_pitch": 1500, "cmd_yaw": 1500}."""
    rc = sequence.expected_rc(step)
    return {
        "t_send_s": f"{t_send:.6f}",
        "step": step.name,
        "cmd_roll": rc[0],
        "cmd_pitch": rc[1],
        "cmd_yaw": rc[3],
    }


class SendsLog:
    """The sends log, written row by row and flushed, so a run cut short
    still leaves what was sent."""

    def __init__(self, path):
        self.path = path
        self.file = open(path, "w", newline="")
        self.writer = csv.DictWriter(self.file, fieldnames=SENDS_FIELDS)
        self.writer.writeheader()

    def write(self, t_send: float, step) -> None:
        self.writer.writerow(sends_row(t_send, step))
        self.file.flush()

    def close(self) -> None:
        self.file.close()
