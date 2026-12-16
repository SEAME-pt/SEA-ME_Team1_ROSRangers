#!/usr/bin/env python3
"""PC take-off and hold through the ESP gateway (#236): bench ground program.

With SD at ground control (radio LED off) the PC flies: `t` turns Betaflight
ALTHOLD + POS HOLD on (SETPOINT.flags HOLD) on the ground, waits for the FC to
report ALTHOLD, climbs to the target height at 20 cm/s, holds it for --hold-s
seconds (default 60) with the throttle stick at centre, then lands at 20 cm/s.
The climb and land sticks come from the FC's `diff all` (--fc-diff, required,
checked and confirmed with "yes" at start). With SD at the pilot (LED on) only
the radio flies. SA (the arm switch) always stays on the radio.

    a        ARM_CONTROL_REQUEST with --mask (operator action only, REQ-SAF-023)
    t [M]    take off to M metres (default 1.0, max 1.5); only from the ground
             (idle) and refused unless the FC is armed by SA, the override is
             active (SD at ground control), the MTF-02P reads 5 cm or less, the
             FC altitude is within 5 cm of 0, and the battery is above
             --min-battery, and refused unless the PC saw the FC disarmed
             before this arm with nothing since then that could be a flight
             (the pre-flight latch). No ALTHOLD within 1 s: cancelled (LANDED)
    h        hold: throttle centre, HOLD on (the FC target stops moving; it can
             be up to 50 cm from the drone), no automatic landing
    l        land: descend at 20 cm/s until the MTF-02P reads 2 cm or less
             for 1 s (or still on the ground for 2 s), then LANDED: the land
             stick with HOLD on until the pilot disarms with SA
    k        stop sending SETPOINT: the ESP's link failsafe starts after
             250 ms; with HOLD on it holds until the pilot takes over
    q        BYE, then quit

While the FC is armed, or its armed state is not known for sure, the PC
never sends throttle low by itself (decision of 2026-12-16, ADR-010): every
"on the ground" ends in LANDED (the land stick, HOLD on: ALTHOLD keeps its
target sinking and its throttle falling), which only a disarm with SA ends.
The only throttle low while armed is the wait on the floor before the first
take-off of an arm whose disarm the PC saw (the pre-flight latch). Starting,
and after a new session, it holds (throttle centre, HOLD on) until fresh
telemetry shows where the drone is: a new `a` never cuts the throttle.

Live page: http://127.0.0.1:8080 (only on this PC). Every 0.1 s a CSV row goes
to results/pc_hold_<date>_<time>.csv, and every message to the .log next to it.

Safety: props off on the bench first, drone lifted by hand, FC not on USB.
Two people, a finger on SA (Safety Rules #15, #18). The radio always wins.
This program never sends ARM by itself.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import pathlib
import select
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import althold_curve  # noqa: E402
import ground_link  # noqa: E402  (also puts sd_protocol_py on sys.path)
from ground_link import (  # noqa: E402
    STATE_STALE_S,
    GroundLink,
    Handshake,
    Stdin,
    connect,
    load_psk,
    needs_new_session,
)

from sd_protocol.frame import MsgType  # noqa: E402
from sd_protocol.messages import (  # noqa: E402
    AGE_UNKNOWN,
    ARMED_UNKNOWN,
    EspState,
    FcHealth,
    FcTelemetry,
    State,
    decode_fc_health,
    decode_fc_telemetry,
    decode_state,
    encode_u8_payload,
)
from sd_protocol.setpoint import (  # noqa: E402
    SETPOINT_FLAG_HOLD,
    Setpoint,
    encode_setpoint,
)

FC_TELEMETRY_TYPE = MsgType.FC_TELEMETRY

# FC_TELEMETRY.modes bits (contract §3)
MODE_BITS = {
    "ARMED": 0,
    "ANGLE": 1,
    "ALTHOLD": 2,
    "POSHOLD": 3,
    "OVERRIDE": 4,
    "FAILSAFE": 5,
}

# ---------- Throttle stick values (ADR-010, update 2026-12-09) ----------
# With HOLD on, Betaflight 2026.6.2 reads the throttle stick as a climb rate:
# the stick goes through the throttle curve and becomes rcCommand; inside a
# rest band around ap_hover_throttle the FC holds its altitude target, outside
# it the target moves at up to alt_hold_climb_rate. althold_curve.py repeats
# that arithmetic (sources there). The sticks are not fixed numbers: they come
# from the FC's own `diff all` (--fc-diff), so a changed setting changes the
# stick, never the speed. Worked example with the values approved for the first
# tests (2026-12-15: ap_hover_throttle 1230, alt_hold_climb_rate 5,
# alt_hold_deadband 40, thr_mid 50, thr_hover 30, thr_expo 80): band rcCommand
# 1138..1538; climb at 20 cm/s = stick 1881 (rcCommand 1722, +19.9 cm/s);
# descent at 20 cm/s = stick 1130 (rcCommand 1083, -19.9 cm/s); stick 1500 =
# rcCommand 1297, inside the band.
#
# What "hold" (stick 1500) does: it stops MOVING the FC's altitude target; it
# does not set the target to the current height. Betaflight moves the target
# only while it is less than 1 s x alt_hold_climb_rate from the drone
# (alt_hold_multirotor.c L145): 50 cm with climb rate 5. So after a climb the
# target can be up to 50 cm above the drone, and the drone goes on to it.
THROTTLE_CENTRE_US = 1500  # inside the band: the FC target stops moving
THROTTLE_LOW_US = 1000
CLIMB_RATE_WANTED_CMS = 20  # never faster (althold_curve.stick_for_rate)
LAND_RATE_WANTED_CMS = 20
FC_CONFIG_DIR = ground_link.REPO / "drone" / "config" / "betaflight" / "2026.6.2"
# The approved envelope (2026-12-15): with climb rate 5 dm/s the FC target can
# never move faster than 50 cm/s nor lead the drone by more than 50 cm, and
# ALTHOLD's throttle never passes 1500. A diff above these is refused.
MAX_CLIMB_RATE_DMS = 5
MAX_AP_THROTTLE_MAX = 1500

TARGET_DEFAULT_M = 1.0
TARGET_MAX_M = 1.5
TARGET_MIN_M = 0.3
# range_cm below this is "no reading": -1 is the ESP's "never received" or a
# negative MSP 58 value (the MTF-02P out of range), and a Betaflight built
# without USE_RANGEFINDER answers MSP_SONAR_ALTITUDE with 0.
RANGE_MIN_VALID_CM = 1
REACHED_MARGIN_CM = 5  # range_cm >= target - 5 cm: reached, hold
TELEMETRY_LOSS_S = 0.5  # no FC_TELEMETRY message for this long: stop climbing
# The MTF-02P drops a reading now and then: on 2026-12-14 it gave 685 empty
# rows, all while the drone was held by hand at 5-20 cm (CHANGELOG.md). A gap
# shorter than this is ridden through (the FC target is frozen meanwhile).
NO_READING_GRACE_S = 0.3

# How the MTF-02P reads near the floor (bench table 2026-12-14, seame_min1,
# CHANGELOG.md): real 0/2/5/8/10/15/20 cm -> MTF 1/1/2/2/4-5/10/14 cm. So the
# thresholds below, in MTF cm, are higher in real cm: GROUND_MAX_CM 5 is about
# 10 cm real, LAND_DONE_CM 2 up to 8 cm real, LAND_GROUND_MAX_CM 4 about 10 cm.
#
# On the ground: the MTF-02P reads at most GROUND_MAX_CM. Take-off also needs
# the FC altitude near 0: Betaflight takes the first rangefinder sample after
# arming as its zero (position_estimator.c L472-L474, L719), so an FC altitude
# far from 0 on the ground means it does not track the MTF.
GROUND_MAX_CM = 5
GROUND_ALT_MAX_CM = 5
# Ground or air: one decision, taken only on evidence (HoldPilot._track_ground)
# and used by idle, hold, the SD hand-back, the engage, the landing's end and
# a new session. Each telemetry message counts once.
# - Air: armed, and AIR_READINGS readings in a row above GROUND_MAX_CM over
#   at least IDLE_AIRBORNE_S, above AIRBORNE_CM (a hysteresis: a 6-10 cm
#   reading on the floor never makes it "air"). A gap neither ends nor
#   completes it. The PC's own climb makes it "air" at lift-off.
# - Ground: disarmed; or armed with every reading at 1..GROUND_MAX_CM for
#   HOLD_TO_IDLE_S (a "floor run"), where the reading before the run was at
#   most LAND_DROPOUT_DESCEND_CM (the drone came down; a jump from 1 m to
#   3 cm is a false reading, not the ground). With no decision yet (start, a
#   new session) the reading before must also be at most that, if there is
#   one, and the FC altitude within GROUND_ALT_MAX_CM of 0. A gap neither
#   starts nor ends a floor run; the run can end its time in a gap.
# - Without evidence the last decision stays.
# Idle from hold, and from the hand-back, also needs the floor run now
# (HOLD_TO_IDLE_S of 1..GROUND_MAX_CM readings): one floor reading is not
# enough, and readings that swap between 4 and 7 cm never flip it.
IDLE_AIRBORNE_S = 0.3
AIR_READINGS = 3
AIRBORNE_CM = 10
# In hold near the floor (every reading at most AIRBORNE_CM) for this long: a
# notice that the PC holds there (it may be on a floor it cannot confirm)
NEAR_FLOOR_NOTICE_S = 3.0
# A landing ends (LANDED; before 2026-12-16 throttle low) only once the FC's own altitude
# target, debug[2] with AUTOPILOT_ALTITUDE (autopilot_multirotor.c L340), is
# at or below this. Betaflight moves the target only while it is within 1 s
# x climb rate (50 cm) of the FC altitude (alt_hold_multirotor.c L145-L147),
# so on the floor (FC altitude about 0, its zero at arming) the land stick
# takes it below 5 cm. With a false low reading in the air (RANGEFINDER_ONLY:
# the FC believes it too) the target stays up only if it was 50 cm or more
# above the false altitude (e.g. at 1 m: it stays about 100, the landing goes
# on and ALT_GAP_MARGIN_CM raises the alarm); a false 2 cm at 40 cm lets the land
# stick bring the target down within (40 - 5) / 19.93 = 1.8 s, and this gate
# does not catch it (how often the MTF-02P reads falsely low: not measured).
LAND_TARGET_MAX_CM = 5
# The FC's target (debug[2]) and its altitude (debug[3], the same
# getAltitudeCmControl() the target window uses, autopilot_multirotor.c L297
# and L340-L341) are never more than 1 s x climb rate apart while ALTHOLD
# runs: the target moves only inside that window (alt_hold_multirotor.c
# L145-L147), 50 cm with the approved climb rate 5. Further apart by this
# margin, for ALT_GAP_S over 2 messages or more, the FC's altitude jumped (a
# false reading, which RANGEFINDER_ONLY takes as the altitude) or the drone
# fell: the FC drives the throttle on a wrong error (up to ap_throttle_max),
# the PC cannot fix that, so a red alarm asks the pilot to take over.
ALT_GAP_MARGIN_CM = 10
# The FC target confirms a floor run only if this ALTHOLD (no break seen, no
# jump of the target) held it above LAND_DROPOUT_DESCEND_CM at some point and
# it came down from there: the stick brought it down (a landing). ALTHOLD that
# engages takes the current FC altitude as its target (altHoldReset,
# alt_hold_multirotor.c L65-L69), and with RANGEFINDER_ONLY that altitude is
# the reading itself, true or false (no outlier gate, position_estimator.c
# L476-L484): a target captured at a false 12 or 2 cm at 1 m starts low and
# proves nothing (round 10 R1). A centred stick freezes the target, so it
# never comes down by itself. A target seen above 20 cm counts only from
# this long after the ALTHOLD bit was first seen: debug[] is polled every
# 100 ms (kDebugPeriodMs, fc_link.hpp L38) and keeps the last ALTHOLD's
# values while ALTHOLD is off (debug.h L29), so a message just after the bit
# can still carry the old target.
ALTHOLD_BEFORE_RUN_S = 0.2
# descend_s adds at most this per loop step (the ESP's 250 ms link failsafe)
DESCEND_STEP_MAX_S = 0.25
ALT_GAP_S = 0.3

# ALTHOLD engage (Betaflight core.c L1166-L1185): armed, HOLD on (AUX3), an
# accelerometer, an altitude available and the throttle raised once (stick at
# or above 1288 us with min_check 1050, althold_curve.raised_threshold_us).
# The PC sends HOLD on with the stick at centre and waits for the ALTHOLD bit
# in FC_TELEMETRY.modes (MSP_STATUS reports the flight mode in force, polled 5
# times a second by the ESP). No bit within ENGAGE_TIMEOUT_S: cancelled.
ENGAGE_TIMEOUT_S = 1.0
AUX3_HOLD_MIN_US = 1700  # FC rc[6] from this up: HOLD reached the FC (aux 1700-2100)

# Climb. Any of these ends the climb.
# Lift-off: the reading rose LIFTOFF_CM above the reading at the start of the
# climb. Before that, no progress check: the motors spin up and ALTHOLD's
# I-term builds. No lift-off within LIFTOFF_TIMEOUT_S: the climb is given up
# and the PC lands (it is still on the ground).
LIFTOFF_CM = 10
LIFTOFF_TIMEOUT_S = 6.0
# After lift-off the climb ends when the drone reads target - 5 cm, or (with
# debug_mode AUTOPILOT_ALTITUDE) when the FC target, debug[2]
# (autopilot_multirotor.c L340), reaches the goal; at the latest after twice
# the time the target needs from the lift-off height (climb_time_s).
CLIMB_TIME_MIN_S = 1.0
# After lift-off the height must rise by PROGRESS_MIN_CM every
# PROGRESS_WINDOW_S: a frozen or stuck rangefinder never lets the climb go on.
# At 20 cm/s, 1.5 s is 30 cm, so 3 cm is far below a real climb.
PROGRESS_MIN_CM = 3
PROGRESS_WINDOW_S = 1.5
# Above target + OVERSHOOT_CM (range_cm or alt_cm) the PC brings the FC target
# down with the land stick until the drone reads the target again.
OVERSHOOT_CM = 20
# Speed guard: faster than this up or down (range_cm over SPEED_WINDOW_S) is
# more than the approved settings can ask (50 cm/s at full stick): the FC does
# not have the settings in --fc-diff. The PC stops moving the target and asks
# the pilot to take over. Example: the approved diff with the FC still on its
# committed settings (climb rate 30 and hover 1300) makes the climb stick give
# 101 cm/s (with only climb rate 30 left: 119.5 cm/s).
SPEED_LIMIT_CMS = 60
SPEED_WINDOW_S = 0.5
# With debug_mode AUTOPILOT_ALTITUDE the FC's own target, debug[2], shows a
# mismatch before the drone moves: while climbing or landing it must move at
# the asked 20 cm/s; faster than TARGET_RATE_LIMIT_CMS means other settings.
TARGET_RATE_LIMIT_CMS = 40
# A mismatch needs this many telemetry messages in a row over a limit (see
# also SpeedMeter: one wrong reading does not show as a speed at all).
FAST_MESSAGES = 2
# At the engage (AUTOPILOT_ALTITUDE): ALTHOLD puts the FC target at the
# current altitude (alt_hold_multirotor.c L65-L69) and stick 1500 leaves it
# there, so debug[2] and debug[3] must be within this of MSP_ALTITUDE.
ENGAGE_DEBUG_CM = 15
# A floor run this long (after a descent) is the ground; a hold on the
# ground goes to LANDED (idle only after a sure disarm), whoever flies.
HOLD_TO_IDLE_S = 1.0
# The SpeedMeter skips a value equal to the newest sample (the ESP copies the
# last polled value into each message), but the ESP polls the rangefinder and
# debug[] every 100 ms (kRangePeriodMs and kDebugPeriodMs, fc_link.hpp L34,
# L38; most overdue first, fc_link.cpp L116-L130): the same value after this
# long is two polls, a drone (or target) that really stands still.
REPEAT_IS_NEW_S = 0.2

# Hold after the take-off, then land by itself (`h` cancels the landing).
HOLD_DEFAULT_S = 60.0
LAND_RETRY_S = 0.5  # the automatic landing was refused: try again after this
HOVER_SETTLE_S = 3.0  # hover samples start this long after the climb ended

# Landing. Done when the MTF-02P reads LAND_DONE_CM or less for LAND_DONE_S.
LAND_DONE_CM = 2
LAND_DONE_S = 1.0
# Below this (last good reading) a gap in the readings does not stop the
# descent: hovering blind next to the floor is worse than touching down.
LAND_DROPOUT_DESCEND_CM = 20
# Same budget rule as the climb, from the height at `l`.
LAND_TIMEOUT_MIN_S = 4.0
# Ground check, in case the drone rests on the floor reading a bit more than
# LAND_DONE_CM (tilted on its legs): at or below LAND_GROUND_MAX_CM, a height
# that has not fallen by LAND_FALL_MIN_CM for LAND_STILL_S with |vario| <=
# LAND_VARIO_STILL_CMS is the ground. Betaflight reports vario with a 10 cm/s
# deadband (position.c L138-L139: reported = true - 10 above 10, else 0), so
# a reported 5 means a true 15 cm/s, and 0 means at most 10 cm/s.
LAND_GROUND_MAX_CM = 4
LAND_FALL_MIN_CM = 2
LAND_STILL_S = 2.0
LAND_VARIO_STILL_CMS = 5
BF_VARIO_DEADBAND_CMS = 10
# 4S LiPo (Safety Rules glossary): 3.5 V per cell at rest, 4 x 3.5 = 14.0 V.
MIN_BATTERY_V = 14.0
FC_RC_THROTTLE = 3  # index of the throttle in MSP_RC (roll, pitch, yaw, throttle)
FC_RC_AUX3 = 6
SD_GROUND_MAX_US = 1300  # rc[7] below this: SD at ground control (LED off)
SA_ARM_MIN_US = 1700  # rc[4] from this up: SA in the ARM position

GROUND = "ground"  # HoldPilot.where
AIR = "air"

SETTLE = "settle"  # just started or a new session: airborne unknown, holding
IDLE = "idle"
ENGAGE = "engage"
TAKEOFF = "takeoff"
HOLD = "hold"
LAND = "land"
STOPPED = "stopped"
# Armed, on the ground as far as the PC can tell: the land stick with HOLD on
# until a disarm is seen for sure (disarmed_known). Never throttle low.
LANDED = "landed"

RESULTS_DIR = ground_link.REPO / "results"


@dataclass(frozen=True)
class Command:
    """What one SETPOINT carries: SETPOINT.mode, throttle in us, HOLD flag."""

    mode: int
    throttle_us: int
    hold: bool

    @property
    def throttle(self) -> int:
        """SETPOINT.throttle: 0..1000 is 1000..2000 us."""
        return self.throttle_us - THROTTLE_LOW_US

    @property
    def flags(self) -> int:
        if self.hold:
            return SETPOINT_FLAG_HOLD
        return 0


NEUTRAL = Command(mode=0, throttle_us=THROTTLE_LOW_US, hold=False)
HOLD_CENTRE = Command(mode=1, throttle_us=THROTTLE_CENTRE_US, hold=True)
# Disarmed for sure (disarmed_known): FC_HEALTH younger than this, with
# armed 0 from an MSP_STATUS younger than STATUS_FRESH_MS. The FC_TELEMETRY
# modes bit alone is never enough: it reads 0 ("not armed") whenever the ESP
# has no fresh MSP_STATUS (fc_link.cpp L511-L514, kept up to 10 s,
# kMaxValueAgeMs fc_link.hpp L83). FC_HEALTH comes at 5 Hz (main.cpp
# kFcHealthPeriodMs 200) and says armed only from a status under 500 ms
# (main.cpp fc_health, kOtaStatusMaxAgeMs).
HEALTH_FRESH_S = 1.0
STATUS_FRESH_MS = 500
# The pre-flight latch trusts the rc[] and range values inside FC_TELEMETRY
# only while the oldest value is at most this old (FC_TELEMETRY.max_age_ms).
# The ESP copies the last polled value into every message for up to 10 s
# (kMaxValueAgeMs, fc_link.hpp L83), and at serial_update_rate_hz 100 the
# polls can starve while the status stays fresh (fc_link.hpp L46-L49). The
# values are polled at 10 Hz, the status and the analog at 5 Hz
# (fc_link.hpp L22-L37):
# the bench logs of 2026-12-10 (results/pc_hold_2026-12-10_*.csv, 3406
# rows) never passed 208 ms.
VALUES_FRESH_MS = 300
# k and q while armed or not known: the ESP's link failsafe then holds
# (1500 us + AUX3 2000, link.cpp L225-L228) until SA if the last command had
# HOLD, or sends throttle low and stops (link.cpp L230-L245, L570) if it was
# throttle low; asked twice within this time
STOP_REPEAT_S = 3.0
LANDED_REPEAT_S = 5.0  # the LANDED line in the terminal, again every 5 s


@dataclass(frozen=True)
class Sticks:
    """The climb and descent commands for one set of FC settings."""

    settings: althold_curve.FcThrottleSettings
    climb: Command
    descend: Command
    climb_rate_cms: float
    land_rate_cms: float  # positive: how fast the target falls
    debug_mode: str = "NONE"

    def describe(self) -> str:
        low, high = althold_curve.band(self.settings)
        s = self.settings
        return (
            f"hover {s.ap_hover_throttle}, climb rate {s.alt_hold_climb_rate} dm/s, "
            f"deadband {s.alt_hold_deadband} %, throttle max {s.ap_throttle_max}, "
            f"thr_mid {s.thr_mid}, thr_hover {s.thr_hover}, thr_expo {s.thr_expo}, "
            f"debug_mode {self.debug_mode}; band rcCommand {low:.0f}..{high:.0f}; "
            f"climb stick {self.climb.throttle_us} us = +{self.climb_rate_cms:.1f} "
            f"cm/s, land stick {self.descend.throttle_us} us = "
            f"-{self.land_rate_cms:.1f} cm/s"
        )


def make_sticks(
    settings: althold_curve.FcThrottleSettings, debug_mode: str = "NONE"
) -> Sticks:
    """The sticks for these settings. ValueError if the settings are outside
    the approved envelope, or the centre stick would not hold (outside the
    band) or would not engage ALTHOLD (below "raised")."""
    if settings.alt_hold_climb_rate > MAX_CLIMB_RATE_DMS:
        raise ValueError(
            f"alt_hold_climb_rate {settings.alt_hold_climb_rate} is above the "
            f"approved {MAX_CLIMB_RATE_DMS}: write the approved settings first"
        )
    if settings.ap_throttle_max > MAX_AP_THROTTLE_MAX:
        raise ValueError(
            f"ap_throttle_max {settings.ap_throttle_max} is above the approved "
            f"{MAX_AP_THROTTLE_MAX}: write the approved settings first"
        )
    if not althold_curve.in_band(THROTTLE_CENTRE_US, settings):
        raise ValueError(
            f"stick {THROTTLE_CENTRE_US} us is outside the ALTHOLD band with "
            "these settings: the hold would climb or sink"
        )
    if THROTTLE_CENTRE_US < althold_curve.raised_threshold_us(settings):
        raise ValueError(
            f"stick {THROTTLE_CENTRE_US} us is below the throttle-raised "
            "threshold: ALTHOLD would never engage"
        )
    climb_us = althold_curve.stick_for_rate(CLIMB_RATE_WANTED_CMS, settings)
    land_us = althold_curve.stick_for_rate(-LAND_RATE_WANTED_CMS, settings)
    return Sticks(
        settings=settings,
        climb=Command(mode=1, throttle_us=climb_us, hold=True),
        descend=Command(mode=1, throttle_us=land_us, hold=True),
        climb_rate_cms=althold_curve.target_rate_cms(climb_us, settings),
        land_rate_cms=-althold_curve.target_rate_cms(land_us, settings),
        debug_mode=debug_mode,
    )


APPROVED_STICKS = make_sticks(althold_curve.APPROVED)


def newest_diff(folder: pathlib.Path) -> pathlib.Path | None:
    """The newest `diff_all_<date>_<time>.txt` (not a `_before` one): the
    names sort by date and time. Only named as a hint when --fc-diff is
    missing; the operator always gives the file."""
    found = sorted(
        p for p in folder.glob("diff_all_*.txt") if not p.stem.endswith("_before")
    )
    if not found:
        return None
    return found[-1]


@dataclass
class Inputs:
    """The latest messages from the ESP and how old they are (s)."""

    tele: FcTelemetry | None = None
    tele_age_s: float = 1e9
    state: State | None = None
    state_age_s: float = 1e9
    health: FcHealth | None = None
    health_age_s: float = 1e9


def mode_on(tele, name: str) -> bool:
    bit = MODE_BITS[name]
    return (tele.modes >> bit) & 1 == 1


# Owner decision 2026-12-10 (#236): on a lost link the ESP holds the drone
# where it is until the pilot takes over (SD to pilot), and the pilot lands.
TAKEOVER_TEXT = "LINK LOST - PILOT TAKES OVER: SD to pilot (LED on), then land"
# ALTHOLD went off in the air: the FC flies on the stick alone (ANGLE). Stick
# 1500 is then rcCommand 1297: (1297 - 1000) / 1000 = 0.297, x throttle_limit
# 60 % = 0.178, x the thrust_linear 30 compensation (pid.c L523-L528:
# 1 - 0.3 x (1 - 0.178) = 0.753) = 0.134 of full throttle (mixer.c L756),
# against ALTHOLD's hover (1230 - 1050) / 950 = 0.189, which replaces the
# throttle after that step (mixer.c L803): the drone sinks.
ALTHOLD_LOST_TEXT = (
    "NO ALTHOLD IN THE AIR - PC CANNOT HOLD, DRONE WILL SINK: "
    "SD to pilot (LED on) NOW, then land"
)
SPEED_TEXT = (
    "TOO FAST - THE FC DOES NOT HAVE THE --fc-diff SETTINGS: "
    "SD to pilot (LED on) NOW, then land; restart with the right diff"
)
# The FC's target and altitude too far apart (ALT_GAP_MARGIN_CM)
ALT_GAP_TEXT = (
    "FC ALTITUDE WRONG - TARGET FAR FROM THE FC ALTITUDE (false rangefinder "
    "reading or a fall): SD to pilot (LED on) NOW, then land; do not disarm in "
    "the air"
)
# While the pilot flies (SD at the pilot) the PC only holds and waits
LANDED_TEXT = (
    "LANDED (PC): if you SEE it on the floor, disarm with SA now; if it is in "
    "the air, SD to pilot"
)
LANDED_LINE = (
    "LANDED: land stick, HOLD on (never throttle low while armed); "
    "if you SEE it on the floor, disarm with SA now; if it is in the air, "
    "SD to pilot"
)
PILOT_NOTICE = (
    "SD AT THE PILOT: the radio flies; the PC holds and waits (SD back: hold here)"
)
# The same, when the pilot interrupted a PC flight: SD back lands it later
PILOT_NOTICE_LAND = (
    "SD AT THE PILOT: the radio flies; the PC holds and waits (SD back: hold "
    "here, then land by itself; h: no landing)"
)
# Holding near the floor without a confirmed floor (a run that came from
# above LAND_DROPOUT_DESCEND_CM through a gap, or a steady 6-10 cm floor)
NEAR_FLOOR_NOTICE = (
    "HOLDING NEAR THE FLOOR, FLOOR NOT CONFIRMED: if it is on the floor, "
    "disarm with SA"
)
# The same mismatch once the drone is idle on the ground: nothing to take over
MISMATCH_NOTICE = (
    "SETTINGS MISMATCH SEEN IN THE AIR: t and l refused; quit and restart "
    "with the --fc-diff of the FC's settings now"
)
ALT_GAP_NOTICE = (
    "WRONG FC ALTITUDE SEEN IN THE AIR: t and l refused; check the rangefinder, "
    "then quit and restart"
)


def link_is_ok(inp: Inputs) -> bool:
    """Fresh FC_TELEMETRY and the ESP not in LINK_FAILSAFE."""
    if not telemetry_fresh(inp):
        return False
    if inp.state is not None and inp.state.esp_state == EspState.LINK_FAILSAFE:
        return False
    return True


def telemetry_fresh(inp: Inputs) -> bool:
    """An FC_TELEMETRY message arrived within TELEMETRY_LOSS_S.

    FC_TELEMETRY.max_age_ms does not gate the flight checks: it is the age of
    the OLDEST value in the message, so a slow or missing value the logic
    does not need (the 5 Hz status or current) would block or stop a climb.
    Throttle low and the pre-flight latch do use it (values_fresh). The values the logic needs
    carry their own "not received": range_cm is -1 or 0 (no reading) and
    modes is 0 (not armed, no override). A rangefinder that freezes while the
    messages keep coming is caught by the climb's progress check
    (PROGRESS_MIN_CM in PROGRESS_WINDOW_S)."""
    if inp.tele is None:
        return False
    return inp.tele_age_s < TELEMETRY_LOSS_S


def health_fresh(inp: Inputs) -> bool:
    """An FC_HEALTH arrived within HEALTH_FRESH_S and knows the armed state."""
    if inp.health is None or inp.health_age_s >= HEALTH_FRESH_S:
        return False
    return inp.health.armed != ARMED_UNKNOWN


def disarmed_known(inp: Inputs) -> bool:
    """The FC is disarmed for sure: fresh FC_TELEMETRY without the ARMED bit
    and a fresh FC_HEALTH with armed 0 from an MSP_STATUS younger than
    STATUS_FRESH_MS. Anything else is "armed or not known", and then the PC
    never sends throttle low by itself (see HEALTH_FRESH_S)."""
    if not telemetry_fresh(inp) or mode_on(inp.tele, "ARMED"):
        return False
    if not health_fresh(inp):
        return False
    return inp.health.armed == 0 and inp.health.status_age_ms < STATUS_FRESH_MS


def values_fresh(inp: Inputs) -> bool:
    """Fresh FC_TELEMETRY whose oldest value is at most VALUES_FRESH_MS old
    (AGE_UNKNOWN: a value never received)."""
    if not telemetry_fresh(inp):
        return False
    if inp.tele.max_age_ms == AGE_UNKNOWN:
        return False
    return inp.tele.max_age_ms <= VALUES_FRESH_MS


def has_reading(inp: Inputs) -> bool:
    return inp.tele is not None and inp.tele.range_cm >= RANGE_MIN_VALID_CM


def flight_refusals(inp: Inputs, need_range: bool = True) -> list[str]:
    """Why the PC may not climb now (checked at `t` and during the climb)."""
    if not telemetry_fresh(inp):
        return ["no fresh FC_TELEMETRY"]
    out = []
    # STATE comes twice a second: fresh within ground_link's 1 s
    state_fresh = inp.state is not None and inp.state_age_s < STATE_STALE_S
    if not state_fresh or inp.state.esp_state != EspState.STREAMING:
        out.append("ESP not STREAMING (type a first)")
    if not mode_on(inp.tele, "ARMED"):
        out.append("FC not armed (SA)")
    if not mode_on(inp.tele, "OVERRIDE"):
        out.append("override not active (SD to ground control, LED off)")
    if mode_on(inp.tele, "FAILSAFE"):
        out.append("FC in failsafe")
    if need_range and not has_reading(inp):
        out.append("no rangefinder reading")
    return out


def takeoff_refusals(inp: Inputs, min_battery_v: float) -> list[str]:
    """flight_refusals plus the battery and the ground checks. The battery is
    checked only at `t`: under load the voltage sags, and a sag must not stop
    a climb midway."""
    out = flight_refusals(inp)
    if inp.state is None:
        out.append("no STATE: battery unknown")
    else:
        volts = inp.state.vbat / 100
        if volts < min_battery_v:
            out.append(f"battery {volts:.2f} V below {min_battery_v:.2f} V")
    if telemetry_fresh(inp):
        reading = inp.tele.range_cm
        if reading > GROUND_MAX_CM:
            out.append(
                f"not on the ground (range {reading} cm > {GROUND_MAX_CM} cm): "
                "take-off only from the ground"
            )
        elif abs(inp.tele.alt_cm) > GROUND_ALT_MAX_CM:
            out.append(
                f"FC altitude {inp.tele.alt_cm} cm on the ground (range "
                f"{reading} cm): the FC does not track the MTF-02P; disarm and "
                "arm again on the ground"
            )
        if mode_on(inp.tele, "ALTHOLD"):
            # The bit is read 5 times a second: right after a landing it can
            # still be on, and then the engage check would pass on old news.
            out.append("the FC still reports ALTHOLD: wait a second and try again")
    return out


def parse_target(words: list[str]) -> float:
    """`t [M]`: target in metres, TARGET_MIN_M..TARGET_MAX_M."""
    if len(words) < 2:
        return TARGET_DEFAULT_M
    target = float(words[1])
    if target < TARGET_MIN_M or target > TARGET_MAX_M:
        raise ValueError(f"target must be {TARGET_MIN_M}..{TARGET_MAX_M} m")
    return target


def climb_time_s(target_cm: float, start_cm: float, rate_cms: float) -> float:
    """How long the FC target needs from start_cm to the goal.
    Example: target 100 cm from 11 cm at 19.9 cm/s: 89 / 19.9 = 4.5 s."""
    needed_s = (target_cm - max(start_cm, 0)) / rate_cms
    return max(CLIMB_TIME_MIN_S, needed_s)


def land_timeout_s(height_cm: float, rate_cms: float) -> float:
    """Twice the time the FC target needs to come down from the height at
    `l`, at least LAND_TIMEOUT_MIN_S. Example at 19.93 cm/s: 100 / 19.93 =
    5.02 s, x 2 = 10.04 s."""
    needed_s = height_cm / rate_cms
    return max(LAND_TIMEOUT_MIN_S, needed_s * 2)


def on_the_ground(inp: Inputs) -> bool | None:
    """True: surely on the ground; False: maybe airborne; None: unknown.
    A disarmed FC has its motors stopped; an armed one counts as on the
    ground only with a reading at or below GROUND_MAX_CM. The ARMED bit off
    is "disarmed" only with a sure disarm (disarmed_known): the bit also
    reads 0 when the ESP has no fresh MSP_STATUS or after an FC reboot
    (fc_link.cpp L511-L514), so otherwise it is unknown."""
    if not telemetry_fresh(inp):
        return None
    if not mode_on(inp.tele, "ARMED"):
        if disarmed_known(inp):
            return True
        return None
    reading = inp.tele.range_cm
    if RANGE_MIN_VALID_CM <= reading <= GROUND_MAX_CM:
        return True
    return False


def autopilot_debug_problem(tele, settings) -> str | None:
    """None when debug[] looks like debug_mode AUTOPILOT_ALTITUDE written in
    this ALTHOLD, else why not. Betaflight writes debug[] only in the
    debug_mode set on the FC (debug.h L29) and only while ALTHOLD runs, and
    never clears it, so the ESP can report the last flight's values
    (autopilot_multirotor.c L338-L341):
    - debug[0] newThrottle, clamped to ap_throttle_min..max (L333);
    - debug[1] the tilt factor x 100, 1 / max(cos tilt, 0.5): 100..200;
    - debug[2] the target: ALTHOLD puts it at the current altitude
      (alt_hold_multirotor.c L65-L69, getAltitudeCmControl) and stick 1500
      leaves it there; debug[3] that altitude. Both within ENGAGE_DEBUG_CM of
      MSP_ALTITUDE. Example after a landing: debug[2] -30 with the drone at
      0 cm is the old target."""
    throttle, tilt, target, altitude = tele.debug
    if not settings.ap_throttle_min <= throttle <= settings.ap_throttle_max:
        return f"debug[0] = {throttle}, not an ALTHOLD throttle"
    if not 100 <= tilt <= 200:
        return f"debug[1] = {tilt}, not a tilt factor x 100"
    for name, value in (("debug[2]", target), ("debug[3]", altitude)):
        if abs(value - tele.alt_cm) > ENGAGE_DEBUG_CM:
            return f"{name} = {value} cm, FC altitude {tele.alt_cm} cm (old values)"
    return None


def range_value(tele) -> int | None:
    """range_cm, or None (no reading)."""
    if tele.range_cm < RANGE_MIN_VALID_CM:
        return None
    return tele.range_cm


def fc_target_value(tele) -> int:
    """debug[2]: the FC's altitude target in cm with debug_mode
    AUTOPILOT_ALTITUDE (autopilot_multirotor.c L340)."""
    return tele.debug[2]


class SpeedMeter:
    """How fast a telemetry value changes: by default range_cm (the drone's
    vertical speed), or debug[2] (the FC target). The change over the last
    SPEED_WINDOW_S of telemetry messages; each message counts once (the loop
    runs at 50 Hz, telemetry comes at 10 Hz). A gap (None) starts it over.

    One wrong reading must not show as a speed. The ESP copies the last
    polled value into every FC_TELEMETRY (fc_link.cpp L534-L540), so one
    reading can come in two messages: a value equal to the newest sample adds
    no sample, unless REPEAT_IS_NEW_S passed (a value that stands still is
    added again, so the old samples leave the window and the old speed does
    not stay: with one sample per 0.2 s the speed becomes unknown, None). `grew` says whether the
    last add() added a sample. Each end of the window is then the median of
    3 samples.
    Worked example, samples (s, cm): (0.0, 100) (0.1, 102) (0.2, 140)
    (0.3, 106) (0.4, 108) (0.5, 110). Old end: median(100, 102, 140) = 102
    at 0.1 s; new end: median(106, 108, 110) = 108 at 0.4 s; speed
    (108 - 102) / 0.3 = 20 cm/s. Without the medians: (110 - 100) / 0.5 = 20,
    but with 140 as the newest sample it would read (140 - 100) / 0.2."""

    def __init__(self, value=range_value) -> None:
        self.value = value
        self.samples = collections.deque()  # (arrival time, value)
        self.grew = False

    def add(self, inp: Inputs, now: float) -> None:
        self.grew = False
        tele = inp.tele
        if tele is None:
            return
        value = self.value(tele)
        if value is None:
            self.samples.clear()
            return
        arrived = now - inp.tele_age_s
        if self.samples and self.samples[-1][1] == value:
            if arrived - self.samples[-1][0] < REPEAT_IS_NEW_S:
                return  # the same reading again: no new information
        if self.samples and arrived <= self.samples[-1][0]:
            return  # the same message again (the loop runs at 50 Hz)
        self.samples.append((arrived, value))
        self.grew = True
        while (
            self.samples and self.samples[-1][0] - self.samples[0][0] > SPEED_WINDOW_S
        ):
            self.samples.popleft()

    def speed_cms(self) -> float | None:
        """cm/s (up is positive), None with fewer than 5 samples or less
        than 0.4 s of them."""
        if len(self.samples) < 5:
            return None
        if self.samples[-1][0] - self.samples[0][0] < SPEED_WINDOW_S * 0.8:
            return None
        old_t, old_cm = _middle_of_three(list(self.samples)[:3])
        new_t, new_cm = _middle_of_three(list(self.samples)[-3:])
        return (new_cm - old_cm) / (new_t - old_t)


def _middle_of_three(samples) -> tuple[float, float]:
    """The middle sample's time and the median value of 3 (time, value)."""
    values = sorted(value for _, value in samples)
    return samples[1][0], values[1]


