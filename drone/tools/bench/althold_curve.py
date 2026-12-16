"""Betaflight 2026.6.2 throttle stick -> ALTHOLD climb rate, for pc_hold.py (#236).

With ALTHOLD on, the throttle stick does not drive the motors: it moves the
FC's altitude target. This module repeats Betaflight's arithmetic so the PC
can pick the stick value for a wanted climb rate from the FC's own settings,
instead of hard-coded numbers that go wrong when a setting changes.

Source (Betaflight `e0b7bb01b`):
- the throttle curve: `src/main/fc/rc.c` initRcProcessing (Bezier through
  the hover point thr_mid / thr_hover, shaped by thr_expo, 12-point table)
  and rcLookupThrottle (linear between the points); the stick is first
  mapped from min_check..2000 to 0..1000 (rc.c L728);
- the ALTHOLD band and rate: `src/main/flight/alt_hold_multirotor.c`
  altHoldUpdateTargetAltitude: band = hover - deadband x (hover - 1000) up to
  hover + deadband x (2000 - hover); outside it the target moves at
  climb_rate x 10 cm/s times a factor that grows linearly to 1 at 2000
  (or -1 at 1000); hover is ap_hover_throttle when it is not 0;
- "throttle raised": `src/main/fc/core.c` L842-L855: ALTHOLD only engages
  after the stick has been at or above airmode_start_throttle_percent of
  min_check..2000 once since arming (`core.c` L1166-L1185).

No network, no FC: plain arithmetic, unit-tested.
"""

from __future__ import annotations

import math
import pathlib
import re
from dataclasses import dataclass

PWM_MIN = 1000
PWM_MAX = 2000
LOOKUP_LENGTH = 12  # THROTTLE_LOOKUP_LENGTH, rc.c L160

# Betaflight defaults for settings missing from a `diff all` (a diff lists only
# changed settings). Sources: pg/rx.c L93 (mincheck), L105 (airmode start);
# fc/controlrate_profile.c L46-L65 (thr_*); pg/alt_hold_multirotor.c L37-L38;
# pg/autopilot.c L35-L37.
DEFAULTS = {
    "min_check": 1050,
    "airmode_start_throttle_percent": 25,
    "thr_mid": 50,
    "thr_hover": 50,
    "thr_expo": 0,
    "alt_hold_climb_rate": 50,
    "alt_hold_deadband": 20,
    "ap_hover_throttle": 1275,
    "ap_throttle_min": 1100,
    "ap_throttle_max": 1900,
}


@dataclass(frozen=True)
class FcThrottleSettings:
    min_check: int = 1050
    airmode_start_throttle_percent: int = 25
    thr_mid: int = 50
    thr_hover: int = 30
    thr_expo: int = 80
    alt_hold_climb_rate: int = 5  # dm/s: 5 = 50 cm/s at full stick
    alt_hold_deadband: int = 40  # percent
    ap_hover_throttle: int = 1230
    ap_throttle_min: int = 1100
    ap_throttle_max: int = 1500


# The values approved for the first PC take-off tests (2026-12-15, #236).
APPROVED = FcThrottleSettings()

_SET_LINE = re.compile(r"^set\s+(\w+)\s*=\s*(-?\d+)\s*$")
_SET_WORD_LINE = re.compile(r"^set\s+(\w+)\s*=\s*(\w+)\s*$")
_RATEPROFILE_LINE = re.compile(r"^rateprofile\s+(\d+)\s*$")
_OTHER_PROFILE_LINE = re.compile(r"^(profile|battery_profile)\s+\d+\s*$")
RATE_PROFILE_SETTINGS = ("thr_mid", "thr_hover", "thr_expo")

# A diff that does not name these was cut or comes from another FC: refused.
# All differ from Betaflight's default on this drone, so `diff all` lists them.
# (thr_mid is 50, the default, so a diff never lists it.)
REQUIRED_SETTINGS = (
    "ap_hover_throttle",
    "alt_hold_climb_rate",
    "alt_hold_deadband",
    "thr_hover",
    "thr_expo",
)


@dataclass(frozen=True)
class DiffInfo:
    """What a `diff all` file says, and why it cannot be used (problems)."""

    settings: FcThrottleSettings
    debug_mode: str  # "NONE" when the diff does not set it (Betaflight default)
    problems: tuple[str, ...]


