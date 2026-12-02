"""The sim-to-real command sequence (#244): one fixed script for every run.

Each step holds one SETPOINT (mode 1, stick units -1000..1000, Protocol Spec
§3) for a while: level, then a step on one axis, then level again, for roll,
pitch and yaw rate, small and full deflection. The same steps go to PX4 SITL,
Betaflight SITL and the drone, so the runs can be compared step by step.

The values are stick units, not degrees. The mapping to degrees, decided on
#244 on 2026-11-30, is Betaflight's own rate curve: see the section at the
end of this file. Throttle is not commanded (mask 11, ADR-010 stage 2): it stays at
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


# --- Stick units <-> degrees on the drone (#244, decided 2026-11-30) -------
#
# Betaflight 2026.6.2 turns a stick deflection d (-1..1, 1 = 500 us from the
# centre) into a rate with its ACTUAL rate curve (fc/rc.c applyActualRates):
#     rate(d) = center * d + (max - center) * d * |d|      (expo 0)
# and, in ANGLE mode, into an angle target through the same curve
# (flight/pid.c pidLevel):
#     angle(d) = angle_limit * rate(d) / max
# So the mapping is not linear: 300 units (d 0.3) is 1.7 deg, not 4.5 deg.
# The drone's settings: angle_limit 15 (diff_all baseline), the rates at the
# defaults (read in SITL on 2026-11-30: ACTUAL, rc_rate 7 = 70 deg/s centre,
# srate 67 = 670 deg/s max, expo 0, deadband 0).
ANGLE_LIMIT_DEG = 15.0
CENTER_DPS = 70.0
MAX_DPS = 670.0


def deflection(units: int) -> float:
    """Stick units -> Betaflight's deflection, through the ESP's mapping to
    microseconds (setpoint_to_rc: 2 units per us). Example: 300 -> 1650 us
    -> (1650 - 1500) / 500 = 0.3."""
    us = setpoint_to_rc(Setpoint(1, units, 0, 0, 0))[0]
    return (us - 1500) / 500


def rate_dps(d: float) -> float:
    """Betaflight's ACTUAL rate curve with expo 0. Example: d 0.3 ->
    70 * 0.3 + 600 * 0.3 * 0.3 = 21 + 54 = 75 deg/s; d 1 -> 670 deg/s."""
    return CENTER_DPS * d + (MAX_DPS - CENTER_DPS) * d * abs(d)


def angle_deg(units: int) -> float:
    """The ANGLE-mode target for a roll or pitch setpoint. Example: 300 ->
    15 * 75 / 670 = 1.68 deg; 1000 -> 15 deg."""
    return ANGLE_LIMIT_DEG * rate_dps(deflection(units)) / MAX_DPS


def yaw_rate_dps(units: int) -> float:
    """The yaw rate for a yaw-rate setpoint. Example: 300 -> 75 deg/s."""
    return rate_dps(deflection(units))


def deflection_for_rate(rate: float) -> float:
    """The inverse of rate_dps(): solves (max - center) * d^2 + center * d =
    |rate| for d >= 0, then gives it the rate's sign. Example: 45 deg/s ->
    (-70 + sqrt(70^2 + 4 * 600 * 45)) / (2 * 600) = (-70 + 336.0) / 1200
    = 0.2217."""
    a = MAX_DPS - CENTER_DPS
    root = (-CENTER_DPS + (CENTER_DPS**2 + 4 * a * abs(rate)) ** 0.5) / (2 * a)
    if rate < 0:
        return -root
    return root


def units_for_angle(deg: float) -> int:
    """Stick units for an ANGLE-mode target in degrees. Example: 5 deg ->
    rate 5 * 670 / 15 = 223.3 deg/s -> d 0.5545 -> 555 units."""
    return round(1000 * deflection_for_rate(deg * MAX_DPS / ANGLE_LIMIT_DEG))


def units_for_yaw_rate(dps: float) -> int:
    """Stick units for a yaw rate. Example: 45 deg/s (the guard's cap) ->
    d 0.2217 -> 222 units."""
    return round(1000 * deflection_for_rate(dps))
