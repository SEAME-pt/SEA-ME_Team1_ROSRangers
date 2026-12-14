#!/usr/bin/env python3
"""PC take-off and hold through the ESP gateway (#236): bench ground program.

With SD at ground control (radio LED off) the PC flies: `t` climbs to the
target height with Betaflight ALTHOLD + POS HOLD on (SETPOINT.flags HOLD), then
holds it with the throttle stick at centre. With SD at the pilot (LED on) only
the radio flies. SA (the arm switch) always stays on the radio.

    a        ARM_CONTROL_REQUEST with --mask (operator action only, REQ-SAF-023)
    t [M]    take off to M metres (default 1.0, max 1.5); refused unless the FC
             is armed by SA, the override is active (SD at ground control),
             the rangefinder reads, and the battery is above --min-battery
    h        hold here: throttle centre, HOLD on
    l        land: descend slowly to 0.15 m (or still on the ground for 2 s),
             then throttle low, HOLD off

Starting, and after a new session, it holds (throttle centre, HOLD on) until
fresh telemetry shows the drone on the ground: a new `a` never cuts the
throttle in the air.
    k        stop sending SETPOINT: the ESP's link failsafe starts after
             250 ms; with HOLD on it holds until the pilot takes over
    q        BYE, then quit

Live page: http://127.0.0.1:8080 (only on this PC). Every 0.1 s a CSV row goes
to results/pc_hold_<date>_<time>.csv.

Safety: props off on the bench first, drone lifted by hand, FC not on USB.
Two people, a finger on SA (Safety Rules #15, #18). The radio always wins.
This program never sends ARM by itself.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import pathlib
import select
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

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
    EspState,
    FcHealth,
    State,
    decode_fc_health,
    decode_state,
    encode_u8_payload,
)
from sd_protocol.setpoint import Setpoint, encode_setpoint  # noqa: E402

# ---------- FC_TELEMETRY (0x82, contract §3) ----------
# The Python twin gets FcTelemetry in the same change (#236). Until it has it,
# a local decode of the same 48-byte layout stands in: TELEMETRY_FALLBACK says
# which one is used. Note: without the twin's change the Receiver refuses 0x82,
# so on the drone no telemetry arrives and every take-off is refused.
try:
    from sd_protocol.messages import FcTelemetry, decode_fc_telemetry  # noqa: E402
    from sd_protocol.setpoint import SETPOINT_FLAG_HOLD  # noqa: E402

    TELEMETRY_FALLBACK = False
except ImportError:
    TELEMETRY_FALLBACK = True
    SETPOINT_FLAG_HOLD = 0x01  # SETPOINT.flags bit 0 (spec v1.7): AUX3 = 2000 us

    FC_TELEMETRY_SIZE = 48
    # range_cm, alt_cm, vario_cms, rc[8], motor[4], debug[4], amperage_ca,
    # mah_drawn, modes, reserved, max_age_ms
    _FC_TELEMETRY = struct.Struct("<hih8H4H4hhHBBH")

    @dataclass(frozen=True)
    class FcTelemetry:
        range_cm: int
        alt_cm: int
        vario_cms: int
        rc: tuple
        motor: tuple
        debug: tuple
        amperage_ca: int
        mah_drawn: int
        modes: int
        max_age_ms: int

    def decode_fc_telemetry(payload: bytes):
        """Fallback decode of FC_TELEMETRY; None for any other size."""
        if len(payload) != FC_TELEMETRY_SIZE:
            return None
        v = _FC_TELEMETRY.unpack(payload)
        return FcTelemetry(
            range_cm=v[0],
            alt_cm=v[1],
            vario_cms=v[2],
            rc=tuple(v[3:11]),
            motor=tuple(v[11:15]),
            debug=tuple(v[15:19]),
            amperage_ca=v[19],
            mah_drawn=v[20],
            modes=v[21],
            max_age_ms=v[23],
        )


FC_TELEMETRY_TYPE = getattr(MsgType, "FC_TELEMETRY", 0x82)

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
# With HOLD on, Betaflight 2026.6.2 reads the throttle stick as a climb rate
# (src/main/flight/alt_hold_multirotor.c, altHoldUpdateTargetAltitude):
#   1. the stick goes through the throttle curve (fc/rc.c: min_check 1050,
#      thr_mid 50, thr_hover 30, thr_expo 80) and becomes rcCommand;
#   2. the rest band is around ap_hover_throttle 1300 with alt_hold_deadband
#      40 %: rcCommand 1300 - 0.4 x 300 = 1180 up to 1300 + 0.4 x 700 = 1580;
#   3. outside the band the rate grows linearly to alt_hold_climb_rate 30
#      (dm/s) = 300 cm/s at rcCommand 2000 (or 1000 for the descent).
# Worked example, climb: stick 1825 -> rcCommand 1611 (curve) ->
# (1611 - 1580) / (2000 - 1580) = 0.074 x 300 = +22 cm/s.
# Descent: stick 1225 -> rcCommand 1166 -> (1166 - 1000) / (1180 - 1000) - 1
# = -0.078 x 300 = -23 cm/s. Stick 1500 -> rcCommand 1297: inside the band.
# The FC moves its altitude TARGET at that rate while the stick is outside the
# band, even before the drone leaves the ground; the target then holds when
# the stick comes back to the band.
THROTTLE_CENTRE_US = 1500  # inside the band: hold the height
CLIMB_STICK_US = 1825  # FC target rises 22 cm/s (worked example above)
LAND_STICK_US = 1225  # FC target falls 23 cm/s
THROTTLE_LOW_US = 1000

TARGET_DEFAULT_M = 1.0
TARGET_MAX_M = 1.5
TARGET_MIN_M = 0.3
# range_cm below this is "no reading": -1 is the ESP's "never received", and a
# Betaflight built without USE_RANGEFINDER answers MSP_SONAR_ALTITUDE with 0.
# The MTF-02P's own minimum is above 0 (it read 1 cm on the ground, 2026-12-09).
RANGE_MIN_VALID_CM = 1
REACHED_MARGIN_CM = 5  # range_cm >= target - 5 cm: reached, hold
LAND_DONE_CM = 15  # landing ends at 0.15 m: throttle low, HOLD off
TELEMETRY_LOSS_S = 0.5  # no FC_TELEMETRY message for this long: stop climbing

# Climb (review of #236). Any of these ends the climb in hold.
CLIMB_RATE_CMS = 22  # FC target rate at CLIMB_STICK_US (worked example above)
LAND_RATE_CMS = 23  # FC target rate at LAND_STICK_US
# Climb time: the FC target reaches the goal after (target - start) / 22 cm/s.
# Example: on the ground (1 cm), target 100 cm: 99 / 22 = 4.5 s. Then the
# stick goes back to centre and Betaflight takes the drone to its target, even
# if the drone is still on its way (it lags the target) or left the ground late.
CLIMB_TIME_MIN_S = 1.0
# Left the ground: the reading rose LIFTOFF_CM above the reading at `t`.
# Before that, no progress check: the motors spin up and ALTHOLD's I-term
# builds, which can take a few seconds with props.
LIFTOFF_CM = 10
# After lift-off the height must rise by PROGRESS_MIN_CM every
# PROGRESS_WINDOW_S: a frozen or stuck rangefinder never lets the climb go on.
# At 22 cm/s, 1.5 s is 33 cm, so 3 cm is far below a real climb.
PROGRESS_MIN_CM = 3
PROGRESS_WINDOW_S = 1.5
OVERSHOOT_CM = 20  # range_cm or alt_cm above target + 20 cm: hold at once

# Landing limits. Same budget rule as the climb, from the height at `l`.
LAND_TIMEOUT_MIN_S = 4.0
# Ground check: a rangefinder at rest on the ground may read more than
# LAND_DONE_CM. Below LAND_GROUND_MAX_CM, a height that has not fallen by
# LAND_FALL_MIN_CM for LAND_STILL_S with |vario| <= LAND_VARIO_STILL_CMS is
# the ground: landed. Above LAND_GROUND_MAX_CM it is never taken as the
# ground (a drone holding in the air also stops falling): the timeout holds.
LAND_GROUND_MAX_CM = 30
LAND_FALL_MIN_CM = 2
LAND_STILL_S = 2.0
LAND_VARIO_STILL_CMS = 5
# 4S LiPo (Safety Rules glossary): 3.5 V per cell at rest, 4 x 3.5 = 14.0 V.
MIN_BATTERY_V = 14.0
FC_RC_THROTTLE = 3  # index of the throttle in MSP_RC (roll, pitch, yaw, throttle)
SD_GROUND_MAX_US = 1300  # rc[7] below this: SD at ground control (LED off)
SA_ARM_MIN_US = 1700  # rc[4] from this up: SA in the ARM position

SETTLE = "settle"  # just started or a new session: airborne unknown, holding
IDLE = "idle"
TAKEOFF = "takeoff"
HOLD = "hold"
LAND = "land"
STOPPED = "stopped"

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
CLIMB = Command(mode=1, throttle_us=CLIMB_STICK_US, hold=True)
DESCEND = Command(mode=1, throttle_us=LAND_STICK_US, hold=True)


@dataclass
class Inputs:
    """The latest messages from the ESP and how old they are (s)."""

    tele: FcTelemetry | None = None
    tele_age_s: float = 1e9
    state: State | None = None
    state_age_s: float = 1e9


def mode_on(tele, name: str) -> bool:
    bit = MODE_BITS[name]
    return (tele.modes >> bit) & 1 == 1


# Owner decision 2026-12-10 (#236): on a lost link the ESP holds the drone
# where it is until the pilot takes over (SD to pilot), and the pilot lands.
TAKEOVER_TEXT = "LINK LOST - PILOT TAKES OVER: SD to pilot (LED on), then land"


def link_is_ok(inp: Inputs) -> bool:
    """Fresh FC_TELEMETRY and the ESP not in LINK_FAILSAFE."""
    if not telemetry_fresh(inp):
        return False
    if inp.state is not None and inp.state.esp_state == EspState.LINK_FAILSAFE:
        return False
    return True


def telemetry_fresh(inp: Inputs) -> bool:
    """An FC_TELEMETRY message arrived within TELEMETRY_LOSS_S.

    FC_TELEMETRY.max_age_ms is not used: it is the age of the OLDEST value in
    the message, so a slow or missing value the logic does not need (debug,
    current, mAh) would block or stop a climb. The values the logic needs
    carry their own "not received": range_cm is -1 or 0 (refused as no reading)
    and modes is 0 (refused as not armed, no override). A rangefinder that
    freezes while the messages keep coming is caught by the climb's
    progress check (PROGRESS_MIN_CM in PROGRESS_WINDOW_S)."""
    if inp.tele is None:
        return False
    return inp.tele_age_s < TELEMETRY_LOSS_S


def flight_refusals(inp: Inputs) -> list[str]:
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
    if inp.tele.range_cm < RANGE_MIN_VALID_CM:
        out.append("no rangefinder reading")
    return out


def takeoff_refusals(inp: Inputs, min_battery_v: float) -> list[str]:
    """flight_refusals plus the battery. The battery is checked only at `t`:
    under load the voltage sags, and a sag must not stop a climb midway."""
    out = flight_refusals(inp)
    if inp.state is None:
        out.append("no STATE: battery unknown")
    else:
        volts = inp.state.vbat / 100
        if volts < min_battery_v:
            out.append(f"battery {volts:.2f} V below {min_battery_v:.2f} V")
    return out


def parse_target(words: list[str]) -> float:
    """`t [M]`: target in metres, TARGET_MIN_M..TARGET_MAX_M."""
    if len(words) < 2:
        return TARGET_DEFAULT_M
    target = float(words[1])
    if target < TARGET_MIN_M or target > TARGET_MAX_M:
        raise ValueError(f"target must be {TARGET_MIN_M}..{TARGET_MAX_M} m")
    return target


def climb_time_s(target_cm: float, start_cm: float) -> float:
    """How long the climb stick stays up: the FC target then sits at the goal.
    Example: target 100 cm from 1 cm: 99 / 22 = 4.5 s."""
    needed_s = (target_cm - max(start_cm, 0)) / CLIMB_RATE_CMS
    return max(CLIMB_TIME_MIN_S, needed_s)


def land_timeout_s(height_cm: float) -> float:
    """Twice the time the FC target needs to come down from the height at
    `l`, at least LAND_TIMEOUT_MIN_S. Example: 100 / 23 = 4.3 s, x 2 = 8.7 s."""
    needed_s = height_cm / LAND_RATE_CMS
    return max(LAND_TIMEOUT_MIN_S, needed_s * 2)


def on_the_ground(inp: Inputs) -> bool | None:
    """True: surely on the ground; False: maybe airborne; None: unknown.
    A disarmed FC has its motors stopped; an armed one counts as on the
    ground only with a reading at or below LAND_DONE_CM."""
    if not telemetry_fresh(inp):
        return None
    if not mode_on(inp.tele, "ARMED"):
        return True
    reading = inp.tele.range_cm
    if RANGE_MIN_VALID_CM <= reading <= LAND_DONE_CM:
        return True
    return False


class HoldPilot:
    """The take-off / hold / land state machine, without sockets (testable).

    settle   start or new session, airborne unknown: HOLD on, throttle
             centre; idle once fresh telemetry shows the drone on the ground
    idle     neutral (mode 0: throttle low, HOLD off), on the ground only
    takeoff  HOLD on, CLIMB_STICK_US until range_cm >= target - 5 cm or
             the FC target is at the goal (climb_time_s)
    hold     HOLD on, throttle centre
    land     HOLD on, LAND_STICK_US until range_cm <= 15 cm (or the ground
             check), then idle
    stopped  nothing is sent (`k`)

    Any loss of fresh FC_TELEMETRY, a failed check or a climb/landing limit
    while climbing or descending goes to hold: never climb blind, and never
    throttle low in the air. Only `l` (at the ground) leads to idle in flight.
    """

    def __init__(self, min_battery_v: float = MIN_BATTERY_V) -> None:
        self.phase = SETTLE
        self.target_cm = round(TARGET_DEFAULT_M * 100)
        self.min_battery_v = min_battery_v
        self.started = 0.0
        self.timeout_s = 0.0
        self.ref_cm = 0  # last height that showed progress (climb) or a fall (land)
        self.ref_t = 0.0
        self.start_cm = 0  # reading at `t`

    def takeoff(self, target_m: float, inp: Inputs, now: float) -> str:
        if self.phase == STOPPED:
            return "t refused: sending is stopped (k); quit and start again"
        refusals = takeoff_refusals(inp, self.min_battery_v)
        if refusals:
            return "t refused: " + "; ".join(refusals)
        self.target_cm = round(target_m * 100)
        self.phase = TAKEOFF
        self.started = now
        self.start_cm = inp.tele.range_cm
        self.timeout_s = climb_time_s(self.target_cm, self.start_cm)
        self.ref_cm = inp.tele.range_cm
        self.ref_t = now
        return (
            f"take-off to {target_m:.2f} m (HOLD on, throttle {CLIMB_STICK_US} us "
            f"for {self.timeout_s:.1f} s)"
        )

    def hold_here(self, inp: Inputs) -> str:
        if self.phase == STOPPED:
            return "h refused: sending is stopped (k)"
        if self.phase in (TAKEOFF, LAND, HOLD, SETTLE):
            self.phase = HOLD
            return "hold here (throttle centre, HOLD on)"
        # From idle (on the ground) only when the FC flies for the PC
        if not telemetry_fresh(inp):
            return "h refused: no fresh FC_TELEMETRY"
        if not mode_on(inp.tele, "ARMED") or not mode_on(inp.tele, "OVERRIDE"):
            return "h refused: FC not armed or override not active"
        self.phase = HOLD
        return "hold here (throttle centre, HOLD on)"

    def land(self, inp: Inputs, now: float) -> str:
        if self.phase not in (TAKEOFF, HOLD, SETTLE):
            return f"l refused: nothing to land ({self.phase})"
        if not telemetry_fresh(inp) or inp.tele.range_cm < RANGE_MIN_VALID_CM:
            return "l refused: no rangefinder reading to land on (use SA / SD)"
        self.phase = LAND
        self.started = now
        self.timeout_s = land_timeout_s(inp.tele.range_cm)
        self.ref_cm = inp.tele.range_cm
        self.ref_t = now
        return f"landing to {LAND_DONE_CM} cm (throttle {LAND_STICK_US} us)"

    def stop(self) -> str:
        self.phase = STOPPED
        return (
            "SETPOINT stopped: the ESP's link failsafe starts in 250 ms; with HOLD "
            "it holds until the pilot takes over (SD to pilot)"
        )

    def on_new_session(self, last: Inputs) -> str | None:
        """A new session. `last` is what the old session saw last. In the air
        (or unknown) the pilot holds, never idle: the operator's next `a`
        must not cut the throttle (review of #236)."""
        if self.phase == STOPPED:
            return None
        flying = self.phase in (TAKEOFF, HOLD, LAND)
        ground = on_the_ground(last)
        if not flying and ground:
            self.phase = IDLE
            return "new session, on the ground: idle (neutral); type a to ARM again"
        if flying or ground is False:
            self.phase = HOLD
        else:
            self.phase = SETTLE
        return "new session, maybe airborne: holding (throttle centre, HOLD on); type a"

    def step(self, inp: Inputs, now: float) -> tuple[Command | None, str | None]:
        """The command to send now (None: send nothing) and a line to log."""
        if self.phase == STOPPED:
            return None, None
        if self.phase == SETTLE:
            return self._settle(inp)
        if self.phase == IDLE:
            return NEUTRAL, None
        if self.phase == HOLD:
            return HOLD_CENTRE, None
        if self.phase == TAKEOFF:
            return self._climb(inp, now)
        return self._descend(inp, now)

    def _settle(self, inp: Inputs):
        ground = on_the_ground(inp)
        if ground:
            self.phase = IDLE
            return NEUTRAL, "on the ground: idle (neutral)"
        if ground is False:
            self.phase = HOLD
            return HOLD_CENTRE, "maybe airborne: holding (throttle centre, HOLD on)"
        return HOLD_CENTRE, None  # unknown: keep holding until telemetry comes

    def _hold(self, why: str):
        self.phase = HOLD
        return HOLD_CENTRE, why

    def _climb(self, inp: Inputs, now: float):
        refusals = flight_refusals(inp)
        if refusals:
            return self._hold("climb stopped, holding: " + "; ".join(refusals))
        reading = inp.tele.range_cm
        ceiling = self.target_cm + OVERSHOOT_CM
        if reading > ceiling or inp.tele.alt_cm > ceiling:
            return self._hold(
                f"climb stopped, holding: above target + {OVERSHOOT_CM} cm "
                f"(range {reading} cm, FC altitude {inp.tele.alt_cm} cm)"
            )
        if reading >= self.target_cm - REACHED_MARGIN_CM:
            return self._hold(f"target reached ({reading} cm), holding")
        if now - self.started >= self.timeout_s:
            return self._hold(
                f"FC target at {self.target_cm} cm after {self.timeout_s:.1f} s "
                f"(drone at {reading} cm): holding, Betaflight takes it there"
            )
        if reading < self.start_cm + LIFTOFF_CM:
            # Not off the ground yet: the progress window starts at lift-off
            self.ref_cm = reading
            self.ref_t = now
        elif reading >= self.ref_cm + PROGRESS_MIN_CM:
            self.ref_cm = reading
            self.ref_t = now
        elif now - self.ref_t > PROGRESS_WINDOW_S:
            return self._hold(
                f"climb stopped, holding: height not rising ({reading} cm, "
                f"< {PROGRESS_MIN_CM} cm in {PROGRESS_WINDOW_S} s)"
            )
        return CLIMB, None

    def _descend(self, inp: Inputs, now: float):
        if not telemetry_fresh(inp):
            return self._hold("landing stopped, holding: no fresh FC_TELEMETRY")
        reading = inp.tele.range_cm
        if reading < RANGE_MIN_VALID_CM:
            return self._hold("landing stopped, holding: no rangefinder reading")
        if reading <= LAND_DONE_CM:
            self.phase = IDLE
            return NEUTRAL, f"landed ({reading} cm): throttle low, HOLD off"
        if reading <= self.ref_cm - LAND_FALL_MIN_CM:
            self.ref_cm = reading
            self.ref_t = now
        still = abs(inp.tele.vario_cms) <= LAND_VARIO_STILL_CMS
        not_falling = now - self.ref_t >= LAND_STILL_S
        if reading <= LAND_GROUND_MAX_CM and not_falling and still:
            self.phase = IDLE
            return (
                NEUTRAL,
                f"on the ground ({reading} cm, still): throttle low, HOLD off",
            )
        if now - self.started > self.timeout_s:
            return self._hold(
                f"landing not done after {self.timeout_s:.1f} s ({reading} cm): "
                "holding; land with the radio (SD to pilot)"
            )
        return DESCEND, None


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

    def inputs(self, now: float) -> Inputs:
        return Inputs(self.tele, now - self.tele_t, self.state, now - self.state_t)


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
    data = {
        "phase": pilot.phase,
        "target_cm": pilot.target_cm,
        "target_max_cm": round(TARGET_MAX_M * 100),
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
            "telemetry_fallback": TELEMETRY_FALLBACK,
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
)


def csv_row(t_s: float, live: Live, pilot: HoldPilot, now: float) -> list:
    """One CSV row (CSV_HEADER); blank cells for what has not arrived."""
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

    def close(self) -> None:
        try:
            self.fh.close()
        except OSError:
            pass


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
   <div class="what">Asks the ESP to send the PC's sticks to the FC (mask 111). First press it
   after SA arms and SD LED is off. Never arms the motors: SA does.</div></div>
  <div class="btn"><button class="go" onclick="cmd('t 1.0')">t: take off to 1.0 m</button>
   <div class="what">Climbs with ALTHOLD + POS HOLD on, stops at 1.0 m and holds there.
   Refused unless a was pressed, SA armed, SD LED off, the height sensor reads and the battery is above 14.0 V.</div></div>
  <div class="btn"><button onclick="cmd('h')">h: hold here</button>
   <div class="what">Stops climbing or landing and holds the current height and position
   (throttle centre, HOLD on). Pushed, it goes back.</div></div>
  <div class="btn"><button class="go" onclick="cmd('l')">l: land</button>
   <div class="what">Descends slowly to the ground, then throttle low and HOLD off.
   SA disarms after that.</div></div>
  <div class="btn"><button class="stop" onclick="cmd('k')">k: stop sending</button>
   <div class="what">The PC stops sending (red alarm). In the air (HOLD on) the ESP holds the
   drone where it is after 0.25 s: the pilot turns SD LED on and lands. On the ground the ESP sends throttle low.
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
 <div class="mid">phase: <span id="phase">-</span></div></div></div></div>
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
 $("phase").textContent=d.phase;$("target").textContent=cm(d.target_cm);
 const scale=d.target_max_cm+50;
 $("htarget").style.bottom=(100*d.target_cm/scale)+"%";
 let banner="",bcls="bad";
 const failsafe=st&&st.esp_state==="LINK_FAILSAFE";
 if(!ln.tele_fresh||failsafe){banner=TAKEOVER;bcls="alarm";}
 else if(!ln.sending){banner="SETPOINT STOPPED (k): "+TAKEOVER;bcls="alarm";}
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
 if(ln.telemetry_fallback)rows.push(["decode","local fallback"]);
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


def run(args) -> None:
    t0 = time.monotonic()
    live = Live()
    pilot = HoldPilot(args.min_battery)

    def say(text: str) -> None:
        ground_link.log(t0, text)
        live.messages.append(f"[{time.monotonic() - t0:7.1f}] {text}")

    if TELEMETRY_FALLBACK:
        say("sd_protocol has no FcTelemetry yet: local FC_TELEMETRY decode in use")
    link = HoldLink(load_psk())
    tcp, reader, early = connect(args, link, t0)
    live.session_open = True
    for frame in early:
        say(link.describe_tcp(frame))
    shared = Shared()
    commands = Commands()
    server = start_page(shared, args.http_port, commands)
    say(f"live page: http://127.0.0.1:{args.http_port}")
    path = csv_path(time.time())
    path.parent.mkdir(parents=True, exist_ok=True)
    csv_log = CsvLog(open(path, "w", newline=""), say)
    csv_log.write(CSV_HEADER)
    say(f"CSV log: {path}")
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
                    csv_log.write(csv_row(now - t0, live, pilot, now))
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
                        if key == "a":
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
    p.add_argument("--http-port", type=int, default=8080, help="live page port")
    p.add_argument(
        "--print-every", type=float, default=1.0, help="status line period in s"
    )
    run(p.parse_args())


if __name__ == "__main__":
    main()