class HoverLog:
    """Means of the motors and of debug[0] while the drone holds after a
    take-off, one sample per telemetry message, only with ALTHOLD and the
    override on, off the ground, and HOVER_SETTLE_S after the climb.

    With debug_mode AUTOPILOT_ALTITUDE, debug[0] is the ALTHOLD throttle in
    us (autopilot_multirotor.c L338, newThrottle): 1000 + (P + I + D + F +
    hover - 1000) x the tilt factor, clamped to ap_throttle_min..max
    (L320-L333). A
    mean taken level and away from the clamp is close to the hover throttle
    for ap_hover_throttle; samples at the clamp are counted and shown."""

    def __init__(self) -> None:
        self.count = 0
        self.motor_sum = 0.0
        self.debug0_sum = 0.0
        self.at_limit = 0
        self.last = None

    def add(self, tele, settings: althold_curve.FcThrottleSettings) -> None:
        if tele is self.last:
            return
        self.last = tele
        self.count += 1
        self.motor_sum += sum(tele.motor) / len(tele.motor)
        self.debug0_sum += tele.debug[0]
        low = settings.ap_throttle_min + 5
        high = settings.ap_throttle_max - 5
        if tele.debug[0] <= low or tele.debug[0] >= high:
            self.at_limit += 1

    def summary(self, debug_mode: str) -> str | None:
        if self.count == 0:
            return None
        motor = self.motor_sum / self.count
        text = f"hold summary: {self.count} samples, mean motor {motor:.0f}"
        if debug_mode != "AUTOPILOT_ALTITUDE":
            return text + f" (debug_mode {debug_mode}: no hover throttle)"
        debug0 = self.debug0_sum / self.count
        share = 100 * self.at_limit / self.count
        return (
            text + f", mean ALTHOLD throttle {debug0:.0f} us "
            f"({share:.0f} % of samples at the ap_throttle_min/max limit)"
        )