SERIAL_RATE_MIN_HZ = 500  # fc_link.hpp L40-L50: the poll budget at 500


def read_diff(path: pathlib.Path) -> DiffInfo:
    """settings_from_diff plus the checks that make the file trustworthy:
    - it starts with `# version` (a real `diff all`, not a cut file);
    - it has a `rateprofile N` line (the rate profile part is there);
    - it names every REQUIRED_SETTINGS;
    - nothing else changes rcCommand (rc.c L723-L733): no `feature 3D`, and
      vbat_cutoff_percent at 100 (off, battery.c L134), else a low battery
      scales the stick down and a hold becomes a descent;
    - the flight set-up the PC take-off needs: altitude_source
      RANGEFINDER_ONLY (ADR-016 update 2026-12-15) and an override mask with
      throttle (bit 2) and AUX3 (bit 6), as mask 111 has; the team's default
      mask 8 (yaw only) would leave the PC's throttle and HOLD unused;
    - debug_mode AUTOPILOT_ALTITUDE: debug[2] is the FC's altitude target
      (autopilot_multirotor.c L340), the only way to see before lift-off
      that the FC moves it faster than these settings allow;
    - serial_update_rate_hz at least 500: the ESP's MSP poll budget (range,
      debug and status at their rates) fits only then (fc_link.hpp L40-L50:
      at the default 100 only ~52 exchanges a second fit)."""
    text = path.read_text()
    lines = [line.strip() for line in text.splitlines()]
    problems = []
    if not lines or lines[0] != "# version":
        problems.append("does not start with '# version': not a full `diff all`")
    if not any(_RATEPROFILE_LINE.match(line) for line in lines):
        problems.append("no 'rateprofile N' line: the throttle curve is missing")
    named = set()
    debug_mode = "NONE"
    for line in lines:
        match = _SET_WORD_LINE.match(line)
        if match is None:
            continue
        name, value = match.group(1), match.group(2)
        named.add(name)
        if name == "debug_mode":
            debug_mode = value
        if name == "altitude_source" and value != "RANGEFINDER_ONLY":
            problems.append(f"altitude_source = {value}, not RANGEFINDER_ONLY")
        if name == "msp_override_channels_mask" and value.isdigit():
            mask = int(value)
            throttle_bit = (mask // 4) % 2 == 1  # bit 2: 4
            aux3_bit = (mask // 64) % 2 == 1  # bit 6: 64
            if not throttle_bit or not aux3_bit:
                problems.append(
                    f"msp_override_channels_mask = {mask}: needs throttle (4) "
                    "and AUX3 (64), as 111 has"
                )
        if name == "serial_update_rate_hz" and value.isdigit():
            if int(value) < SERIAL_RATE_MIN_HZ:
                problems.append(
                    f"serial_update_rate_hz = {value}: below {SERIAL_RATE_MIN_HZ}, "
                    "the ESP's telemetry polls do not fit (fc_link.hpp L40-L50)"
                )
        if name == "vbat_cutoff_percent" and value.isdigit() and int(value) < 100:
            problems.append(
                f"vbat_cutoff_percent = {value}: a low battery would scale the "
                "throttle stick down (rc.c L731-L733)"
            )
    if "altitude_source" not in named:
        problems.append(
            "does not set altitude_source (default is not RANGEFINDER_ONLY)"
        )
    if "serial_update_rate_hz" not in named:
        problems.append(
            f"does not set serial_update_rate_hz (default 100, needs {SERIAL_RATE_MIN_HZ})"
        )
    if "msp_override_channels_mask" not in named:
        problems.append("does not set msp_override_channels_mask")
    missing = [name for name in REQUIRED_SETTINGS if name not in named]
    if missing:
        problems.append("does not set " + ", ".join(missing))
    if "feature 3D" in lines:
        problems.append("feature 3D is on: the throttle stick works another way")
    if debug_mode != "AUTOPILOT_ALTITUDE":
        problems.append(
            f"debug_mode = {debug_mode}, not AUTOPILOT_ALTITUDE: without the FC "
            "target (debug[2]) nothing checks the settings before lift-off"
        )
    return DiffInfo(settings_from_diff(path), debug_mode, tuple(problems))


def settings_from_diff(path: pathlib.Path) -> FcThrottleSettings:
    """The settings in a `diff all` file; a missing one is Betaflight's default.

    `thr_*` live in rate profiles: only the profile in use counts. `diff all`
    lists every profile, then ends with "rateprofile N" to restore the one in
    use, so the last `rateprofile N` line names it (0 if there is none)."""
    lines = [line.strip() for line in path.read_text().splitlines()]
    in_use = "0"
    for line in lines:
        match = _RATEPROFILE_LINE.match(line)
        if match is not None:
            in_use = match.group(1)
    found: dict[str, int] = {}
    section = None  # the rate profile the lines below belong to, if any
    for line in lines:
        match = _RATEPROFILE_LINE.match(line)
        if match is not None:
            section = match.group(1)
            continue
        if _OTHER_PROFILE_LINE.match(line) or line.startswith("# "):
            # another profile or a new block: not inside a rate profile any more
            if not line.startswith("# rateprofile"):
                section = None
            continue
        match = _SET_LINE.match(line)
        if match is None:
            continue
        name, value = match.group(1), int(match.group(2))
        if name not in DEFAULTS:
            continue
        if name in RATE_PROFILE_SETTINGS and section != in_use:
            continue
        found[name] = value
    values = {name: found.get(name, default) for name, default in DEFAULTS.items()}
    return FcThrottleSettings(**values)


def _bezier(x: float, p0x, p1x, p2x, p0y, p1y, p2y) -> float:
    """rc.c quadraticBezier: solve Bezier_x(t) = x for t, return Bezier_y(t).

    Python computes in double, Betaflight in float: a table value that falls
    right on .5 can round the other way. A float32 C build of rc.c gave the
    same tables for the approved and the earlier settings, and 1 value off by
    1 us in 4851 other curves (thr_mid 45, thr_hover 20, thr_expo 100)."""
    # Kept as in rc.c. With the control points initRcProcessing passes (x at
    # 0, mid / 2, mid and mid, (1 + mid) / 2, 1) a is always 0, so only the
    # linear solve below runs; the quadratic branch never does, here or there.
    a = p0x - 2.0 * p1x + p2x
    b = 2.0 * p1x - 2.0 * p0x
    c = p0x - x
    t = 0.0
    if abs(a) < 1e-6:
        if abs(b) > 1e-6:
            t = -c / b
    else:
        disc = b * b - 4.0 * a * c
        if disc >= 0.0:
            root = math.sqrt(disc)
            t1 = (-b + root) / (2.0 * a)
            t2 = (-b - root) / (2.0 * a)
            if 0.0 <= t1 <= 1.0:
                t = t1
            else:
                t = t2
    t = min(max(t, 0.0), 1.0)
    return (1.0 - t) * (1.0 - t) * p0y + 2.0 * (1.0 - t) * t * p1y + t * t * p2y


def lookup_table(s: FcThrottleSettings) -> list[int]:
    """The 12 points of Betaflight's throttle curve (rc.c initRcProcessing)."""
    mid = s.thr_mid / 100.0
    expo = s.thr_expo / 100.0
    hover = s.thr_hover / 100.0
    cp1x = mid * 0.5
    cp1y = hover * 0.5 * (1.0 + expo)
    cp2x = (1.0 + mid) * 0.5
    cp2y = 1.0 + (hover - 1.0) * 0.5 * (1.0 + expo)
    table = []
    for i in range(LOOKUP_LENGTH):
        x = i / (LOOKUP_LENGTH - 1)
        if x <= mid:
            y = _bezier(x, 0.0, cp1x, mid, 0.0, cp1y, hover)
        else:
            y = _bezier(x, mid, cp2x, 1.0, hover, cp2y, 1.0)
        # lrintf rounds half to even, like Python's round()
        table.append(round(PWM_MIN + y * (PWM_MAX - PWM_MIN)))
    return table


def _scale_range_int(
    x: int, src_from: int, src_to: int, dst_from: int, dst_to: int
) -> int:
    """common/maths.c scaleRange: integer, C division truncates toward 0."""
    num = (dst_to - dst_from) * (x - src_from)
    den = src_to - src_from
    quotient = abs(num) // abs(den)
    if (num < 0) != (den < 0):
        quotient = -quotient
    return quotient + dst_from


def rc_command(stick_us: int, s: FcThrottleSettings) -> int:
    """rcCommand[THROTTLE] for a throttle stick value (rc.c L728-L735).

    Worked example with min_check 1050, thr_mid 50, thr_hover 30, thr_expo 80:
    stick 1500 -> (1500 - 1050) x 1000 / 950 = 473 on 0..1000 -> between
    points 5 and 6 of the curve -> 1297."""
    stick = min(max(stick_us, s.min_check), PWM_MAX)
    tmp = (stick - s.min_check) * PWM_MIN // (PWM_MAX - s.min_check)
    table = lookup_table(s)
    steps = LOOKUP_LENGTH - 1
    scaled = tmp * steps
    idx = scaled // (PWM_MAX - PWM_MIN)
    rem = scaled % (PWM_MAX - PWM_MIN)
    if idx >= steps:
        return table[steps]
    return _scale_range_int(rem, 0, PWM_MAX - PWM_MIN, table[idx], table[idx + 1])


def hover_pwm(s: FcThrottleSettings) -> int:
    """autopilotGetEffectiveHoverThrottlePwm with a set ap_hover_throttle.
    0 means "capture at engagement", which this tool does not support."""
    if s.ap_hover_throttle == 0:
        raise ValueError("ap_hover_throttle = 0 (capture) is not supported here")
    return s.ap_hover_throttle


def band(s: FcThrottleSettings) -> tuple[float, float]:
    """ALTHOLD rest band in rcCommand units (no target change inside it).
    Example: hover 1230, deadband 40 %: 1230 - 0.4 x 230 = 1138 up to
    1230 + 0.4 x 770 = 1538."""
    hover = hover_pwm(s)
    deadband = s.alt_hold_deadband / 100.0
    low = hover - deadband * (hover - PWM_MIN)
    high = hover + deadband * (PWM_MAX - hover)
    return low, high


def max_rate_cms(s: FcThrottleSettings) -> float:
    """alt_hold_climb_rate is in dm/s: 5 means 50 cm/s (alt_hold_multirotor.c)."""
    return s.alt_hold_climb_rate * 10.0


def target_rate_cms(stick_us: int, s: FcThrottleSettings) -> float:
    """How fast the FC moves its altitude target for this stick (cm/s).
    0 inside the band and when the stick is "low" (below min_check)."""
    if s.alt_hold_deadband == 0 or stick_us < s.min_check:
        return 0.0
    rc = rc_command(stick_us, s)
    low, high = band(s)
    if rc < low:
        factor = (rc - PWM_MIN) / (low - PWM_MIN) - 1.0
    elif rc > high:
        factor = (rc - high) / (PWM_MAX - high)
    else:
        factor = 0.0
    return factor * max_rate_cms(s)


def stick_for_rate(rate_cms: float, s: FcThrottleSettings) -> int:
    """The stick value (us) whose target rate is closest to rate_cms without
    going faster: climbs never exceed the asked rate, descents never exceed
    it either. Raises ValueError if no stick gives a rate in that direction."""
    best = None
    for stick in range(s.min_check, PWM_MAX + 1):
        rate = target_rate_cms(stick, s)
        same_direction = (rate > 0) == (rate_cms > 0) and rate != 0
        if not same_direction or abs(rate) > abs(rate_cms):
            continue
        if best is None or abs(rate) > abs(target_rate_cms(best, s)):
            best = stick
    if best is None:
        raise ValueError(f"no stick gives {rate_cms} cm/s with these settings")
    return best


def raised_threshold_us(s: FcThrottleSettings) -> int:
    """Lowest stick at which Betaflight counts the throttle as raised
    (core.c calculateThrottlePercent >= airmode_start_throttle_percent).
    Example: 1050 + 25 % of 950 = 1287.5, so 1288 us."""
    span = PWM_MAX - s.min_check
    for stick in range(s.min_check, PWM_MAX + 1):
        percent = (stick - s.min_check) * 100 // span
        if percent >= s.airmode_start_throttle_percent:
            return stick
    return PWM_MAX


def in_band(stick_us: int, s: FcThrottleSettings) -> bool:
    """The stick holds the height: inside the band and not "low"."""
    return stick_us >= s.min_check and target_rate_cms(stick_us, s) == 0.0
