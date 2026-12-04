"""Sim-to-real run 2 (#244): the command sequence into Betaflight 2026.6.2 SITL.

The ESP's side of the drone, in SITL: every 20 ms the test sends the
sequence's MSP_SET_RAW_RC (drone/tools/sim2real/sequence.py, the same values
the gateway sends for each SETPOINT) and reads MSP_RC back, as the drone run
will over the FC's USB. The pilot's radio holds the takeover switch on, so
MSP Override (mask 11, override.cli) applies roll, pitch and yaw.

Each run writes its log as CSV to $SIM2REAL_OUT (default results/sim2real/,
git-ignored), for drone/tools/sim2real/analyze.py. The test itself checks
that every step reaches the FC within 100 ms and that throttle stays the
pilot's.
"""

import csv
import os
import struct
import sys
import time
from pathlib import Path

from test_msp_override import (
    OVERRIDE,
    THROTTLE,
    codec,
    radio,  # noqa: F401  (the module's pilot radio fixture)
    request,
    switch,
)

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "drone" / "tools" / "sim2real"))
import analyze  # noqa: E402
import sequence  # noqa: E402

# 5 ticks. The override value reaches the channels only when the next frame
# of the main receiver (here the test's Radio thread, ~50 Hz) is processed,
# so the latency is mostly that wait plus the MSP_RC readback (#263 review)
MAX_LATENCY_S = 0.1
# The pilot's throttle during the run: not the 1000 us the ESP sends for
# throttle 0, so a leak through the mask would show
PILOT_THROTTLE = 1100
FIELDS = [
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
]


def read_rc_aetr(link):
    """MSP_RC in the raw AETR order (Betaflight sends roll, pitch, yaw,
    throttle first: swap yaw and throttle back)."""
    payload = request(link, codec.MSP_RC)
    values = struct.unpack(f"<{len(payload) // 2}H", payload)
    return list(values[:2] + values[3:4] + values[2:3] + values[4:])


def run_sequence(link):
    """Sends every step at RATE_HZ, reads MSP_RC after each send. Returns
    the log rows (dicts with FIELDS)."""
    rows = []
    period = 1.0 / sequence.RATE_HZ
    next_tick = time.monotonic()
    for step in sequence.steps():
        rc = sequence.expected_rc(step)
        for _ in range(round(step.seconds * sequence.RATE_HZ)):
            t_send = time.monotonic()
            request(link, codec.MSP_SET_RAW_RC, codec.encode_rc(rc))
            got = read_rc_aetr(link)
            t_read = time.monotonic()
            rows.append(
                {
                    "t_send_s": f"{t_send:.6f}",
                    "step": step.name,
                    "cmd_roll": rc[0],
                    "cmd_pitch": rc[1],
                    "cmd_yaw": rc[3],
                    "t_read_s": f"{t_read:.6f}",
                    "rc_roll": got[0],
                    "rc_pitch": got[1],
                    "rc_yaw": got[3],
                    "rc_throttle": got[2],
                }
            )
            next_tick += period
            time.sleep(max(0.0, next_tick - time.monotonic()))
    return rows


def write_log(rows) -> Path:
    out_dir = Path(os.environ.get("SIM2REAL_OUT", REPO / "results" / "sim2real"))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"bf_sitl_{time.strftime('%Y-%m-%d_%H%M%S')}.csv"
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def wait_for_pilot_throttle(link, timeout_s=2.0):
    """The radio sends at 50 Hz: wait until the FC shows its new throttle,
    sending neutral RC meanwhile, so the run starts from a settled state."""
    neutral = sequence.expected_rc(sequence.steps()[0])
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        request(link, codec.MSP_SET_RAW_RC, codec.encode_rc(neutral))
        if read_rc_aetr(link)[2] == PILOT_THROTTLE:
            return True
        time.sleep(0.02)
    return False


def test_the_sequence_reaches_the_fc_step_by_step(msp, radio):  # noqa: F811
    pilot_throttle = radio.channels[THROTTLE]
    radio.channels[THROTTLE] = PILOT_THROTTLE
    switch(radio, True)  # takeover switch on: MSP Override applies
    assert radio.channels[OVERRIDE] == 2000
    try:
        assert wait_for_pilot_throttle(msp), "the radio's throttle never reached SITL"
        rows = run_sequence(msp)
    finally:
        switch(radio, False)
        radio.channels[THROTTLE] = pilot_throttle
    path = write_log(rows)
    summary = analyze.summarize(analyze.read_log(path))
    print(f"log: {path}\n{analyze.report(summary)}")

    # Steps that send what the FC already shows are left out (#263 review)
    never = [r.step for r in summary.steps if r.changed and r.latency_s is None]
    assert not never, f"steps that never reached the FC: {never}"
    assert max(summary.latencies_s) <= MAX_LATENCY_S, analyze.report(summary)
    assert summary.missing_readings == 0
    # Mask 11: throttle is never the ESP's, it stays the pilot's
    throttles = {int(row["rc_throttle"]) for row in rows}
    assert throttles == {PILOT_THROTTLE}, throttles