class HoldPilot:
    """The take-off / hold / land state machine, without sockets (testable).

    settle   start or new session, airborne unknown: HOLD on, throttle
             centre; LANDED on a floor run of HOLD_TO_IDLE_S (idle only
             after a sure disarm)
    idle     neutral (mode 0: throttle low, HOLD off) only when disarmed
             for sure or with the pre-flight latch (_neutral_allowed); armed
             without it: LANDED on the floor; known to be in the air: hold. While the pilot flies (override
             off) also on any reading above GROUND_MAX_CM or none: the FC
             ignores these sticks, and SD flipped to the PC must get a hold
    engage   on the ground after `t`: HOLD on, throttle centre, until the FC
             reports ALTHOLD with this ALTHOLD's debug[] (then takeoff) or
             ENGAGE_TIMEOUT_S (then LANDED)
    takeoff  HOLD on, the climb stick until the drone reads target - 5 cm (or
             after lift-off the FC target, debug[2], is at the goal), then hold
    hold     HOLD on, throttle centre; after a take-off it brings an
             overshoot back down and lands by itself after hold_s (`h`
             cancels that); idle once disarmed for sure, LANDED once known
             to be on the ground with a floor run of HOLD_TO_IDLE_S now,
             whoever flies
    land     HOLD on, the land stick until range_cm <= 2 cm for 1 s (or the
             ground check), once the drone came down (_came_down), then
             LANDED
    landed   HOLD on, the land stick (or throttle centre with ALTHOLD off
             after a possible flight) until a sure disarm (SA); t, h, l are
             refused. While armed or not known the PC never sends throttle
             low except in idle with the pre-flight latch (2026-12-16)
    stopped  nothing is sent (`k`)

    Ground or air (`where`, _track_ground) is decided only on evidence: see
    the comment at IDLE_AIRBORNE_S. Without evidence the last decision stays.

    No fresh FC_TELEMETRY, a failed check or a climb/landing limit while the
    PC moves the target goes to hold (throttle centre): never move the target
    blind, never throttle low in the air. The end of a landing, an engage
    that fails on the ground, and the cases above lead to LANDED; only a
    sure disarm leads to idle.

    Three alarms, only while the PC flies (armed, override on): ALTHOLD lost
    in the air (cleared when ALTHOLD comes back), a settings mismatch (the
    drone or the FC target moved faster than the --fc-diff settings allow,
    FAST_MESSAGES messages in a row), and a wrong FC altitude (its target and
    altitude further apart than ALT_GAP_MARGIN_CM allows). The last two stay
    until the program is restarted and refuse `t` and `l`; in idle they are
    a notice, not an alarm.
    """

    def __init__(
        self,
        min_battery_v: float = MIN_BATTERY_V,
        sticks: Sticks | None = None,
        hold_s: float = HOLD_DEFAULT_S,
    ) -> None:
        if sticks is None:
            sticks = APPROVED_STICKS
        self.sticks = sticks
        self.climb_cmd = sticks.climb
        self.descend_cmd = sticks.descend
        self.hold_s = hold_s
        self.phase = SETTLE
        self.target_cm = round(TARGET_DEFAULT_M * 100)
        self.min_battery_v = min_battery_v
        self.started = 0.0
        self.timeout_s = 0.0
        self.ref_cm = 0  # last height that showed progress (climb) or a fall (land)
        self.ref_t = 0.0
        self.start_cm = 0  # reading when the climb started
        self.lifted = False
        self.after_takeoff = False  # hold that follows a take-off
        self.reached_t = 0.0
        self.correcting = False  # bringing an overshoot down
        self.land_at = None  # automatic landing time after a take-off
        self.land_refused_said = False
        self.low_since = None  # landing: since when the reading is <= LAND_DONE_CM
        self.no_reading_since = None
        self.last_valid_cm = None
        # Ground or air (_track_ground): GROUND, AIR, or None (not known yet)
        self.where = None
        self.air_since = None  # since when the readings say "air"
        self.floor_since = None  # since when every reading is 1..5 cm
        self.floor_ok = False  # that floor run came down (see AIRBORNE_CM)
        self.floor_from = None  # the reading before that floor run
        self.air_count = 0  # readings in a row above the air threshold
        self.reading_before = None  # the valid reading before the newest one
        self.tracked_tele = None  # the last message _track_ground counted
        self.near_floor_since = None  # hold: every reading <= AIRBORNE_CM
        self.land_from_cm = 0  # landing: the height it starts from (plan)
        self.descend_s = 0.0  # landing: how long the land stick was sent
        self.sent_cmd = None  # the command of the last step
        self.floor_here_since = None  # floor readings since the hold began
        self.air_last = None  # (arrival, value) of the last reading counted
        self.prev_valid_cm = None  # the valid reading before last_valid_cm
        self.tracked_valid = None
        self.last_now = 0.0
        self.where_change = None  # the last ground/air change, for the log
        self.hold_sent_since = 0.0  # since when every command has HOLD on
        self.sent_hold = False
        self.althold_alarm = False
        self.mismatch = None  # the mismatch line, once seen; only a restart clears it
        self.mismatch_text = None  # its alarm: SPEED_TEXT or ALT_GAP_TEXT
        self.alt_gap_since = None  # since when debug[2] and debug[3] are apart
        self.alt_gap_tele = None  # the last such message
        self.alt_gap_messages = 0
        self.alt_gap_checked = False  # this step ran _alt_gap_check (step())
        # Since when fresh telemetry shows ALTHOLD on without a break (arrival)
        self.althold_on_since = None
        self.althold_last = None  # (arrival, debug[2]) of the last ALTHOLD message
        self.target_was_high = False  # this ALTHOLD held a target above 20 cm
        # (floor_since, debug[2]): the last trusted FC target of a floor run
        self.run_target = None
        self.speed = SpeedMeter()
        self.fc_target = SpeedMeter(fc_target_value)
        # Override seen at the last fresh armed message: True the PC flies,
        # False the pilot, None not seen yet (_watch_pilot)
        self.pc_had_it = None
        self.land_on_handback = False  # a PC flight the pilot interrupted
        self.fast_messages = 0
        self.correction_off = False  # the overshoot correction gave up
        self.correct_until = 0.0
        self.hover = HoverLog()
        # The pre-flight latch: set only by a disarm seen for sure, cleared by
        # anything since that could be a flight (_update_arm). While it is
        # set, idle may send throttle low; nothing else ever does while armed
        self.preflight_ok = False
        # Since the last sure disarm the drone may have flown: ALTHOLD seen on,
        # the pilot's throttle raised (FC rc >= raised threshold, core.c
        # L847-L849), or "air". LANDED then sends the centre stick when
        # ALTHOLD is off (raw 1297, a sink), not the land stick (raw 1083,
        # about a cut in the air)
        self.may_fly = False
        self.landed_cmd = None  # the last LANDED command (for stale steps)
        self.landed_said = 0.0  # when the LANDED line was last logged
        self.stop_asked = None  # (key, time) of a k or q asked once

    @property
    def alarm(self) -> str | None:
        """The alarm the page shows: LANDED, then the mismatch (it never
        clears)."""
        if self.phase == LANDED:
            return LANDED_TEXT
        if self.phase == IDLE or self.pc_had_it is False:
            return None  # on the ground, or the pilot already flies: notices
        if self.mismatch is not None:
            return self.mismatch_text
        if self.althold_alarm:
            return ALTHOLD_LOST_TEXT
        return None

    @property
    def notice(self) -> str | None:
        """On the ground a mismatch needs a restart, not the pilot; while the
        pilot flies the page says that the PC waits."""
        pilot = self.pc_had_it is False
        if self.mismatch is not None:
            if self.phase != IDLE and not pilot:
                return None  # the red alarm says it; no floor notice under it
            if self.mismatch_text == ALT_GAP_TEXT:
                return ALT_GAP_NOTICE
            return MISMATCH_NOTICE
        if pilot and self.phase != IDLE:
            if self.land_on_handback:
                return PILOT_NOTICE_LAND
            return PILOT_NOTICE
        if self.phase in (HOLD, SETTLE) and self.near_floor_since is not None:
            if self.last_now - self.near_floor_since >= NEAR_FLOOR_NOTICE_S:
                return NEAR_FLOOR_NOTICE
        return None

    # ---- operator commands ----

    def takeoff(self, target_m: float, inp: Inputs, now: float) -> str:
        if self.phase == STOPPED:
            return "t refused: sending is stopped (k); quit and start again"
        if self.mismatch is not None:
            return "t refused: " + self.mismatch_text
        if self.phase == LANDED:
            return "t refused: LANDED, disarm with SA first"
        if self.phase != IDLE:
            return f"t refused: take-off only from the ground, idle (now {self.phase})"
        if not self.preflight_ok:
            return (
                "t refused: arm history unknown or the drone may have flown "
                "since the arm; disarm with SA and arm again"
            )
        refusals = takeoff_refusals(inp, self.min_battery_v)
        if refusals:
            return "t refused: " + "; ".join(refusals)
        self.target_cm = round(target_m * 100)
        self.preflight_ok = False  # a flight begins: no throttle low until SA
        self.phase = ENGAGE
        self.started = now
        self.land_at = None
        self.after_takeoff = False
        self.correcting = False
        return (
            f"take-off to {target_m:.2f} m: engaging ALTHOLD (HOLD on, throttle "
            f"{THROTTLE_CENTRE_US} us), waiting up to {ENGAGE_TIMEOUT_S:.1f} s "
            "for the FC"
        )

    def _summary_line(self) -> str | None:
        summary = self.hover.summary(self.sticks.debug_mode)
        self.hover = HoverLog()
        return summary

    def hold_here(self, inp: Inputs) -> str:
        if self.phase == STOPPED:
            return "h refused: sending is stopped (k)"
        if self.phase == LANDED:
            return "h refused: LANDED, disarm with SA first"
        said = (
            "hold: FC target frozen (throttle centre, HOLD on); it can be up to "
            f"{self.sticks.settings.alt_hold_climb_rate * 10} cm from the drone; "
            "no automatic landing"
        )
        if self.phase == IDLE:
            # Idle is on the ground: HOLD there engages ALTHOLD on the floor
            # and spins the motors up to hover (idle holds by itself in the air)
            return "h refused: idle on the ground (t takes off)"
        summary = self._summary_line()
        self._hold_state()
        self.land_on_handback = False  # h: no landing, also after SD comes back
        if summary is not None:
            said = summary + "\n" + said
        return said

    def land(self, inp: Inputs, now: float) -> str:
        if self.phase == LANDED:
            return "l refused: LANDED already (land stick, HOLD on); disarm with SA"
        if self.phase not in (ENGAGE, TAKEOFF, HOLD, SETTLE):
            return f"l refused: nothing to land ({self.phase})"
        if self.mismatch is not None:
            # The FC's settings are not the diff's (the land stick could fall
            # fast), or its altitude is wrong (the target means nothing)
            return "l refused: " + self.mismatch_text
        if not telemetry_fresh(inp) or not has_reading(inp):
            return "l refused: no rangefinder reading to land on (use SA / SD)"
        if not mode_on(inp.tele, "OVERRIDE"):
            return "l refused: the pilot flies (SD at the pilot); SD back first"
        if self.where == AIR and on_the_ground(inp):
            # "Air" reading the floor: a false reading at height looks the
            # same, and the land stick would take the FC (which believes the
            # reading) down from there (challenger round 9 F2)
            return (
                f"l refused: it reads {inp.tele.range_cm} cm but the PC cannot "
                "confirm the floor: if you SEE it on the floor, disarm with SA; "
                "otherwise SD to pilot and land"
            )
        if self._althold_lost(inp) and self.where != GROUND:
            # The land stick without ALTHOLD is a low raw throttle in the air:
            # only on "ground", never on "air" reading the floor or not known
            # yet (round 9 E2: a false 15, 3, 3 run let it through)
            if on_the_ground(inp):
                # It reads the floor ("air" was refused above): the hold
                # turns ALTHOLD on within 1 s
                return (
                    "l refused: ALTHOLD not on yet (the hold turns it on); "
                    "l again once it is"
                )
            return "l refused: " + ALTHOLD_LOST_TEXT
        summary = self._summary_line()
        self.phase = LAND
        self.started = now
        self.land_at = None
        self.after_takeoff = False
        self.correcting = False
        self.low_since = None
        # The height to come down from: the reading, or, in a floor run that
        # is not confirmed (it came from higher up through a gap, or jumped
        # down), the reading before that run
        self.land_from_cm = inp.tele.range_cm
        unconfirmed = self.floor_since is not None and not self.floor_ok
        if unconfirmed and self.floor_from is not None:
            self.land_from_cm = max(self.land_from_cm, self.floor_from)
        self.timeout_s = land_timeout_s(self.land_from_cm, self.sticks.land_rate_cms)
        self.descend_s = 0.0
        self.ref_cm = inp.tele.range_cm
        self.ref_t = now
        said = (
            f"landing to {LAND_DONE_CM} cm at {self.sticks.land_rate_cms:.1f} cm/s "
            f"(throttle {self.descend_cmd.throttle_us} us)"
        )
        if summary is not None:
            said = summary + "\n" + said
        return said

    def stop_needs_repeat(self, key: str, inp: Inputs, now: float) -> str | None:
        """k and q while the FC is armed or not known: the ESP's link
        failsafe then holds (1500 us + AUX3 2000) until SA if the last
        command had HOLD, also on the floor (STOP_REPEAT_S). The first one only warns; the same key again within
        STOP_REPEAT_S goes. None: go."""
        if disarmed_known(inp):
            self.stop_asked = None
            return None
        asked = self.stop_asked
        if asked is not None and asked[0] == key and now - asked[1] <= STOP_REPEAT_S:
            self.stop_asked = None
            return None
        self.stop_asked = (key, now)
        if self.sent_cmd is not None and self.sent_cmd.hold:
            then = "the ESP will send 1500 us + HOLD (its hold failsafe) until SA"
        else:
            then = "the ESP will send throttle low, then stop"
        return (
            f"{key} not done: the FC is armed (or not known); {then}. "
            f"{key} again within {STOP_REPEAT_S:.0f} s to do it"
        )

    def stop(self) -> str:
        self.phase = STOPPED
        return (
            "SETPOINT stopped: the ESP's link failsafe starts in 250 ms; with HOLD "
            "it holds until the pilot takes over (SD to pilot)"
        )

    def on_new_session(self, last: Inputs) -> str | None:
        """A new session. `last` is what the old session saw last. In the air
        (or unknown) the pilot holds, never idle: the operator's next `a`
        must not cut the throttle (review of #236). A settings mismatch stays."""
        if self.phase == STOPPED:
            return None
        self.land_at = None
        self.after_takeoff = False
        self.correcting = False
        self.speed = SpeedMeter()
        self.fc_target = SpeedMeter(fc_target_value)
        self._reset_tracking()
        # The pilot may have flown while the link was down: only a sure
        # disarm sets the latch again
        self.preflight_ok = False
        if self.phase == LANDED:
            return "new session: still LANDED (land stick, HOLD on) until SA"
        flying = self.phase in (TAKEOFF, HOLD, LAND)
        # Idle only when the tracker and the old session's last message agree
        last_ground = on_the_ground(last)
        ground = last_ground and self.where != AIR
        if not flying and ground:
            self._idle_state()
            return (
                "new session, on the ground: idle; throttle low only after a "
                "sure disarm (else LANDED); type a to ARM again"
            )
        if flying or self.where == AIR or last_ground is False:
            self._hold_state()
        else:
            # The old evidence is from before the gap: the pilot may have
            # flown meanwhile. Unknown until new telemetry decides
            self.phase = SETTLE
            self.where = None
        return "new session, maybe airborne: holding (throttle centre, HOLD on); type a"

    # ---- the loop ----

    def step(self, inp: Inputs, now: float) -> tuple[Command | None, str | None]:
        """The command to send now (None: send nothing) and a line to log."""
        if self.phase == LAND and self.sent_cmd == self.descend_cmd:
            # The land stick was sent; at most the ESP's link failsafe per step
            # (ADR-004, 250 ms): a stalled loop or a failed send is not descent
            self.descend_s += min(now - self.last_now, DESCEND_STEP_MAX_S)
        self.last_now = now
        where_was = self.where
        self.alt_gap_checked = False
        cmd, line = self._step(inp, now)
        if cmd == NEUTRAL and not self._neutral_allowed(inp):
            # Defence in depth: no path may cut the throttle while armed or
            # not known (decision of 2026-12-16); a future edit that does is
            # caught here
            cmd, landed = self._landed(inp, now, "BUG: throttle low blocked")
            line = landed if line is None else line + "\n" + landed
        if not self.alt_gap_checked:
            # The altitude check did not run (idle, engage, the pilot flies,
            # ALTHOLD off): "0.3 s over 2 messages" means in a row of checks
            self.alt_gap_since = None
            self.alt_gap_messages = 0
        if self.where != where_was:
            # For the log only (take_where_change), not the step's line
            self.where_change = f"ground/air: {where_was} -> {self.where}"
        hold = cmd is not None and cmd.hold
        if hold and not self.sent_hold:
            self.hold_sent_since = now  # HOLD on from now: ALTHOLD can follow
        self.sent_hold = hold
        self.sent_cmd = cmd
        return cmd, line

    def take_where_change(self) -> str | None:
        """The ground/air change since the last call, once."""
        change = self.where_change
        self.where_change = None
        return change

    def _step(self, inp: Inputs, now: float):
        if self.phase == STOPPED:
            return None, None
        self._track(inp, now)
        self._update_arm(inp)
        if disarmed_known(inp) and self.phase != IDLE:
            self._idle_state()
            return NEUTRAL, "disarmed: idle (neutral)"
        handover = self._watch_pilot(inp, now)
        if handover is not None:
            # Before the LANDED shortcut: a hand-back into LANDED keeps its
            # line (round 13 R4); _watch_pilot decides nothing in LANDED
            return handover
        if self.phase == LANDED:
            return self._landed_step(inp, now)
        if self.phase == SETTLE:
            gap = self._settle_gap(inp, now)
            if gap is not None:
                return gap
            return self._settle(inp, now)
        if self.phase == IDLE:
            return self._idle(inp, now)
        if self.phase == ENGAGE:
            return self._engage(inp, now)
        mismatch = self._mismatch_check(inp, now)
        if mismatch is not None:
            return mismatch
        if self.phase == HOLD:
            return self._holding(inp, now)
        if self.phase == TAKEOFF:
            return self._climb(inp, now)
        return self._descend(inp, now)

    def _track(self, inp: Inputs, now: float) -> None:
        """Speeds, ground or air, the last good reading and how long the
        readings are gone."""
        self.speed.add(inp, now)
        self._track_fc_target(inp, now)
        if not telemetry_fresh(inp):
            self._althold_break()  # a break we cannot see through
            return
        if mode_on(inp.tele, "ALTHOLD"):
            self._track_althold(inp, now)
        else:
            self._althold_break()
        self._track_ground(inp, now)
        if has_reading(inp):
            if inp.tele is not self.tracked_valid:
                self.tracked_valid = inp.tele
                self.prev_valid_cm = self.last_valid_cm
            self.last_valid_cm = inp.tele.range_cm
            self.no_reading_since = None
        elif self.no_reading_since is None:
            self.no_reading_since = now

    def _althold_break(self) -> None:
        self.althold_on_since = None
        self.althold_last = None
        self.target_was_high = False

    def _track_althold(self, inp: Inputs, now: float) -> None:
        """One ALTHOLD: since when its bit is on, and whether it held a
        target above LAND_DROPOUT_DESCEND_CM (see ALTHOLD_BEFORE_RUN_S).
        The bit is polled at 5 Hz (kStatusPeriodMs 200, fc_link.hpp L23), so
        a short break can be missed; a target that jumps further than the FC
        can move it (max rate x the time between messages, plus
        ALT_GAP_MARGIN_CM) is a new ALTHOLD too. Example, climb rate 5
        (50 cm/s), messages 0.1 s apart: up to 5 + 10 = 15 cm is the same
        ALTHOLD; 100 then 12 is a new one. The same message again (the loop
        runs at 50 Hz) changes nothing: same arrival, same target."""
        arrived = now - inp.tele_age_s
        target = inp.tele.debug[2]
        if self.althold_on_since is None:
            self.althold_on_since = arrived
        elif self.sticks.debug_mode == "AUTOPILOT_ALTITUDE":
            last_arrived, last_target = self.althold_last
            rate = althold_curve.max_rate_cms(self.sticks.settings)
            most = rate * max(arrived - last_arrived, 0.0) + ALT_GAP_MARGIN_CM
            if abs(target - last_target) > most:
                self.althold_on_since = arrived
                self.target_was_high = False
        self.althold_last = (arrived, target)
        settled = arrived >= self.althold_on_since + ALTHOLD_BEFORE_RUN_S
        if settled and target > LAND_DROPOUT_DESCEND_CM:
            self.target_was_high = True

    def _track_ground(self, inp: Inputs, now: float) -> None:
        """Ground or air, on evidence only (the comment at IDLE_AIRBORNE_S).
        Example, a false 3 cm at 1 m: readings 100, 3, 3, ... The floor run
        came from 100 cm (> LAND_DROPOUT_DESCEND_CM): no ground, the drone
        stays "air" however long the 3 cm lasts. A landing 40, 25, 15, 4, 3,
        ...: the run starts after 15 cm, and 1 s later it is ground."""
        if not mode_on(inp.tele, "ARMED"):
            if disarmed_known(inp):
                self._set_ground()
                self.reading_before = None
            return  # the bit alone is no evidence (on_the_ground)
        if inp.tele is not self.tracked_tele:
            self.tracked_tele = inp.tele  # each message once (the loop: 50 Hz)
            if has_reading(inp):
                self._count_reading(inp.tele, now - inp.tele_age_s, now)
        if self.floor_since is not None and self._fc_target_trusted(inp):
            # Kept for the run: a gap or one message without the ALTHOLD bit
            # at touchdown must not undo it (round 10 R3). Tied to this run:
            # a new run starts without it
            self.run_target = (self.floor_since, inp.tele.debug[2])
        # A floor run can end its time in a gap
        run_done = self.floor_ok and self._floor_for(now)
        if self.where != GROUND and run_done and self._fc_target_low(inp):
            self._set_ground()

    def _count_reading(self, tele, arrived: float, now: float) -> None:
        reading = tele.range_cm
        before = self.reading_before
        self.reading_before = reading
        if reading <= AIRBORNE_CM:
            if self.near_floor_since is None:
                self.near_floor_since = now
        else:
            self.near_floor_since = None
        if reading <= GROUND_MAX_CM:
            self.air_since = None
            self.air_count = 0
            self.air_last = None
            if self.floor_here_since is None:
                self.floor_here_since = now
            if self.floor_since is None:
                self._start_floor_run(before, tele.alt_cm, now)
            return
        self.floor_since = None
        self.floor_ok = False
        self.floor_here_since = None
        floor = GROUND_MAX_CM
        if self.where != AIR:
            # The hysteresis: 6-10 cm on the floor never makes it "air" (from
            # "ground", or with no decision yet, which holds anyway)
            floor = AIRBORNE_CM
        if reading <= floor or self.where == AIR:
            self.air_since = None
            self.air_count = 0
            self.air_last = None
            return
        if self.air_since is None:
            self.air_since = now
            self.air_count = 0
        # The ESP can send one poll in two messages (both at 10 Hz): the same
        # value again counts only after REPEAT_IS_NEW_S, as in SpeedMeter
        if self.air_last is not None:
            last_arrived, last_value = self.air_last
            if reading == last_value and arrived - last_arrived < REPEAT_IS_NEW_S:
                return
        self.air_last = (arrived, reading)
        self.air_count += 1
        long_enough = now - self.air_since >= IDLE_AIRBORNE_S
        if self.air_count >= AIR_READINGS and long_enough:
            self.where = AIR

    def _start_floor_run(self, before, alt_cm: int, now: float) -> None:
        self.floor_since = now
        self.floor_from = before
        came_down = before is None or before <= LAND_DROPOUT_DESCEND_CM
        if self.where == GROUND:
            self.floor_ok = True
        elif self.where == AIR:
            self.floor_ok = before is not None and before <= LAND_DROPOUT_DESCEND_CM
        else:
            # No decision yet: the FC altitude must agree as well
            self.floor_ok = came_down and abs(alt_cm) <= GROUND_ALT_MAX_CM

    def _unconfirmed_floor_ok(self, inp: Inputs) -> bool:
        """A floor run the tracker cannot confirm may still lead to LANDED
        (settle, a hold never seen in the air) only with nothing against it:
        no latched alarm (a wrong FC altitude: the PC holds, round 13 R1), the
        FC altitude within GROUND_ALT_MAX_CM of 0 (round 6 R2, round 13 R2),
        and no current FC target above ENGAGE_DEBUG_CM (the FC thinks it is
        up)."""
        if self.mismatch is not None:
            return False
        if abs(inp.tele.alt_cm) > GROUND_ALT_MAX_CM:
            return False
        if self._fc_target_current(inp) and inp.tele.debug[2] > ENGAGE_DEBUG_CM:
            return False
        return True

    def _run_came_down(self) -> bool:
        """The current floor run has no reading above
        LAND_DROPOUT_DESCEND_CM just before it (or none at all): not a jump
        from 1 m to a false 3 cm."""
        if self.floor_since is None:
            return False
        if self.floor_from is None:
            return True
        return self.floor_from <= LAND_DROPOUT_DESCEND_CM

    def _fc_target_low(self, inp: Inputs) -> bool:
        """A floor run may become "ground" only with this second sign that is
        not the rangefinder: with AUTOPILOT_ALTITUDE and ALTHOLD on, the FC's
        altitude target (debug[2]) at most ENGAGE_DEBUG_CM. With
        RANGEFINDER_ONLY a false low reading in the air fools the FC altitude
        too, but not its target when that was 50 cm or more above it
        (alt_hold_multirotor.c L145-L147): at 1 m it stays about 100.
        With ALTHOLD off debug[] is old (_fc_target_current), and an ALTHOLD
        that never held a target above 20 cm took a low reading as its
        target (_fc_target_trusted): no second sign, so no ground from a
        floor run (round 9 R1, round 10 R1: a false 12 or 15 then 2 cm at
        1 m gave ground and throttle low in the air). After a pilot landing
        without ALTHOLD the floor then waits for a disarm with SA. The value
        is the last trusted one of this run (run_target). Other debug modes
        (unit tests only): the floor run alone."""
        if self.sticks.debug_mode != "AUTOPILOT_ALTITUDE":
            return True
        target = self._run_target()
        if target is None:
            return False
        return target <= ENGAGE_DEBUG_CM

    def _run_target(self):
        """The last trusted FC target of the current floor run, or None."""
        if self.run_target is None:
            return None
        run, target = self.run_target
        if run != self.floor_since:
            return None  # from an earlier run, or no run now (None)
        return target

    def _fc_target_trusted(self, inp: Inputs) -> bool:
        """debug[2] is current and comes from an ALTHOLD that held a target
        above LAND_DROPOUT_DESCEND_CM (see ALTHOLD_BEFORE_RUN_S). Challenger
        round 9 F1 and round 10 R1: the PC's own HOLD re-engaged ALTHOLD at a
        false 2 or 12 cm, the target became that reading, and it "confirmed"
        a floor at 1 m."""
        if not self._fc_target_current(inp):
            return False
        return self.target_was_high

    def _fc_target_current(self, inp: Inputs) -> bool:
        """debug[2] is the FC's target now: AUTOPILOT_ALTITUDE and the ALTHOLD
        bit on in this message. With ALTHOLD off debug[] keeps the values of
        the last ALTHOLD (debug.h L29: written only by altitudeControl,
        autopilot_multirotor.c L338-L345, which runs only in ALTHOLD)."""
        if self.sticks.debug_mode != "AUTOPILOT_ALTITUDE":
            return False
        return mode_on(inp.tele, "ALTHOLD")

    def _floor_for(self, now: float) -> bool:
        """A floor run has lasted HOLD_TO_IDLE_S (it may not be ok)."""
        if self.floor_since is None:
            return False
        return now - self.floor_since >= HOLD_TO_IDLE_S

    def _on_the_floor(self, inp: Inputs, now: float) -> bool:
        """Known to be on the ground and a floor run of HOLD_TO_IDLE_S now,
        or disarmed: the only cases that lead from hold to idle."""
        if not telemetry_fresh(inp):
            return False
        if not mode_on(inp.tele, "ARMED"):
            return disarmed_known(inp)  # the bit alone: unknown (on_the_ground)
        if self.where != GROUND:
            return False
        return self._floor_here_for(inp, now)

    def _floor_here_for(self, inp: Inputs, now: float) -> bool:
        """A floor reading now and floor readings since this hold began
        (_hold_state) for HOLD_TO_IDLE_S: a floor run from before a take-off
        or a gap does not count."""
        if not on_the_ground(inp):
            return False
        if self.floor_here_since is None:
            return False
        return now - self.floor_here_since >= HOLD_TO_IDLE_S

    def _maybe_in_air(self, inp: Inputs) -> bool:
        """For the ALTHOLD-lost alarm and `l`: "air" and not reading the
        floor; with no decision yet, no reading or above AIRBORNE_CM; never
        when "ground" (a 6-10 cm floor raised a false alarm)."""
        if self.where == GROUND or not telemetry_fresh(inp):
            return False
        if self.where == AIR:
            return on_the_ground(inp) is False
        if not has_reading(inp):
            return True
        return inp.tele.range_cm > AIRBORNE_CM

    def _reset_tracking(self) -> None:
        """A new session: the old runs are from before the gap."""
        self._althold_break()
        self.floor_since = None
        self.floor_ok = False
        self.floor_from = None
        self.air_since = None
        self.air_count = 0
        self.reading_before = None
        self.near_floor_since = None
        self.floor_here_since = None
        self.air_last = None

    def _set_ground(self) -> None:
        self.where = GROUND
        self.air_since = None
        self.air_count = 0

    def _target_moving(self) -> bool:
        """The PC moves the FC target: climbing, landing, or correcting an
        overshoot in hold (the land stick)."""
        if self.phase in (TAKEOFF, LAND):
            return True
        return self.phase == HOLD and self.correcting

    def _track_fc_target(self, inp: Inputs, now: float) -> None:
        """Feed the FC-target meter while the target moves. The engage only
        lets the climb start once debug[] is this ALTHOLD's (see
        autopilot_debug_problem), so no earlier flight's target gets in."""
        if self._target_moving() and inp.tele is not None:
            self.fc_target.add(inp, now)

    def _watch_pilot(self, inp: Inputs, now: float):
        """SD flipped, seen in fresh telemetry while armed (OVERRIDE bit).
        To the pilot: the PC drops its correction and its automatic landing
        and only holds (the FC ignores its sticks). Back to the PC in the air:
        hold. If ALTHOLD was off while the pilot flew, ALTHOLD takes the
        current height (alt_hold_multirotor.c L65-L69); if the pilot flew with
        ALTHOLD on (SC), the FC keeps the pilot's target, which can be up to
        climb rate x 10 cm from the drone. A PC flight that the pilot
        interrupted lands by itself hold_s later. Known to be on the ground:
        idle. Returns (command, line) when it decides this step, else None."""
        if not telemetry_fresh(inp) or not mode_on(inp.tele, "ARMED"):
            return None
        pc_flies = mode_on(inp.tele, "OVERRIDE")
        was = self.pc_had_it
        self.pc_had_it = pc_flies
        if was is None or was == pc_flies:
            return None
        if not pc_flies:
            return self._pilot_takes_over()
        return self._pilot_hands_back(inp, now)

    def _pilot_takes_over(self):
        pc_flight = self.phase in (TAKEOFF, LAND) or self.land_at is not None
        if self.phase not in (TAKEOFF, LAND, HOLD):
            return None  # idle, engage, settle: their own code handles it
        if pc_flight:
            self.land_on_handback = True
        self._hold_state()
        return HOLD_CENTRE, (
            "the pilot took over (SD at the pilot): the PC holds and waits; no "
            "correction, no automatic landing until SD comes back"
        )

    def _pilot_hands_back(self, inp: Inputs, now: float):
        # Whatever the meters saw while the pilot flew is not the PC's flight
        self.speed = SpeedMeter()
        self.fc_target = SpeedMeter(fc_target_value)
        self.fast_messages = 0
        # The FC now takes the PC's HOLD: the ALTHOLD bit can need a second
        self.hold_sent_since = now
        if self.phase == IDLE:
            if on_the_ground(inp):
                # Idle on a floor reading: stays neutral (idle holds at once
                # on any reading above GROUND_MAX_CM while the pilot flies)
                return self._ground(
                    inp,
                    now,
                    f"SD to the PC in idle, reading {inp.tele.range_cm} cm: "
                    "stays idle (neutral)",
                    f"SD to the PC in idle, reading {inp.tele.range_cm} cm, "
                    "the drone may have flown",
                )
            # Idle while the pilot flew, but no floor reading now (a gap, or
            # 6-10 cm): never throttle low without a floor reading
            self._hold_state()
            return HOLD_CENTRE, (
                "SD to the PC, no floor reading now: holding (throttle centre, "
                f"HOLD on) until it reads the floor for {HOLD_TO_IDLE_S:.0f} s"
            )
        if self.phase != HOLD:
            return None
        if self._on_the_floor(inp, now):
            return self._landed(inp, now, "SD to the PC with the drone on the ground")
        if self.where == GROUND:
            # Known to be on the ground, but no floor run now (a gap, 6-10 cm,
            # or one floor reading): hold, with no alarm (where is GROUND);
            # the hold goes to idle after a floor run (_hold_exit)
            self.land_on_handback = False
            return HOLD_CENTRE, (
                "SD to the PC, last known on the ground but no floor reading for "
                f"{HOLD_TO_IDLE_S:.0f} s now: holding (throttle centre, HOLD on) "
                "until it reads the floor"
            )
        if on_the_ground(inp):
            # "Air", but it reads the floor: it came down through a gap from
            # above LAND_DROPOUT_DESCEND_CM (not confirmed as the ground), or
            # the run came down but is not yet ground (under 1 s, or the FC
            # target is still up)
            self.land_on_handback = False
            came_from = "an unknown height"
            if self.floor_from is not None:
                came_from = f"{self.floor_from} cm"
            if self.floor_since is not None and self.floor_ok:
                why = f"not yet {HOLD_TO_IDLE_S:.0f} s on the floor"
                if not self._fc_target_low(inp):
                    why = "no FC target to confirm it (ALTHOLD off)"
                    if self._fc_target_current(inp):
                        why = "no FC target to confirm it (ALTHOLD never held one above 20 cm)"
                    if self._run_target() is not None:
                        why = f"the FC target is still {self._run_target()} cm"
                return HOLD_CENTRE, (
                    f"SD back to the PC: it reads {inp.tele.range_cm} cm, came "
                    f"down from {came_from}, but {why}: holding; if you SEE "
                    "it on the floor, disarm with SA"
                )
            return HOLD_CENTRE, (
                f"SD back to the PC: it reads {inp.tele.range_cm} cm but came "
                f"down from {came_from}, floor not confirmed: holding; if you "
                "SEE it on the floor, disarm with SA, otherwise SD to pilot "
                "and land"
            )
        if self.mismatch is not None:
            self.land_on_handback = False
            return HOLD_CENTRE, (
                "SD back to the PC in the air: holding here; "
                f"{self._mismatch_name()}: t and l refused, land with the radio "
                "(SD to pilot)"
            )
        if not self.land_on_handback:
            return HOLD_CENTRE, (
                "SD back to the PC in the air: holding here (l lands, h stays)"
            )
        self.land_on_handback = False
        self.land_at = now + self.hold_s
        self.land_refused_said = False
        return HOLD_CENTRE, (
            "SD back to the PC in the air: holding here, landing by itself in "
            f"{self.hold_s:.0f} s (l: now, h: stay)"
        )

    def _no_reading_for(self, now: float) -> float:
        if self.no_reading_since is None:
            return 0.0
        return now - self.no_reading_since

    def _idle_state(self) -> None:
        """Every way into idle is a ground decision: the tracker agrees."""
        self._set_ground()
        self.phase = IDLE
        self.althold_alarm = False
        self.lifted = False
        self.land_on_handback = False
        self.after_takeoff = False
        self.correcting = False
        self.land_at = None

    def _hold_state(self) -> None:
        self.floor_here_since = None  # idle from this hold: new floor readings
        self.phase = HOLD
        self.land_at = None
        self.after_takeoff = False
        self.correcting = False

    def _hold(self, why: str):
        self._hold_state()
        return HOLD_CENTRE, why

    def _althold_lost(self, inp: Inputs) -> bool:
        """Armed, fresh telemetry, and the FC no longer in ALTHOLD."""
        if not telemetry_fresh(inp) or not mode_on(inp.tele, "ARMED"):
            return False
        return not mode_on(inp.tele, "ALTHOLD")

    def _pc_flies(self, inp: Inputs) -> bool:
        """Fresh telemetry, armed and the override on: the FC flies the PC's
        sticks. With the override off the pilot flies: no alarm is raised."""
        if not telemetry_fresh(inp):
            return False
        return mode_on(inp.tele, "ARMED") and mode_on(inp.tele, "OVERRIDE")

    def _althold_lost_alarm(self, prefix: str = "") -> str | None:
        """Set the ALTHOLD alarm; the line to log only when it is new."""
        if self.althold_alarm:
            return None
        self.althold_alarm = True
        return prefix + ALTHOLD_LOST_TEXT

    def _settle_gap(self, inp: Inputs, now: float):
        """At the start the FC may already be in ALTHOLD: the same altitude
        check as in flight, so the notice to disarm never shows over it."""
        if self.mismatch is not None:
            return None
        if not self._pc_flies(inp) or not mode_on(inp.tele, "ALTHOLD"):
            self.alt_gap_since = None
            return None
        return self._alt_gap_check(inp, now)

    def _mismatch_name(self) -> str:
        if self.mismatch_text == ALT_GAP_TEXT:
            return "wrong FC altitude"
        return "settings mismatch"

    def _alt_gap_check(self, inp: Inputs, now: float):
        """The FC target and altitude further apart than they can be
        (ALT_GAP_MARGIN_CM), for ALT_GAP_S over 2 messages or more: hold and
        latch the red alarm, like a mismatch. Only with AUTOPILOT_ALTITUDE and
        the ALTHOLD bit on (debug[] is written only while ALTHOLD runs)."""
        if self.sticks.debug_mode != "AUTOPILOT_ALTITUDE":
            return None
        self.alt_gap_checked = True
        window = althold_curve.max_rate_cms(self.sticks.settings)
        target = inp.tele.debug[2]
        altitude = inp.tele.debug[3]
        gap = abs(target - altitude)
        if on_the_ground(inp):
            # On a floor reading the land stick may have taken the target
            # 50 cm below the FC altitude, which can drift up (also in the
            # hold after a landing): only a target above the altitude (the
            # FC climbing on a false low reading) counts. Off the floor both
            # ways count (a false high reading drives the FC down).
            gap = target - altitude
        if gap <= window + ALT_GAP_MARGIN_CM:
            self.alt_gap_since = None
            return None
        if self.alt_gap_since is None:
            self.alt_gap_since = now
            self.alt_gap_tele = inp.tele
            self.alt_gap_messages = 1
            return None
        if inp.tele is not self.alt_gap_tele:
            self.alt_gap_tele = inp.tele
            self.alt_gap_messages += 1
        if now - self.alt_gap_since < ALT_GAP_S or self.alt_gap_messages < 2:
            return None
        text = ALT_GAP_TEXT
        if self.phase == TAKEOFF and not self.lifted and target > altitude:
            # Before lift-off the target can lead by more than the approved
            # window only if the FC's climb rate is not the --fc-diff's
            text = SPEED_TEXT
        line = (
            f"{text} (FC target {target} cm, FC altitude {altitude} cm, "
            f"reading {inp.tele.range_cm} cm, {self.phase})"
        )
        if text == ALT_GAP_TEXT and on_the_ground(inp):
            line += "; if you SEE it on the floor: disarm with SA"
        self.mismatch = line
        self.mismatch_text = text
        self._hold_state()
        return HOLD_CENTRE, line

    def _mismatch_check(self, inp: Inputs, now: float):
        """Faster than the settings allow while the PC flies with ALTHOLD on:
        the drone (range_cm, any phase) or the FC target (debug[2] with
        AUTOPILOT_ALTITUDE, while climbing or landing). Holds once, logs once."""
        if self.mismatch is not None:
            return None  # already holding for it: the phase code goes on
        if not self._pc_flies(inp) or not mode_on(inp.tele, "ALTHOLD"):
            self.fast_messages = 0
            self.alt_gap_since = None
            return None
        gap = self._alt_gap_check(inp, now)
        if gap is not None:
            return gap
        # Each message counts once through SpeedMeter.grew: the same message
        # again adds no sample (same arrival time). Only a new sample is a new measurement: the same sample again would
        # count one fast step twice. No measurement (a gap, a repeated value)
        # neither counts nor resets: "in a row" means in a row of measurements.
        line = None
        measured = False
        speed = self.speed.speed_cms()
        if self.speed.grew and speed is not None:
            measured = True
            if abs(speed) > SPEED_LIMIT_CMS:
                line = f"{SPEED_TEXT} (drone {speed:+.0f} cm/s)"
        target_rate = self.fc_target.speed_cms()
        autopilot = self.sticks.debug_mode == "AUTOPILOT_ALTITUDE"
        target_new = self._target_moving() and self.fc_target.grew
        if autopilot and target_new and target_rate is not None:
            measured = True
            if abs(target_rate) > TARGET_RATE_LIMIT_CMS:
                line = f"{SPEED_TEXT} (FC target {target_rate:+.0f} cm/s)"
        if line is None:
            if measured:
                self.fast_messages = 0
            return None
        self.fast_messages += 1
        if self.fast_messages < FAST_MESSAGES:
            return None
        self.mismatch = line
        self.mismatch_text = SPEED_TEXT
        self._hold_state()
        return HOLD_CENTRE, line

    def _update_arm(self, inp: Inputs) -> None:
        """The pre-flight latch and may_fly (see __init__). Called every step
        after _track, before any decision."""
        if disarmed_known(inp):
            self.preflight_ok = True
            self.may_fly = False
            return
        broken = self.sent_cmd is not None and self.sent_cmd != NEUTRAL
        if not telemetry_fresh(inp):
            self.preflight_ok = False
            return
        tele = inp.tele
        pilot = not mode_on(tele, "OVERRIDE")
        throttle = tele.rc[FC_RC_THROTTLE]
        raised = althold_curve.raised_threshold_us(self.sticks.settings)
        # may_fly needs only FC_TELEMETRY: it only ever goes towards True
        if mode_on(tele, "ALTHOLD") or self.where == AIR:
            self.may_fly = True
        if pilot and throttle >= raised:
            self.may_fly = True
        if has_reading(inp) and tele.range_cm > GROUND_MAX_CM:
            self.may_fly = True  # it may be in the air
        if not health_fresh(inp):
            self.preflight_ok = False
            return
        # rc[] and range may be copies of old polls: then they prove nothing
        if not values_fresh(inp):
            broken = True
        if mode_on(tele, "ALTHOLD") or mode_on(tele, "FAILSAFE"):
            broken = True
        if self.where == AIR:
            broken = True
        # The pilot moved the throttle off stick-low (min_check)
        if pilot and throttle >= self.sticks.settings.min_check:
            broken = True
        if has_reading(inp) and tele.range_cm > GROUND_MAX_CM:
            broken = True
        if pilot and self._no_reading_for(self.last_now) >= NO_READING_GRACE_S:
            broken = True
        if broken:
            self.preflight_ok = False

    def _neutral_allowed(self, inp: Inputs) -> bool:
        """Throttle low only when disarmed for sure, or in idle with the
        pre-flight latch set."""
        if disarmed_known(inp):
            return True
        if not values_fresh(inp):
            return False  # the latch cannot see a pilot flight now
        return self.preflight_ok and self.phase == IDLE

    def _ground(self, inp: Inputs, now: float, neutral_line, why: str):
        """Where the PC used to send throttle low: idle (neutral) only when
        _neutral_allowed (checked as idle), else LANDED."""
        was = self.phase
        self.phase = IDLE
        allowed = self._neutral_allowed(inp)
        self.phase = was
        if allowed:
            self._idle_state()
            return NEUTRAL, neutral_line
        if not on_the_ground(inp):
            # No floor reading now (a gap, stale, or above GROUND_MAX_CM):
            # hold, as everywhere else; the hold goes to LANDED on a floor run
            return self._hold(f"{why}: holding (throttle centre, HOLD on)")
        return self._landed(inp, now, why)

    def _ground_landed(self, inp: Inputs, now: float, why: str):
        """Idle with no evidence now (stale, or the ARMED bit off without a
        sure disarm): idle (neutral) only when _neutral_allowed, else
        LANDED, with no hold first."""
        if self._neutral_allowed(inp):
            return NEUTRAL, None
        return self._landed(inp, now, why)

    def _landed(self, inp: Inputs, now: float, why: str):
        """Into LANDED: the land stick with HOLD on until a sure disarm."""
        self._idle_state()  # the same resets as idle (ground decided)
        self.landed_cmd = None  # a stale first step: the land stick
        self.phase = LANDED
        self.landed_said = now
        return self._landed_command(inp), f"{why}: {LANDED_LINE}"

    def _landed_command(self, inp: Inputs) -> Command:
        """The land stick with HOLD on: with ALTHOLD the target sinks at most
        50 cm below the FC altitude (alt_hold_multirotor.c L145-L146) and
        the throttle falls (autopilot_multirotor.c L297-L333). With ALTHOLD
        off after a possible flight (may_fly): the centre stick, raw 1297
        (0.134 of full throttle, below the 0.189 hover: a sink, not a cut).
        With ALTHOLD off and no possible flight: the land stick, raw 1083,
        about motor idle, and below the raised threshold so ALTHOLD cannot
        engage (core.c L1178). Stale telemetry: the last choice."""
        if not telemetry_fresh(inp):
            if self.landed_cmd is not None:
                return self.landed_cmd
            return self.descend_cmd
        cmd = self.descend_cmd
        if not mode_on(inp.tele, "ALTHOLD") and self.may_fly:
            cmd = HOLD_CENTRE
        self.landed_cmd = cmd
        return cmd

    def _landed_step(self, inp: Inputs, now: float):
        cmd = self._landed_command(inp)
        if now - self.landed_said >= LANDED_REPEAT_S:
            self.landed_said = now
            return cmd, LANDED_LINE
        return cmd, None

    def _settle(self, inp: Inputs, now: float):
        if self.where == GROUND and self._on_the_floor(inp, now):
            return self._ground(
                inp, now, "on the ground: idle (neutral)", "on the ground"
            )
        floor_run = on_the_ground(inp) and self._floor_for(now)
        if floor_run and self._unconfirmed_floor_ok(inp):
            # A floor run of 1 s that the tracker cannot confirm (no FC
            # target held above 20 cm in this ALTHOLD): at the start, with
            # the FC altitude about 0 and no alarm, it is the floor (any
            # reading above 5 cm has already made this a hold, below).
            # LANDED, never 1500 + HOLD there (ALTHOLD on the floor, round
            # 12 R2)
            return self._landed(
                inp, now, "on the floor for 1 s at the start (not confirmed)"
            )
        if self.where == AIR or on_the_ground(inp) is False:
            self._hold_state()
            return HOLD_CENTRE, "maybe airborne: holding (throttle centre, HOLD on)"
        return HOLD_CENTRE, None  # unknown: keep holding until telemetry comes

    def _idle(self, inp: Inputs, now: float):
        """Neutral while the drone is on the ground. Known to be in the air
        (_track_ground): hold, never throttle low in the air. While the pilot
        flies (override off) the FC ignores these sticks, so a hold costs
        nothing: it starts at once on a reading above GROUND_MAX_CM or on no
        reading, in case SD comes back in the air; the hand-back then decides
        on the ground/air evidence (_pilot_hands_back)."""
        if not telemetry_fresh(inp):
            if self.where == AIR:
                return self._hold(
                    "no fresh FC_TELEMETRY while idle, known to be in the air: "
                    "holding (throttle centre, HOLD on)"
                )
            # Armed or not known, on the ground when last seen: LANDED (the
            # land stick stays below the raised threshold, core.c L1178),
            # never the 1500 + HOLD that would raise the throttle and engage
            # ALTHOLD on the floor (council 2026-12-16, behaviour 7)
            return self._ground_landed(inp, now, "no fresh FC_TELEMETRY in idle")
        if not mode_on(inp.tele, "ARMED"):
            return self._ground_landed(inp, now, "disarm not confirmed (FC_HEALTH)")
        if self.where == AIR:
            return self._hold(
                f"armed and in the air while idle ({inp.tele.range_cm} cm): "
                "holding (throttle centre, HOLD on), never throttle low in the air"
            )
        if mode_on(inp.tele, "OVERRIDE"):
            return self._ground(inp, now, None, "armed in idle, may have flown")
        # The pilot flies: hold at once, it costs nothing
        if has_reading(inp):
            reading = inp.tele.range_cm
            if reading <= GROUND_MAX_CM:
                return self._ground(inp, now, None, "armed in idle, may have flown")
            return self._hold(
                f"the pilot flies, {reading} cm while idle: holding (throttle "
                "centre, HOLD on) in case SD comes back in the air"
            )
        if self._no_reading_for(now) >= NO_READING_GRACE_S:
            return self._hold(
                f"the pilot flies, no rangefinder reading for {NO_READING_GRACE_S} "
                "s while idle: holding (throttle centre, HOLD on)"
            )
        return self._ground(inp, now, None, "armed in idle, may have flown")

    def _debug_problem(self, inp: Inputs) -> str | None:
        """With AUTOPILOT_ALTITUDE sticks: why debug[] is not this ALTHOLD's
        (autopilot_debug_problem); None with other sticks (unit tests only:
        load_sticks refuses any other debug_mode)."""
        if self.sticks.debug_mode != "AUTOPILOT_ALTITUDE":
            return None
        return autopilot_debug_problem(inp.tele, self.sticks.settings)

    def _engage_failure(self, inp: Inputs) -> str:
        """After ENGAGE_TIMEOUT_S: which ALTHOLD condition (core.c
        L1166-L1185) is missing, or why debug[] is not this ALTHOLD's."""
        waited = f"after {ENGAGE_TIMEOUT_S:.1f} s"
        if mode_on(inp.tele, "ALTHOLD"):
            return (
                f"ALTHOLD on, but debug[] is not this ALTHOLD's {waited} "
                f"({self._debug_problem(inp)}): is debug_mode AUTOPILOT_ALTITUDE "
                "saved on the FC?"
            )
        aux3 = inp.tele.rc[FC_RC_AUX3]
        throttle = inp.tele.rc[FC_RC_THROTTLE]
        raised = althold_curve.raised_threshold_us(self.sticks.settings)
        if aux3 < AUX3_HOLD_MIN_US:
            why = f"FC AUX3 = {aux3} us, not 2000: HOLD did not reach the FC (mask?)"
        elif throttle < raised:
            why = f"FC throttle {throttle} us below {raised} us: throttle never raised"
        else:
            why = (
                "AUX3 2000 and the throttle raised reached the FC but no ALTHOLD: "
                "no altitude (rangefinder) or no accelerometer"
            )
        return f"ALTHOLD not on {waited}: {why}"

    def _engage(self, inp: Inputs, now: float):
        if telemetry_fresh(inp) and not has_reading(inp):
            # On the ground a moment ago (t checks it): ride a short gap
            if self._no_reading_for(now) < NO_READING_GRACE_S:
                return HOLD_CENTRE, None
            last = self.last_valid_cm
            if last is not None and last <= GROUND_MAX_CM:
                return self._landed(
                    inp,
                    now,
                    f"take-off cancelled on the ground: no rangefinder reading "
                    f"for {NO_READING_GRACE_S} s (last {last} cm)",
                )
        refusals = flight_refusals(inp)
        # Cancelled: idle only when it reads the ground now (and is not known
        # to be in the air); else hold, and the hold goes to idle on the ground
        ground_now = self.where != AIR and on_the_ground(inp)
        if refusals:
            if ground_now:
                return self._landed(
                    inp, now, "take-off cancelled on the ground: " + "; ".join(refusals)
                )
            return self._hold("take-off cancelled, holding: " + "; ".join(refusals))
        if mode_on(inp.tele, "ALTHOLD") and self._debug_problem(inp) is None:
            waited = now - self.started
            self.phase = TAKEOFF
            self.started = now
            self.start_cm = inp.tele.range_cm
            self.lifted = False
            self.ref_cm = inp.tele.range_cm
            self.ref_t = now
            return self.climb_cmd, (
                f"ALTHOLD on after {waited:.1f} s: climbing at "
                f"{self.sticks.climb_rate_cms:.1f} cm/s (throttle "
                f"{self.climb_cmd.throttle_us} us)"
            )
        if now - self.started > ENGAGE_TIMEOUT_S:
            why = self._engage_failure(inp)
            if ground_now:
                return self._landed(inp, now, "take-off cancelled: " + why)
            return self._hold("take-off cancelled, holding: " + why)
        return HOLD_CENTRE, None

    def _reached(self, why: str, now: float):
        """The climb is over: hold, then land after hold_s."""
        self.phase = HOLD
        self.after_takeoff = True
        self.correcting = False
        self.reached_t = now
        self.land_at = now + self.hold_s
        self.land_refused_said = False
        self.correction_off = False
        self.hover = HoverLog()
        return HOLD_CENTRE, f"{why}; landing by itself in {self.hold_s:.0f} s (h: stay)"

    def _hold_exit(self, inp: Inputs, now: float):
        """From hold to LANDED, whoever flies: known to be on the ground with
        a floor run of HOLD_TO_IDLE_S now (_on_the_floor; a sure disarm goes
        to idle in _step). One floor reading is not enough, so readings that
        swap between 4 and 7 cm never flip LANDED and hold. None: stay in
        hold."""
        if not telemetry_fresh(inp):
            return None
        reading = inp.tele.range_cm
        if self._on_the_floor(inp, now):
            return self._landed(
                inp, now, f"on the ground ({reading} cm for {HOLD_TO_IDLE_S:.0f} s)"
            )
        if self.where == AIR:
            return None  # a floor run alone may be a false reading at 1 m
        floor_run = self._run_came_down() and self._floor_here_for(inp, now)
        if floor_run and self._unconfirmed_floor_ok(inp):
            # Never seen in the air (an armed start, a gap at the start): a
            # floor run of 1 s in this hold is the floor. LANDED, never 1500
            # + HOLD there for ever (ALTHOLD on the floor, round 12 R2)
            return self._landed(
                inp,
                now,
                f"on the floor ({reading} cm for {HOLD_TO_IDLE_S:.0f} s), never "
                "seen in the air (not confirmed)",
            )
        return None

    def _holding(self, inp: Inputs, now: float):
        back_to_idle = self._hold_exit(inp, now)
        if back_to_idle is not None:
            return back_to_idle
        if not telemetry_fresh(inp):
            # Never move the target blind: a correction stops here for good
            if self.correcting:
                self.correcting = False
                self.correction_off = True
                return HOLD_CENTRE, (
                    "overshoot correction stopped: no fresh FC_TELEMETRY; no new "
                    "correction in this hold"
                )
            return HOLD_CENTRE, None
        said = None
        # The ALTHOLD bit comes 5 times a second and the FC needs the HOLD
        # first: no alarm in the first ENGAGE_TIMEOUT_S of HOLD
        settled = now - self.hold_sent_since >= ENGAGE_TIMEOUT_S
        if self._pc_flies(inp) and self._althold_lost(inp) and settled:
            if self._maybe_in_air(inp):
                self.correcting = False
                return HOLD_CENTRE, self._althold_lost_alarm()
        if self.althold_alarm and mode_on(inp.tele, "ALTHOLD"):
            self.althold_alarm = False
            said = "ALTHOLD on again"
        cmd = HOLD_CENTRE
        # after_takeoff is False while the pilot flies (_pilot_takes_over)
        # and after a mismatch (_hold_state); a lost ALTHOLD with the drone
        # maybe in the air returned above
        if self.after_takeoff and has_reading(inp):
            cmd, said_now = self._overshoot(inp, now)
            if said_now is not None:
                said = said_now
            calm = now - self.reached_t >= HOVER_SETTLE_S and not self.correcting
            # A lost ALTHOLD in the air returned above
            if calm and inp.tele.range_cm > GROUND_MAX_CM:
                self.hover.add(inp.tele, self.sticks.settings)
        if self.land_at is not None and now >= self.land_at and not self.correcting:
            landing = self.land(inp, now)
            if self.phase == LAND:
                self.land_at = None
                return self.descend_cmd, f"held {self.hold_s:.0f} s: {landing}"
            self.land_at = now + LAND_RETRY_S
            if not self.land_refused_said:
                self.land_refused_said = True
                return cmd, f"automatic landing waits (tries every 0.5 s): {landing}"
        return cmd, said

    def _overshoot(self, inp: Inputs, now: float):
        """After a take-off: above target + OVERSHOOT_CM, bring the FC target
        down with the land stick until the rangefinder reads the target again.
        It starts on the rangefinder, or on the FC altitude when the
        rangefinder also reads above the target; it ends on the rangefinder.
        The start and the end never hold at the same time, so it cannot
        flip every frame."""
        reading = inp.tele.range_cm
        ceiling = self.target_cm + OVERSHOOT_CM
        if not self.correcting:
            if self.correction_off:
                return HOLD_CENTRE, None
            range_high = reading > ceiling
            alt_high = inp.tele.alt_cm > ceiling and reading > self.target_cm
            if range_high or alt_high:
                self.correcting = True
                # The same limits as a landing: twice the time at the land
                # rate, and LAND_FALL_MIN_CM down every LAND_STILL_S
                self.correct_until = now + land_timeout_s(
                    reading - self.target_cm, self.sticks.land_rate_cms
                )
                self.ref_cm = reading
                self.ref_t = now
                self.fc_target = SpeedMeter(fc_target_value)
                return self.descend_cmd, (
                    f"above target + {OVERSHOOT_CM} cm (range {reading} cm, FC "
                    f"altitude {inp.tele.alt_cm} cm): bringing it down to "
                    f"{self.target_cm} cm"
                )
            return HOLD_CENTRE, None
        if reading <= self.target_cm:
            self.correcting = False
            self.reached_t = now  # the hover samples wait HOVER_SETTLE_S again
            return HOLD_CENTRE, f"back at {reading} cm: holding"
        if reading <= self.ref_cm - LAND_FALL_MIN_CM:
            self.ref_cm = reading
            self.ref_t = now
        why = None
        if now - self.ref_t > LAND_STILL_S:
            why = f"not {LAND_FALL_MIN_CM} cm lower in {LAND_STILL_S:.0f} s"
        elif now > self.correct_until:
            why = "time limit"
        if why is None:
            return self.descend_cmd, None
        self.correcting = False
        self.correction_off = True
        self.reached_t = now
        return HOLD_CENTRE, (
            f"overshoot correction stopped at {reading} cm ({why}): holding, "
            "no new correction; the automatic landing goes on"
        )

    def _climb(self, inp: Inputs, now: float):
        refusals = flight_refusals(inp, need_range=False)
        if refusals:
            return self._hold("climb stopped, holding: " + "; ".join(refusals))
        if self._althold_lost(inp):
            self._hold_state()
            self.althold_alarm = True
            return HOLD_CENTRE, "climb stopped: " + ALTHOLD_LOST_TEXT
        if not has_reading(inp):
            if self._no_reading_for(now) >= NO_READING_GRACE_S:
                return self._hold(
                    f"climb stopped, holding: no rangefinder reading for "
                    f"{NO_READING_GRACE_S} s; no automatic landing"
                )
            return HOLD_CENTRE, None  # a short gap: freeze the target, wait
        reading = inp.tele.range_cm
        ceiling = self.target_cm + OVERSHOOT_CM
        if reading > ceiling or inp.tele.alt_cm > ceiling:
            return self._reached(
                f"climb stopped above target + {OVERSHOOT_CM} cm (range {reading} "
                f"cm, FC altitude {inp.tele.alt_cm} cm)",
                now,
            )
        if reading >= self.target_cm - REACHED_MARGIN_CM:
            return self._reached(f"target reached ({reading} cm), holding", now)
        if not self.lifted:
            if reading >= self.start_cm + LIFTOFF_CM:
                self.lifted = True
                # The PC's own climb lifted it: evidence of height, so "air"
                # (it only ever leads to a hold, never to throttle low)
                self.where = AIR
                self.started = now
                self.timeout_s = 2 * climb_time_s(
                    self.target_cm, reading, self.sticks.climb_rate_cms
                )
                self.ref_cm = reading
                self.ref_t = now
                return self.climb_cmd, (
                    f"lift-off at {reading} cm{self._fc_values(inp)}: climb "
                    f"limit {self.timeout_s:.1f} s"
                )
            if now - self.started > LIFTOFF_TIMEOUT_S:
                motor = sum(inp.tele.motor) / len(inp.tele.motor)
                why = (
                    f"no lift-off after {LIFTOFF_TIMEOUT_S:.0f} s (range {reading} "
                    f"cm, mean motor {motor:.0f}, debug[0] {inp.tele.debug[0]})"
                )
                landing = self.land(inp, now)
                if self.phase != LAND:
                    return self._hold(f"{why}: holding, {landing}")
                return self.descend_cmd, f"{why}: giving up, {landing}"
            return self.climb_cmd, None
        fc_target = inp.tele.debug[2]
        autopilot = self.sticks.debug_mode == "AUTOPILOT_ALTITUDE"
        if autopilot and fc_target >= self.target_cm:
            # Only after lift-off: before it a 0.3 m goal is within the 50 cm
            # lead, and the drone could still be on the ground
            return self._reached(
                f"FC target at {fc_target} cm (debug[2]), drone at {reading} cm: "
                "holding, the drone goes on to the FC target",
                now,
            )
        if now - self.started >= self.timeout_s:
            return self._reached(
                f"climb not finished at {reading} cm after {self.timeout_s:.1f} s: "
                "holding; the FC target can be up to "
                f"{self.sticks.settings.alt_hold_climb_rate * 10} cm above the drone",
                now,
            )
        if reading >= self.ref_cm + PROGRESS_MIN_CM:
            self.ref_cm = reading
            self.ref_t = now
        elif now - self.ref_t > PROGRESS_WINDOW_S:
            return self._hold(
                f"climb stopped, holding: height not rising ({reading} cm, "
                f"< {PROGRESS_MIN_CM} cm in {PROGRESS_WINDOW_S} s); no automatic "
                "landing"
            )
        return self.climb_cmd, None

    def _came_down(self, inp: Inputs) -> str | None:
        """Why the landing may end, or None. "Ground" is enough; otherwise
        two things are needed:
        - with AUTOPILOT_ALTITUDE, the FC target (debug[2]) at or below
          LAND_TARGET_MAX_CM, trusted in this floor run (_fc_target_trusted,
          run_target): a false low reading in the air leaves it up
          (see LAND_TARGET_MAX_CM);
        - the drone came down: a confirmed floor, or the land stick sent for
          the time the FC target needs from land_from_cm (descend_s counts
          only the time the land stick was sent, not a frozen target in a
          gap). Example: `l` at 100 cm, then 98, 96 and a false 2 cm: not
          before (100 - 2) / 19.93 = 4.9 s of land stick, and then only if
          the FC target is down too."""
        if self.where == GROUND:
            return "ground"
        if self.sticks.debug_mode == "AUTOPILOT_ALTITUDE":
            target = self._run_target()
            if target is None:
                return None  # no trusted FC target in this floor run
            if target > LAND_TARGET_MAX_CM:
                return None
        if self.floor_since is not None and self.floor_ok:
            return f"came down from {self.floor_from} cm"
        plan_s = (self.land_from_cm - LAND_DONE_CM) / self.sticks.land_rate_cms
        if self.descend_s >= plan_s:
            return f"{self.descend_s:.1f} s of land stick from {self.land_from_cm} cm"
        return None

    def _fc_values(self, inp: Inputs) -> str:
        """ ", FC target N cm, FC altitude M cm" when debug[] is current."""
        if not self._fc_target_current(inp):
            return ""
        debug = inp.tele.debug
        return f", FC target {debug[2]} cm, FC altitude {debug[3]} cm"

    def _descend(self, inp: Inputs, now: float):
        if not telemetry_fresh(inp):
            return self._hold("landing stopped, holding: no fresh FC_TELEMETRY")
        if not self._pc_flies(inp):
            # SD at the pilot (or disarmed): the radio flies; hold goes back
            # to idle once the drone is down
            return self._hold("landing stopped: the pilot flies (override off)")
        # Past the time limit: hold, unless it reads the floor and may end
        # (a landing that cannot end, e.g. the FC target stays up, holds)
        may_end = self.low_since is not None and self._came_down(inp) is not None
        timed_out = now - self.started > self.timeout_s and not may_end
        if not has_reading(inp):
            if self._althold_lost(inp):
                self._hold_state()
                self.althold_alarm = True
                return HOLD_CENTRE, "landing stopped: " + ALTHOLD_LOST_TEXT
            if timed_out:
                return self._hold(
                    f"landing not done after {self.timeout_s:.1f} s (no reading"
                    f"{self._fc_values(inp)}): holding; land with the radio "
                    "(SD to pilot)"
                )
            self.low_since = None  # "low for 1 s" needs readings, not a gap
            # Next to the floor (the last two readings at most
            # LAND_DROPOUT_DESCEND_CM, so one false low reading is not
            # enough): keep going
            low = True
            for value in (self.last_valid_cm, self.prev_valid_cm):
                if value is None or value > LAND_DROPOUT_DESCEND_CM:
                    low = False
            if low:
                return self.descend_cmd, None
            return HOLD_CENTRE, None  # high: freeze the target until it reads
        reading = inp.tele.range_cm
        if self._althold_lost(inp) and self.where != GROUND:
            # The land stick without ALTHOLD is a raw low throttle
            self._hold_state()
            self.althold_alarm = True
            return HOLD_CENTRE, "landing stopped: " + ALTHOLD_LOST_TEXT
        down = self._came_down(inp)
        if reading <= LAND_DONE_CM:
            if self.low_since is None:
                self.low_since = now
            if now - self.low_since >= LAND_DONE_S and down is not None:
                return self._landed(
                    inp, now, f"landed ({reading} cm for {LAND_DONE_S:.0f} s; {down})"
                )
        else:
            self.low_since = None
        if reading <= self.ref_cm - LAND_FALL_MIN_CM:
            self.ref_cm = reading
            self.ref_t = now
        still = abs(inp.tele.vario_cms) <= LAND_VARIO_STILL_CMS
        not_falling = now - self.ref_t >= LAND_STILL_S
        ground_check = reading <= LAND_GROUND_MAX_CM and not_falling and still
        if ground_check and down is not None:
            return self._landed(
                inp, now, f"on the ground ({reading} cm, still; {down})"
            )
        if timed_out:
            act = "land with the radio (SD to pilot)"
            if on_the_ground(inp):
                # It reads the floor but cannot end: the same choice as l
                act = (
                    "the PC cannot confirm the floor: if you SEE it on the "
                    "floor, disarm with SA; otherwise SD to pilot and land"
                )
            return self._hold(
                f"landing not done after {self.timeout_s:.1f} s ({reading} cm"
                f"{self._fc_values(inp)}): holding; {act}"
            )
        return self.descend_cmd, None


