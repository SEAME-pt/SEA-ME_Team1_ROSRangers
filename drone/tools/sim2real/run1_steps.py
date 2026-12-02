#!/usr/bin/env python3
"""Run 1 (PX4 SITL, #244): the sim-to-real sequence in degrees, as JSON.

make sim-sequence (drone/ground/) runs this first. The scenario runs in the
PX4 image, whose build context is drone/ground/, so it cannot import
sequence.py: it reads this file instead, and the sequence stays in one place.

Each step of sequence.steps() becomes its /control/attitude_setpoint values
(ADR-025 C1.1, body FLU), through the drone's Betaflight curve (sequence.py):
  * roll, pitch: angle_deg(). Betaflight's stick + is right side down and
    nose down, the same signs as /control/attitude_setpoint.
  * yaw rate: yaw_rate_dps() with the sign changed. Betaflight's yaw stick +
    turns right (clockwise seen from above); /control/attitude_setpoint's
    yaw_rate + turns left.
Example: "roll +300" -> roll_deg 1.68; "yaw_rate +300" -> yaw_rate_dps -75.

    python3 run1_steps.py logs/sim-sequence/steps.json
"""

import argparse
import json
import pathlib
import sys

import sequence


def step_row(step):
    """One step in degrees, with its stick units for reference."""
    return {
        "name": step.name,
        "seconds": step.seconds,
        "roll_deg": round(sequence.angle_deg(step.roll), 4),
        "pitch_deg": round(sequence.angle_deg(step.pitch), 4),
        # + 0.0 turns the sign change of a 0 (-0.0) back into 0.0
        "yaw_rate_dps": round(-sequence.yaw_rate_dps(step.yaw_rate), 4) + 0.0,
        "units": {"roll": step.roll, "pitch": step.pitch, "yaw_rate": step.yaw_rate},
    }


def steps_document():
    """The whole file: the send rate and every step."""
    return {
        "source": "drone/tools/sim2real/sequence.py (#244)",
        "signs": "ADR-025 C1.1: roll + right side down, pitch + nose down, "
        "yaw_rate + turn left",
        "rate_hz": sequence.RATE_HZ,
        "steps": [step_row(step) for step in sequence.steps()],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=pathlib.Path, help="the JSON file to write")
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(steps_document(), indent=2) + "\n")
    print(
        f"{args.out}: {len(sequence.steps())} steps, {sequence.total_seconds():.1f} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
