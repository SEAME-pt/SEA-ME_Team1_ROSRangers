"""The sim-to-real command sequence (#244): one fixed script for every run.

Each step holds one SETPOINT (mode 1, stick units -1000..1000, Protocol Spec
§3) for a while: level, then a step on one axis, then level again, for roll,
pitch and yaw rate, small and full deflection. The same steps go to PX4 SITL,
Betaflight SITL and the drone, so the runs can be compared step by step.

The values are stick units, not degrees: the mapping from
/control/attitude_setpoint (degrees) to stick units is not decided yet (#244,
2026-11-30). Throttle is not commanded (mask 11, ADR-010 stage 2): it stays at
0 here and with the pilot on the FC.

expected_rc() gives the MSP_SET_RAW_RC channels the ESP sends for a step: the
same setpoint_to_rc() as the gateway's Python twin (sd_protocol, ADR-007).
"""

import pathlib
import sys
from dataclasses import dataclass

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "drone" / "ground" / "src" / "sd_protocol_py"))

from sd_protocol.setpoint import Setpoint, setpoint_to_rc  # noqa: E402

RATE_HZ = 50  # SETPOINT rate, as flight_interface and the ESP (Protocol Spec §7.2)
HOLD_S = 1.0  # how long each step is held
LEVEL_S = 0.5  # level between two steps
START_END_S = 2.0  # level at the start and at the end
AMPLITUDES = (300, 1000)  # small and full deflection, stick units
AXES = ("roll", "pitch", "yaw_rate")


@dataclass(frozen=True)
class Step:
    name: str
    seconds: float
    roll: int = 0
    pitch: int = 0
    yaw_rate: int = 0

    def setpoint(self) -> Setpoint:
        return Setpoint(1, self.roll, self.pitch, self.yaw_rate, 0)


def steps() -> list[Step]:
    """The whole script, in order. Example of one block: roll +300 for 1 s,
    level 0.5 s, roll -300 for 1 s, level 0.5 s."""
    out = [Step("level start", START_END_S)]
    for axis in AXES:
        for amplitude in AMPLITUDES:
            for sign in (1, -1):
                value = sign * amplitude
                out.append(Step(f"{axis} {value:+d}", HOLD_S, **{axis: value}))
                out.append(Step("level", LEVEL_S))
    out.append(Step("level end", START_END_S))
    return out


def total_seconds() -> float:
    return sum(step.seconds for step in steps())


def expected_rc(step: Step) -> list[int]:
    """MSP_SET_RAW_RC channels (AETR + 4 aux) the ESP sends for this step.
    Example: roll +300 -> roll 1650 us, the rest 1500, throttle 1000."""
    return setpoint_to_rc(step.setpoint())