class HoldLink(GroundLink):
    """GroundLink plus the HOLD flag on SETPOINT and FC_TELEMETRY on receive."""

    def hold_setpoint(self, cmd: Command) -> bytes:
        self.seq_udp += 1
        sp = Setpoint(
            mode=cmd.mode,
            roll=0,
            pitch=0,
            yaw_rate=0,
            throttle=cmd.throttle,
            flags=cmd.flags,
        )
        frame = self.seal(MsgType.SETPOINT, encode_setpoint(sp), self.seq_udp, 0.0)
        self.last_setpoint = frame
        return frame

    def telemetry(self, frame: bytes):
        """A State, an FcHealth, an FcTelemetry, or None."""
        f = self.receive_udp(frame)
        if f is None:
            return None
        t = f.header.type
        if t == FC_TELEMETRY_TYPE:
            return decode_fc_telemetry(f.payload)
        if t == MsgType.STATE:
            return decode_state(f.payload)
        if t == MsgType.FC_HEALTH:
            return decode_fc_health(f.payload)
        return None


class RateMeter:
    """Events in the last second."""

    def __init__(self) -> None:
        self.times = collections.deque()

    def tick(self, now: float) -> None:
        self.times.append(now)

    def rate(self, now: float) -> int:
        while self.times and now - self.times[0] > 1.0:
            self.times.popleft()
        return len(self.times)


@dataclass
class Live:
    """Everything the page and the CSV show, besides the pilot."""

    tele: FcTelemetry | None = None
    tele_t: float = -1e9
    state: State | None = None
    state_t: float = -1e9
    health: FcHealth | None = None
    health_t: float = -1e9
    session_open: bool = False
    sending: bool = True
    last_cmd: Command | None = None
    tele_per_s: int = 0
    setpoints_per_s: int = 0
    messages: collections.deque = field(
        default_factory=lambda: collections.deque(maxlen=6)
    )
    events: list = field(default_factory=list)  # messages for the next CSV row

    def note(self, t_s: float, line: str) -> None:
        """A program message for the page (last 6) and the next CSV row."""
        self.messages.append(f"[{t_s:7.1f}] {line}")
        self.events.append(line)

    def take_events(self) -> str:
        """The messages since the previous CSV row, joined by ' | '."""
        text = " | ".join(self.events)
        self.events.clear()
        return text

    def inputs(self, now: float) -> Inputs:
        return Inputs(
            self.tele,
            now - self.tele_t,
            self.state,
            now - self.state_t,
            self.health,
            now - self.health_t,
        )


def esp_state_name(value: int) -> str:
    try:
        return EspState(value).name
    except ValueError:
        return str(value)


def sd_position(rc7: int) -> str:
    if rc7 == 0:
        return "?"
    if rc7 < SD_GROUND_MAX_US:
        return "PC (LED off)"
    return "PILOT (LED on)"


def sa_position(rc4: int) -> str:
    if rc4 == 0:
        return "?"
    if rc4 >= SA_ARM_MIN_US:
        return "ARM"
    return "OFF"


def motor_balance(motor) -> dict:
    """Front/back and left/right differences, Betaflight QUAD X motor order:
    1 rear right, 2 front right, 3 rear left, 4 front left (index 0..3).
    Example: motors 1100, 1200, 1100, 1200 -> front - back = 100 (the front
    pushes harder, the drone pitches up); left - right = 0."""
    rear_right, front_right, rear_left, front_left = motor
    front = (front_right + front_left) / 2
    back = (rear_right + rear_left) / 2
    left = (front_left + rear_left) / 2
    right = (front_right + rear_right) / 2
    return {"front_minus_back": front - back, "left_minus_right": left - right}


def build_data(live: Live, pilot: HoldPilot, now: float) -> dict:
    """The /data.json the page polls."""
    tele = live.tele
    tele_age = now - live.tele_t
    state = live.state
    state_age = now - live.state_t
    cmd = live.last_cmd
    land_in = None
    if pilot.phase == HOLD and pilot.land_at is not None:
        land_in = round(max(0.0, pilot.land_at - now), 1)
    data = {
        "phase": pilot.phase,
        "where": pilot.where,
        "target_cm": pilot.target_cm,
        "target_max_cm": round(TARGET_MAX_M * 100),
        "land_in_s": land_in,
        "sticks": pilot.sticks.describe(),
        "alarm": pilot.alarm,
        "notice": pilot.notice,
        "messages": list(live.messages),
        "pc": None,
        "fc": None,
        "state": None,
        "link": {
            "session_open": live.session_open,
            "sending": live.sending,
            "tele_age_s": round(tele_age, 2) if tele is not None else None,
            "state_age_s": round(state_age, 2) if state is not None else None,
            "tele_fresh": telemetry_fresh(live.inputs(now)),
            "tele_per_s": live.tele_per_s,
            "setpoints_per_s": live.setpoints_per_s,
            "fc_alive": None,
        },
    }
    if cmd is not None and live.sending:
        data["pc"] = {
            "mode": cmd.mode,
            "throttle_us": cmd.throttle_us,
            "hold": cmd.hold,
        }
    if tele is not None:
        modes = {name: mode_on(tele, name) for name in MODE_BITS}
        data["fc"] = {
            "range_cm": tele.range_cm,
            "alt_cm": tele.alt_cm,
            "vario_cms": tele.vario_cms,
            "rc": list(tele.rc),
            # MSP_RC is in Betaflight's internal order: roll, pitch, YAW,
            # THROTTLE, then AUX1.. (checked on the drone 2026-12-10: with SD
            # at ground control the FC read yaw 1500, throttle 1000 from the
            # ESP's neutral). The ESP sends AETR (throttle at index 2).
            "throttle_us": tele.rc[FC_RC_THROTTLE],
            "aux3_us": tele.rc[6],
            "motor": list(tele.motor),
            "balance": motor_balance(tele.motor),
            "debug": list(tele.debug),
            "amps": tele.amperage_ca / 100,
            "mah": tele.mah_drawn,
            "modes": modes,
            "sd": sd_position(tele.rc[7]),
            "sa": sa_position(tele.rc[4]),
            "max_age_ms": tele.max_age_ms,
        }
    if state is not None:
        data["state"] = {
            "esp_state": esp_state_name(state.esp_state),
            "override_active": state.override_active,
            "roll_deg": state.roll / 10,
            "pitch_deg": state.pitch / 10,
            "vbat": state.vbat / 100,
        }
    if live.health is not None and now - live.health_t < 1.0:
        data["link"]["fc_alive"] = bool(live.health.fc_alive)
    return data


CSV_HEADER = (
    ["t_s", "phase", "target_cm", "pc_mode", "pc_throttle_us", "pc_hold"]
    + ["tele_age_s", "range_cm", "alt_cm", "vario_cms"]
    + [f"rc{i}" for i in range(8)]
    + [f"motor{i}" for i in range(4)]
    + [f"debug{i}" for i in range(4)]
    + ["amperage_ca", "mah_drawn", "modes", "max_age_ms"]
    + ["state_age_s", "esp_state", "override_active", "roll_d10", "pitch_d10", "vbat_c"]
    + ["wall_time", "pc_speed_cms", "fc_target_cms", "alarm", "lifted"]
    + ["correcting", "where", "floor_ok", "preflight_ok", "may_fly", "event"]
)


def csv_row(
    t_s: float, live: Live, pilot: HoldPilot, now: float, events: str = ""
) -> list:
    """One CSV row (CSV_HEADER); blank cells for what has not arrived.
    events: the program's messages since the previous row, joined by ' | '."""
    row = [f"{t_s:.3f}", pilot.phase, pilot.target_cm]
    cmd = live.last_cmd
    if cmd is not None and live.sending:
        row += [cmd.mode, cmd.throttle_us, int(cmd.hold)]
    else:
        row += ["", "", ""]
    tele = live.tele
    if tele is not None:
        row += [f"{now - live.tele_t:.3f}", tele.range_cm, tele.alt_cm, tele.vario_cms]
        row += list(tele.rc) + list(tele.motor) + list(tele.debug)
        row += [tele.amperage_ca, tele.mah_drawn, tele.modes, tele.max_age_ms]
    else:
        row += [""] * (4 + 8 + 4 + 4 + 4)
    st = live.state
    if st is not None:
        row += [f"{now - live.state_t:.3f}", st.esp_state, st.override_active]
        row += [st.roll, st.pitch, st.vbat]
    else:
        row += [""] * 6
    speed = pilot.speed.speed_cms()
    speed_cell = ""
    if speed is not None:
        speed_cell = f"{speed:.1f}"
    target_rate = pilot.fc_target.speed_cms()
    target_cell = ""
    if target_rate is not None:
        target_cell = f"{target_rate:.1f}"
    alarm = ""
    if pilot.mismatch is not None:
        alarm = "MISMATCH"
        if pilot.mismatch_text == ALT_GAP_TEXT:
            alarm = "ALT_GAP"
    elif pilot.althold_alarm:
        alarm = "NO_ALTHOLD"
    wall = time.strftime("%H:%M:%S", time.localtime())
    row += [wall, speed_cell, target_cell, alarm]
    row += [int(pilot.lifted), int(pilot.correcting)]
    row += [pilot.where or "", int(pilot.floor_ok)]
    row += [int(pilot.preflight_ok), int(pilot.may_fly)]
    row.append(events)
    return row


class CsvLog:
    """The CSV writer of the loop. A write error (disk full, file removed) is
    logged once and the log stops; the loop, and the SETPOINT stream with
    it, goes on."""

    def __init__(self, fh, say) -> None:
        self.fh = fh
        self.writer = csv.writer(fh)
        self.say = say
        self.failed = False

    def write(self, row: list) -> None:
        if self.failed:
            return
        try:
            self.writer.writerow(row)
        except (OSError, ValueError) as e:
            self.failed = True
            self.say(f"CSV log stopped: {e} (the program keeps running)")

    def flush(self) -> None:
        """Push the rows to the disk (once a second): a crash or a frozen PC
        then loses at most the last second."""
        if self.failed:
            return
        try:
            self.fh.flush()
        except (OSError, ValueError) as e:
            self.failed = True
            self.say(f"CSV log stopped: {e} (the program keeps running)")

    def close(self) -> None:
        try:
            self.fh.close()
        except OSError:
            pass


class EventLog:
    """Every message of the program, one per line with its time, flushed at
    once: the refusals, alarms and the hold summary outlive the terminal. A
    write error stops this log only."""

    def __init__(self, fh) -> None:
        self.fh = fh

    def write(self, t_s: float, line: str) -> None:
        if self.fh is None:
            return
        try:
            self.fh.write(f"{t_s:9.2f} {line}\n")
            self.fh.flush()
        except (OSError, ValueError):
            self.fh = None

    def close(self) -> None:
        if self.fh is not None:
            try:
                self.fh.close()
            except OSError:
                pass


def run_header(diff_path: pathlib.Path, sticks: Sticks, args) -> list[str]:
    """The first lines of the events log: what this run flies with."""
    digest = hashlib.sha256(diff_path.read_bytes()).hexdigest()
    return [
        f"fc diff: {diff_path} sha256 {digest}",
        f"settings: {sticks.settings}",
        f"sticks: {sticks.describe()}",
        f"hold_s {args.hold_s}, min_battery {args.min_battery} V, mask {args.mask}, "
        f"rate {args.rate} Hz",
    ]


def confirm_settings(diff_path: pathlib.Path, sticks: Sticks, ask=input) -> bool:
    """Show the settings the sticks come from and ask for "yes": only the
    operator can tell that this diff is what the FC has now."""
    print(f"FC settings from {diff_path}:", flush=True)
    print("  " + sticks.describe(), flush=True)
    print(
        "These must be the FC's settings NOW (dump `diff all` after any change).",
        flush=True,
    )
    try:
        answer = ask("Type yes to go on: ")
    except EOFError:
        return False
    return answer.strip() == "yes"


class LoopErrors:
    """Errors in one pass of the main loop: logged (a repeat of the same
    error only once), never fatal, so SETPOINTs keep going out."""

    def __init__(self, say) -> None:
        self.say = say
        self.last = ""

    def report(self, e: Exception) -> None:
        text = f"{type(e).__name__}: {e}"
        if text != self.last:
            self.say(f"error in the loop, still sending: {text}")
            self.last = text


def csv_path(when: float) -> pathlib.Path:
    stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(when))
    return RESULTS_DIR / f"pc_hold_{stamp}.csv"


def events_path(csv_file: pathlib.Path) -> pathlib.Path:
    """The events log next to the CSV: same name, .log."""
    return csv_file.with_suffix(".log")


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>PC hold</title>
<style>
body{background:#0d1117;color:#e6edf3;font-family:system-ui,sans-serif;margin:0;padding:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px}
.card{background:#161b22;border-radius:12px;padding:16px}
h2{margin:0 0 8px;font-size:22px;color:#8b949e;font-weight:600}
.big{font-size:96px;font-weight:700;line-height:1}
.mid{font-size:36px;font-weight:600}
.row{display:flex;gap:16px;align-items:flex-end;flex-wrap:wrap;font-size:26px}
.lights{display:flex;flex-wrap:wrap;gap:10px}
.light{padding:10px 14px;border-radius:10px;font-size:24px;font-weight:700;background:#30363d;color:#8b949e}
.on{background:#238636;color:#fff}.bad{background:#da3633;color:#fff}.warn{background:#9e6a03;color:#fff}
.hbar{position:relative;width:90px;height:340px;background:#21262d;border-radius:8px;overflow:hidden}
.hfill{position:absolute;bottom:0;width:100%;background:#1f6feb}
.htarget{position:absolute;width:100%;height:4px;background:#f0883e}
.motors{display:flex;gap:14px;align-items:flex-end;height:220px}
.m{width:60px;background:#21262d;height:200px;position:relative;border-radius:6px}
.mf{position:absolute;bottom:0;width:100%;background:#3fb950;border-radius:6px}
.ml{text-align:center;font-size:20px}
table{font-size:24px}td{padding:2px 12px 2px 0}
#banner{font-size:28px;font-weight:700;padding:8px;border-radius:8px;margin-bottom:12px}
#banner.alarm{font-size:44px;background:#da3633;color:#fff;animation:blink 1s steps(2) infinite}
@keyframes blink{50%{background:#6e1b1b}}
#msgs{font-size:20px;color:#8b949e;white-space:pre-line}
#cmds{background:#161b22;border-radius:12px;padding:16px;margin-bottom:16px}
.btns{display:flex;flex-wrap:wrap;gap:12px;margin:8px 0}
.btns button{font-size:28px;font-weight:700;padding:14px 22px;border:0;border-radius:10px;cursor:pointer;color:#fff;background:#30363d}
.btns button.go{background:#1f6feb}.btns button.stop{background:#9e6a03}
.btn{flex:1 1 220px;max-width:340px}.btn button{width:100%}
.what{font-size:17px;color:#c9d1d9;margin-top:6px;line-height:1.3}
#last{font-size:26px;font-weight:600;color:#f0883e;min-height:32px}
.keys{font-size:20px;color:#8b949e}
.note{font-size:18px;color:#8b949e;margin-top:8px}
</style></head><body>
<div id="banner"></div>
<div id="cmds"><h2>Commands (button or key + Enter in the terminal)</h2>
 <div class="btns">
  <div class="btn"><button onclick="cmd('a')">a: ESP takes control</button>
   <div class="what">Asks the ESP to send the PC's sticks to the FC (the --mask). First press it
   after SA arms and SD LED is off. Never arms the motors: SA does.</div></div>
  <div class="btn"><button class="go" onclick="cmd('t 1.0')">t: take off to 1.0 m</button>
   <div class="what">Turns ALTHOLD + POS HOLD on, waits for the FC (1 s at most), climbs at 20 cm/s to 1.0 m,
   holds there for the hold time, then lands by itself. Only from the ground. Refused unless a was pressed,
   SA armed, SD LED off, the height sensor reads 5 cm or less, the FC altitude is near 0 and the battery is above --min-battery.</div></div>
  <div class="btn"><button onclick="cmd('h')">h: hold here</button>
   <div class="what">Stops climbing or landing: the FC altitude target stops moving (it can be up to 50 cm
   from the drone, which then goes on to it) and POS HOLD keeps the position
   (throttle centre, HOLD on), with no automatic landing. Pushed, it goes back.</div></div>
  <div class="btn"><button class="go" onclick="cmd('l')">l: land</button>
   <div class="what">Descends at 20 cm/s until the height sensor reads 2 cm for 1 s, then LANDED: the land stick with
   HOLD on until SA. The pilot disarms with SA as soon as it is on the floor.</div></div>
  <div class="btn"><button class="stop" onclick="cmd('k')">k: stop sending</button>
   <div class="what">The PC stops sending (red alarm). In the air (HOLD on) the ESP holds the
   drone where it is after 0.25 s: the pilot turns SD LED on and lands (also on the floor, until SA).
   Only after throttle low (before t) does the ESP send throttle low. While armed, k must be pressed twice within 3 s.
   To send again: q in the terminal, start the program again.</div></div>
 </div>
 <div class="keys">Order: 1) SD LED ON, SA arms &nbsp; 2) SD LED OFF (PC) &nbsp; 3) a &nbsp; 4) t &nbsp; 5) l &nbsp;|&nbsp;
 SD LED ON = radio flies again &nbsp;|&nbsp; SA = disarm, always. &nbsp; q (quit) only in the terminal.</div>
 <div>Last answer: <span id="last">-</span></div>
</div>
<div class="grid">
<div class="card"><h2>Height (rangefinder)</h2>
 <div class="row"><div class="hbar"><div class="hfill" id="hfill"></div><div class="htarget" id="htarget"></div></div>
 <div><div class="big" id="height">-</div><div class="mid">target <span id="target">-</span></div>
 <div class="row">FC estimate <span id="alt">-</span></div><div class="row">vario <span id="vario">-</span></div>
 <div class="mid">phase: <span id="phase">-</span></div>
 <div class="row">lands by itself in <span id="landin">-</span></div></div></div>
 <div class="note" id="sticks">-</div></div>
<div class="card"><h2>Modes</h2><div class="lights" id="modes"></div>
 <h2 style="margin-top:16px">Switches</h2>
 <div class="row">SD <span class="light" id="sd">?</span> SA <span class="light" id="sa">?</span></div></div>
<div class="card"><h2>Throttle: PC sends / FC uses</h2>
 <table><tr><td></td><td>PC sends</td><td>FC uses</td></tr>
 <tr><td>throttle</td><td class="mid" id="pcthr">-</td><td class="mid" id="fcthr">-</td></tr>
 <tr><td>HOLD (AUX3)</td><td class="mid" id="pchold">-</td><td class="mid" id="fcaux3">-</td></tr></table>
 <div class="note">Props off: the motors can stay high while the drone is held still
 (PID I-term and airmode wind up). Judge the stick by "FC uses", not by the motor sound.</div></div>
<div class="card"><h2>Motors</h2><div class="motors" id="motors"></div>
 <div class="row"><span id="fb">-</span><span id="lr">-</span></div></div>
<div class="card"><h2>Attitude and debug</h2><table>
 <tr><td>roll</td><td id="roll">-</td><td>pitch</td><td id="pitch">-</td></tr>
 <tr><td>debug</td><td colspan="3" id="debug">-</td></tr></table></div>
<div class="card"><h2>Battery</h2><div class="row"><span class="mid" id="vbat">-</span>
 <span class="mid" id="amps">-</span><span class="mid" id="mah">-</span></div></div>
<div class="card"><h2>Link</h2><table id="link"></table></div>
<div class="card"><h2>Messages</h2><div id="msgs"></div></div>
</div>
<script>
const MOTOR_NAMES=["1 rear R","2 front R","3 rear L","4 front L"];
function $(id){return document.getElementById(id);}
function cm(v){if(v===null||v===undefined||v<1)return "-";return (v/100).toFixed(2)+" m";}
function signedM(v){if(v===null||v===undefined)return "-";return (v/100).toFixed(2)+" m";}
const MODE_NAMES=["ARMED","ANGLE","ALTHOLD","POSHOLD","OVERRIDE","FAILSAFE"];
function setLight(el,text,cls){el.textContent=text;el.className="light "+cls;}
function arrow(v,pos,neg){if(Math.abs(v)<5)return "level";return (v>0?pos:neg)+" +"+Math.abs(v).toFixed(0);}
// Owner decision 2026-12-10 (#236): on a lost link the ESP holds the drone
// where it is until the pilot takes over; the pilot flips SD and lands.
const TAKEOVER="LINK LOST - PILOT TAKES OVER: SD to pilot (LED on), then land";
function show(d){
 const fc=d.fc,st=d.state,pc=d.pc,ln=d.link;
 $("phase").textContent=d.phase+" ("+(d.where||"ground/air ?")+")";$("target").textContent=cm(d.target_cm);
 $("landin").textContent=d.land_in_s===null?"-":d.land_in_s.toFixed(0)+" s";$("sticks").textContent=d.sticks;
 const scale=d.target_max_cm+50;
 $("htarget").style.bottom=(100*d.target_cm/scale)+"%";
 let banner="",bcls="bad";
 const failsafe=st&&st.esp_state==="LINK_FAILSAFE";
 if(d.alarm){banner=d.alarm;bcls="alarm";}
 else if(!ln.tele_fresh||failsafe){banner=TAKEOVER;bcls="alarm";}
 else if(!ln.sending){banner="SETPOINT STOPPED (k): "+TAKEOVER;bcls="alarm";}
 else if(d.notice){banner=d.notice;bcls="bad";}
 else{banner="link OK";bcls="on";}
 $("banner").textContent=banner;$("banner").className=bcls;
 if(fc){
  $("height").textContent=cm(fc.range_cm);
  const h=Math.max(0,Math.min(scale,fc.range_cm));
  $("hfill").style.height=(100*h/scale)+"%";
  $("alt").textContent=signedM(fc.alt_cm);$("vario").textContent=(fc.vario_cms/100).toFixed(2)+" m/s";
  const ml=$("modes");ml.innerHTML="";
  for(const [k,v] of Object.entries(fc.modes)){
   const s=document.createElement("span");let cls="";
   if(v&&k==="FAILSAFE")cls="bad";else if(v)cls="on";
   s.className="light "+cls;s.textContent=k;ml.appendChild(s);}
  setLight($("sd"),fc.sd,fc.sd.startsWith("PC")?"on":"warn");
  setLight($("sa"),fc.sa,fc.sa==="ARM"?"bad":"");
  $("fcthr").textContent=fc.throttle_us+" us";$("fcaux3").textContent=fc.aux3_us+" us";
  const mo=$("motors");mo.innerHTML="";
  fc.motor.forEach((v,i)=>{const w=document.createElement("div");
   const p=Math.max(0,Math.min(100,(v-1000)/10));
   w.innerHTML='<div class="m"><div class="mf" style="height:'+p+'%"></div></div><div class="ml">'+MOTOR_NAMES[i]+'<br>'+v+'</div>';
   mo.appendChild(w);});
  $("fb").textContent="front-back: "+arrow(fc.balance.front_minus_back,"front","back");
  $("lr").textContent="left-right: "+arrow(fc.balance.left_minus_right,"left","right");
  $("debug").textContent=fc.debug.join("  ");
  $("amps").textContent=fc.amps.toFixed(2)+" A";$("mah").textContent=fc.mah+" mAh";
 }
 else{
  // No telemetry: never leave old values on screen
  $("height").textContent="-";$("hfill").style.height="0%";
  $("alt").textContent="-";$("vario").textContent="-";
  const ml=$("modes");ml.innerHTML="";
  for(const k of MODE_NAMES){const s=document.createElement("span");
   s.className="light";s.textContent=k+" ?";ml.appendChild(s);}
  setLight($("sd"),"?","");setLight($("sa"),"?","");
  $("fcthr").textContent="-";$("fcaux3").textContent="-";
  $("motors").innerHTML="";$("fb").textContent="-";$("lr").textContent="-";
  $("debug").textContent="-";$("amps").textContent="-";$("mah").textContent="-";
 }
 if(pc){$("pcthr").textContent=pc.throttle_us+" us";$("pchold").textContent=pc.hold?"ON (2000)":"off (1500)";}
 else{$("pcthr").textContent="nothing";$("pchold").textContent="-";}
 if(st){$("roll").textContent=st.roll_deg.toFixed(1)+" deg";$("pitch").textContent=st.pitch_deg.toFixed(1)+" deg";
  $("vbat").textContent=st.vbat.toFixed(2)+" V";}
 const rows=[["ESP state",st?st.esp_state:"-"],["override_active",st?st.override_active:"-"],
  ["FC alive",ln.fc_alive===null?"?":(ln.fc_alive?"yes":"LOST")],
  ["telemetry age",ln.tele_age_s===null?"never":ln.tele_age_s+" s"],
  ["STATE age",ln.state_age_s===null?"never":ln.state_age_s+" s"],
  ["FC data max age",fc?fc.max_age_ms+" ms":"-"],
  ["telemetry /s",ln.tele_per_s],["SETPOINT /s",ln.setpoints_per_s],
  ["session",ln.session_open?"open":"none"]];
 $("link").innerHTML=rows.map(r=>"<tr><td>"+r[0]+"</td><td>"+r[1]+"</td></tr>").join("");
 $("msgs").textContent=d.messages.join("\\n");
 $("last").textContent=d.messages.length?d.messages[d.messages.length-1]:"-";
}
async function cmd(line){
 try{const r=await fetch("/cmd",{method:"POST",headers:{"Content-Type":"application/json","X-PC-Hold":"1"},body:JSON.stringify({line:line})});
  if(!r.ok)$("last").textContent="button refused by the page server: "+r.status;}
 catch(e){$("last").textContent="button not sent: the program is not running";}
}
async function poll(){
 try{const r=await fetch("/data.json",{cache:"no-store"});show(await r.json());}
 catch(e){$("banner").textContent="PAGE LOST THE PROGRAM: "+TAKEOVER;$("banner").className="alarm";}
}
setInterval(poll,100);
</script></body></html>
"""


class Shared:
    """The latest data.json text, written by the loop, read by the server."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.text = "{}"

    def set(self, data: dict) -> None:
        text = json.dumps(data)
        with self.lock:
            self.text = text

    def get(self) -> str:
        with self.lock:
            return self.text


class Commands:
    """Command lines from the page buttons, for the loop (same as the keys)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.lines: list[str] = []

    def put(self, line: str) -> None:
        with self.lock:
            self.lines.append(line)

    def take(self) -> list[str]:
        with self.lock:
            out = self.lines
            self.lines = []
        return out


# The page buttons may send only these lines. `q` stays on the keyboard.
PAGE_COMMANDS = ("a", "t", "h", "l", "k")
# A custom header: a page from another site cannot add it to a request to
# 127.0.0.1 without a CORS preflight, which this server never accepts.
COMMAND_HEADER = "X-PC-Hold"


def page_command(body: bytes) -> str | None:
    """The command line in a POST /cmd body, or None if it is not allowed.
    Example: b'{"line": "t 1.0"}' -> "t 1.0"; b'{"line": "q"}' -> None."""
    try:
        data = json.loads(body.decode())
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    line = data.get("line")
    if not isinstance(line, str) or len(line) > 20:
        return None
    words = line.split()
    if not words or words[0] not in PAGE_COMMANDS:
        return None
    return " ".join(words)


def start_page(shared: Shared, port: int, commands: Commands) -> ThreadingHTTPServer:
    """The live page on 127.0.0.1 only (stdlib, no downloads)."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path != "/cmd" or self.headers.get(COMMAND_HEADER) != "1":
                self.send_error(403)
                return
            size = int(self.headers.get("Content-Length") or 0)
            line = page_command(self.rfile.read(min(size, 256)))
            if line is None:
                self.send_error(400)
                return
            commands.put(line)
            self.send_response(204)
            self.end_headers()

        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                body = PAGE.encode()
                kind = "text/html; charset=utf-8"
            elif path == "/data.json":
                body = shared.get().encode()
                kind = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:  # quiet: the terminal is for keys
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def load_sticks(fc_diff: str | None) -> tuple[pathlib.Path, Sticks]:
    """The sticks from the --fc-diff file. Raises SystemExit with the reason
    if there is no file, the file fails althold_curve.read_diff's checks, or
    the settings are outside the approved envelope or cannot hold."""
    if fc_diff is None:
        hint = newest_diff(FC_CONFIG_DIR)
        text = "give --fc-diff: the `diff all` dumped from the FC after its last change"
        if hint is not None:
            text += f" (newest here: {hint})"
        raise SystemExit(text)
    path = pathlib.Path(fc_diff)
    try:
        info = althold_curve.read_diff(path)
    except OSError as e:
        raise SystemExit(f"FC settings from {path}: {e}") from e
    if info.problems:
        raise SystemExit(f"FC settings from {path}: " + "; ".join(info.problems))
    try:
        sticks = make_sticks(info.settings, info.debug_mode)
    except ValueError as e:
        raise SystemExit(f"FC settings from {path}: {e}") from e
    return path, sticks


def run(args) -> None:
    t0 = time.monotonic()
    live = Live()
    diff_path, sticks = load_sticks(args.fc_diff)
    if not confirm_settings(diff_path, sticks):
        raise SystemExit("not confirmed: nothing sent")
    pilot = HoldPilot(args.min_battery, sticks, args.hold_s)
    path = csv_path(time.time())
    path.parent.mkdir(parents=True, exist_ok=True)
    events = EventLog(open(events_path(path), "w"))

    def say(text: str) -> None:
        for line in text.splitlines():
            ground_link.log(t0, line)
            t_s = time.monotonic() - t0
            live.note(t_s, line)
            events.write(t_s, line)

    for line in run_header(diff_path, sticks, args):
        say(line)

    link = HoldLink(load_psk())
    tcp, reader, early = connect(args, link, t0)
    live.session_open = True
    for frame in early:
        say(link.describe_tcp(frame))
    shared = Shared()
    commands = Commands()
    server = start_page(shared, args.http_port, commands)
    say(f"live page: http://127.0.0.1:{args.http_port}")
    csv_log = CsvLog(open(path, "w", newline=""), say)
    csv_log.write(CSV_HEADER)
    say(f"CSV log: {path}, events: {events_path(path)}")
    print(__doc__.split("\n\n")[2], flush=True)

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setblocking(False)
    dest = (args.host, args.port)
    stdin = Stdin()
    tele_rate = RateMeter()
    sp_rate = RateMeter()
    next_sp = time.monotonic()
    next_page = 0.0
    next_print = 0.0
    next_flush = 0.0
    live.state_t = time.monotonic()  # grace period right after the handshake
    udp_error = ""
    pending = None
    next_reconnect = 0.0

    def send_tcp(frame: bytes, what: str) -> None:
        if tcp is None:
            say(f"not sent ({what}): no TCP")
            return
        try:
            tcp.sendall(frame)
            say(f"sent {what}")
        except OSError as e:
            say(f"TCP send failed ({what}): {e}")

    link_was_ok = False
    errors = LoopErrors(say)
    try:
        while True:
            # Any error in one pass is logged and the loop goes on: a crash
            # would stop the SETPOINT stream (the ESP's link failsafe).
            try:
                now = time.monotonic()
                if now >= next_sp:
                    inp_now = live.inputs(now)
                    link_ok = link_is_ok(inp_now)
                    if link_was_ok and not link_ok:
                        say(TAKEOVER_TEXT)
                    link_was_ok = link_ok
                    cmd, said = pilot.step(inp_now, now)
                    where_change = pilot.take_where_change()
                    if where_change:
                        say(where_change)
                    if said:
                        say(said)
                    live.last_cmd = cmd
                    live.sending = cmd is not None
                    if cmd is not None:
                        try:
                            udp.sendto(link.hold_setpoint(cmd), dest)
                            sp_rate.tick(now)
                            udp_error = ""
                        except OSError as e:
                            if str(e) != udp_error:
                                say(
                                    f"UDP send failed: {e} (the drone sees a link loss)"
                                )
                                udp_error = str(e)
                    next_sp += 1 / args.rate
                    if next_sp < now:
                        next_sp = now + 1 / args.rate
                socks = [udp] + [x for x in (tcp,) if x is not None]
                if stdin.open:
                    socks.append(stdin.fd)
                wait = max(0.0, min(next_sp - time.monotonic(), 0.02))
                ready, _, _ = select.select(socks, [], [], wait)
                if udp in ready:
                    try:
                        while True:
                            msg = link.telemetry(udp.recv(512))
                            got = time.monotonic()
                            if isinstance(msg, FcTelemetry):
                                live.tele, live.tele_t = msg, got
                                tele_rate.tick(got)
                            elif isinstance(msg, FcHealth):
                                live.health, live.health_t = msg, got
                            elif isinstance(msg, State):
                                live.state, live.state_t = msg, got
                    except (BlockingIOError, ConnectionRefusedError):
                        pass
                if tcp is not None and tcp in ready:
                    try:
                        data = tcp.recv(4096)
                        frames = reader.feed(data)
                    except BlockingIOError:
                        data, frames = None, []
                    except (OSError, ValueError) as e:
                        data, frames = b"", []
                        say(f"TCP error: {e}")
                    if data == b"":
                        say("TCP closed: the session continues on UDP only (ADR-005)")
                        tcp.close()
                        tcp = None
                    for frame in frames:
                        say(link.describe_tcp(frame))
                now = time.monotonic()
                # A lost session is reopened with the pilot idle; ARM stays the
                # operator's `a` (REQ-SAF-023). Not after `k`, which is on purpose.
                esp_state = None
                if live.state is not None:
                    esp_state = live.state.esp_state
                if (
                    pending is None
                    and live.sending
                    and needs_new_session(
                        now - live.state_t, tcp is not None, esp_state
                    )
                    and now >= next_reconnect
                ):
                    next_reconnect = now + ground_link.RECONNECT_EVERY_S
                    pending = Handshake(dest, HoldLink(link.psk), 1.0, t0)
                    live.session_open = False
                if pending is not None:
                    pending.poll(time.monotonic())
                    if pending.done:
                        if pending.result is not None:
                            fresh = pending.link
                            new_tcp, new_reader, early = pending.result
                            for frame in early:
                                say(fresh.describe_tcp(frame))
                            if tcp is not None:
                                tcp.close()
                            last_seen = live.inputs(time.monotonic())
                            link, tcp, reader = fresh, new_tcp, new_reader
                            live.state, live.health, live.tele = None, None, None
                            live.state_t = time.monotonic()
                            live.session_open = True
                            said = pilot.on_new_session(last_seen)
                            if said:
                                say(said)
                        pending = None
                if now >= next_page:
                    live.tele_per_s = tele_rate.rate(now)
                    live.setpoints_per_s = sp_rate.rate(now)
                    shared.set(build_data(live, pilot, now))
                    row_events = live.take_events()
                    csv_log.write(csv_row(now - t0, live, pilot, now, row_events))
                    if now >= next_flush:
                        csv_log.flush()
                        next_flush = now + 1.0
                    next_page = now + 0.1
                if now >= next_print:
                    height = "-"
                    if (
                        live.tele is not None
                        and live.tele.range_cm >= RANGE_MIN_VALID_CM
                    ):
                        height = f"{live.tele.range_cm} cm"
                    thr = "nothing"
                    if live.last_cmd is not None:
                        thr = f"{live.last_cmd.throttle_us} us hold={int(live.last_cmd.hold)}"
                    ground_link.log(
                        t0,
                        f"{pilot.phase} height={height} target={pilot.target_cm} cm sends {thr}",
                    )
                    next_print = now + args.print_every
                lines = [("page", line) for line in commands.take()]
                if stdin.open and stdin.fd in ready:
                    lines += [("key", line) for line in stdin.lines()]
                for source, line in lines:
                    words = line.split()
                    if not words:
                        continue
                    key = words[0]
                    if source == "page":
                        say(f"page button: {line}")
                    inp = live.inputs(time.monotonic())
                    try:
                        not_yet = None
                        if key in ("k", "q"):
                            not_yet = pilot.stop_needs_repeat(
                                key, inp, time.monotonic()
                            )
                        if not_yet is not None:
                            say(not_yet)
                        elif key == "a":
                            send_tcp(
                                link.arm(args.mask),
                                f"ARM_CONTROL_REQUEST mask {args.mask}",
                            )
                        elif key == "t":
                            target = parse_target(words)
                            say(pilot.takeoff(target, inp, time.monotonic()))
                        elif key == "h":
                            say(pilot.hold_here(inp))
                        elif key == "l":
                            say(pilot.land(inp, time.monotonic()))
                        elif key == "k":
                            say(pilot.stop())
                        elif key == "q":
                            summary = pilot.hover.summary(pilot.sticks.debug_mode)
                            if summary is not None:
                                say(summary)
                            send_tcp(link.tcp(MsgType.BYE, encode_u8_payload(0)), "BYE")
                            return
                        else:
                            say(f"unknown key {key!r} (a t h l k q)")
                    except ValueError as e:
                        # A typo must never end the program: the ESP would fail safe.
                        say(f"bad command {line.strip()!r}: {e}")
            except Exception as e:
                errors.report(e)
                time.sleep(0.005)  # never spin if the same error repeats
    finally:
        csv_log.close()
        events.close()
        server.shutdown()


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--host", default="192.168.4.1")
    p.add_argument("--port", type=int, default=5759)
    p.add_argument("--rate", type=float, default=50.0, help="SETPOINT rate in Hz")
    p.add_argument(
        "--mask",
        type=int,
        default=111,
        help="override mask sent with ARM (contract: 111 = all but SA and SD)",
    )
    p.add_argument(
        "--min-battery",
        type=float,
        default=MIN_BATTERY_V,
        help="take-off refused below this battery voltage (V)",
    )
    p.add_argument(
        "--fc-diff",
        default=None,
        help="the FC's `diff all` file, dumped after its last change: the sticks "
        "are computed from it (required; checked and confirmed at start)",
    )
    p.add_argument(
        "--hold-s",
        type=float,
        default=HOLD_DEFAULT_S,
        help="seconds to hold at the target before landing by itself",
    )
    p.add_argument("--http-port", type=int, default=8080, help="live page port")
    p.add_argument(
        "--print-every", type=float, default=1.0, help="status line period in s"
    )
    run(p.parse_args())


if __name__ == "__main__":
    main()
