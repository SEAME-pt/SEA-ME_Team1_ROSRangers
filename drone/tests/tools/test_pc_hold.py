"""Unit tests of the PC take-off and hold program (drone/tools/bench/pc_hold.py,
#236): the state machine and its checks, the stick values, the page data and
the CSV row. No network, no ESP."""

import dataclasses
import json
import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "bench")
)

import pc_hold  # noqa: E402

from sd_protocol.frame import Header, MsgType, encode_frame  # noqa: E402
from sd_protocol.messages import (  # noqa: E402
    EspState,
    HelloAck,
    Role,
    State,
    Transport,
    encode_hello_ack,
)
from sd_protocol.receiver import Receiver, RxResult  # noqa: E402
from sd_protocol.setpoint import decode_setpoint, setpoint_to_rc  # noqa: E402

PSK = bytes(range(32))
SESSION = 0x01020304

ARMED = 1 << 0
ANGLE = 1 << 1
ALTHOLD = 1 << 2
POSHOLD = 1 << 3
OVERRIDE = 1 << 4
FAILSAFE = 1 << 5


def tele(range_cm=20, modes=ARMED | ANGLE | OVERRIDE, max_age_ms=100, motor=None):
    if motor is None:
        motor = (1100, 1200, 1100, 1200)
    return pc_hold.FcTelemetry(
        range_cm=range_cm,
        alt_cm=range_cm,
        vario_cms=0,
        rc=(1500, 1500, 1500, 1000, 1900, 1500, 1500, 1000),  # throttle stick low
        motor=tuple(motor),
        debug=(1250, 100, 0, 0),
        amperage_ca=250,
        mah_drawn=42,
        modes=modes,
        max_age_ms=max_age_ms,
    )


def state(esp_state=EspState.STREAMING, vbat=1560):
    return State(esp_state, 1, 7, 0, 15, -25, 90, vbat, 0, 0, 0, 0, 0, 0)


def health(armed=1, status_age_ms=50):
    """FC_HEALTH (spec v1.4): armed 0, 1 or ARMED_UNKNOWN."""
    return pc_hold.FcHealth(
        1, armed, 0, status_age_ms, 50, 50, 10, 100, 100, 0, 0, 0, 0, 0, 100, 0
    )


SAME = "same"  # inputs(): FC_HEALTH that agrees with the ARMED bit


def inputs(t=None, s=None, tele_age=0.05, state_age=0.2, h=SAME, health_age=0.1):
    """By default FC_HEALTH agrees with the telemetry's ARMED bit, so a
    message without it is a sure disarm (disarmed_known); h=None: no
    FC_HEALTH (armed state not known)."""
    if t is None:
        t = tele()
    if s is None:
        s = state()
    if h == SAME:
        h = health(t.modes & ARMED)
    return pc_hold.Inputs(t, tele_age, s, state_age, h, health_age)


# ---------- stick values and the FC settings file ----------
# Review of 2026-12-15 (#236): the ids in the comments (R1, E6 ...) are the
# findings each test guards against.

FLYING = ARMED | ANGLE | OVERRIDE | ALTHOLD
STICKS = pc_hold.make_sticks(pc_hold.althold_curve.APPROVED)
AUTOPILOT = pc_hold.make_sticks(pc_hold.althold_curve.APPROVED, "AUTOPILOT_ALTITUDE")
FC_DIR = (
    pathlib.Path(__file__).resolve().parents[3] / "drone/config/betaflight/2026.6.2"
)

APPROVED_DIFF = """# version
# Betaflight / STM32F722 (F722) 2026.6.2

# master
set alt_hold_climb_rate = 5
set alt_hold_deadband = 40
set ap_hover_throttle = 1230
set ap_throttle_max = 1500
set altitude_source = RANGEFINDER_ONLY
set msp_override_channels_mask = 111
set debug_mode = AUTOPILOT_ALTITUDE
set serial_update_rate_hz = 500
{extra}
profile 0

rateprofile 0

# rateprofile 0
set thr_expo = 80
set thr_hover = 30

# restore original rateprofile selection
rateprofile 0
"""


def write_diff(tmp_path, extra="", text=None):
    path = tmp_path / "diff_all_2026-12-15_100000.txt"
    if text is None:
        text = APPROVED_DIFF.format(extra=extra)
    path.write_text(text)
    return path


def refused_start(path, reason):
    try:
        pc_hold.load_sticks(None if path is None else str(path))
    except SystemExit as e:
        assert reason in str(e), str(e)
    else:
        raise AssertionError("accepted")


def test_sticks_for_the_approved_settings():
    # althold_curve: band rcCommand 1138..1538; 1881 -> 1722 (+19.9 cm/s),
    # 1130 -> 1083 (-19.9 cm/s); never faster than 20 cm/s
    assert STICKS.climb.throttle_us == 1881 and STICKS.descend.throttle_us == 1130
    assert 19.9 < STICKS.climb_rate_cms <= 20
    assert 19.9 < STICKS.land_rate_cms <= 20
    assert STICKS.climb.hold and STICKS.descend.hold
    assert "1881 us" in STICKS.describe() and "hover 1230" in STICKS.describe()


def test_settings_above_the_approved_envelope_are_refused():
    # R1/E2: climb rate 30 lets the target lead the drone by 3 m and a
    # mismatched stick climb at 101 cm/s; ap_throttle_max 1900 lifts the cap
    fast = pc_hold.althold_curve.FcThrottleSettings(alt_hold_climb_rate=30)
    strong = pc_hold.althold_curve.FcThrottleSettings(ap_throttle_max=1900)
    for settings, reason in ((fast, "alt_hold_climb_rate 30"), (strong, "1900")):
        try:
            pc_hold.make_sticks(settings)
        except ValueError as e:
            assert reason in str(e) and "approved" in str(e)
        else:
            raise AssertionError(settings)


def test_the_committed_diff_with_the_old_settings_is_refused(tmp_path):
    # R1: the newest committed diff still has mask 8, climb rate 30 and no
    # throttle max. The mask is reported first; with mask 111 the climb rate.
    committed = FC_DIR / "diff_all_2026-12-14_184001.txt"
    refused_start(committed, "msp_override_channels_mask = 8")
    text = committed.read_text().replace(
        "set msp_override_channels_mask = 8",
        "set msp_override_channels_mask = 111\nset debug_mode = AUTOPILOT_ALTITUDE",
    )
    refused_start(write_diff(tmp_path, text=text), "alt_hold_climb_rate 30")


def test_settings_where_the_centre_stick_would_move_are_refused():
    bad = pc_hold.althold_curve.FcThrottleSettings(
        ap_hover_throttle=1700, alt_hold_deadband=10
    )
    try:
        pc_hold.make_sticks(bad)
    except ValueError as e:
        assert "outside the ALTHOLD band" in str(e)
    else:
        raise AssertionError("accepted")


def test_settings_where_althold_never_engages_are_refused():
    late = pc_hold.althold_curve.FcThrottleSettings(airmode_start_throttle_percent=60)
    try:
        pc_hold.make_sticks(late)
    except ValueError as e:
        assert "raised" in str(e)
    else:
        raise AssertionError("accepted")


def test_fc_diff_is_required(tmp_path, monkeypatch):
    # R1, I10: no "newest file" default; the hint names the newest one
    (tmp_path / "diff_all_2026-12-14_184001.txt").write_text("")
    monkeypatch.setattr(pc_hold, "FC_CONFIG_DIR", tmp_path)
    refused_start(None, "give --fc-diff")
    refused_start(None, "diff_all_2026-12-14_184001.txt")
    monkeypatch.setattr(pc_hold, "FC_CONFIG_DIR", tmp_path / "missing")
    refused_start(None, "give --fc-diff")


def test_load_sticks_reads_the_approved_diff(tmp_path):
    path, sticks = pc_hold.load_sticks(str(write_diff(tmp_path)))
    assert sticks.settings == pc_hold.althold_curve.APPROVED
    assert sticks.debug_mode == "AUTOPILOT_ALTITUDE"  # R10/I6
    assert path.name.startswith("diff_all_")


def test_diff_without_autopilot_altitude_is_refused(tmp_path):
    # round 3 R3: without debug[2] nothing sees a wrong diff before lift-off
    full = APPROVED_DIFF.format(extra="")
    other = full.replace("debug_mode = AUTOPILOT_ALTITUDE", "debug_mode = OPTICALFLOW")
    refused_start(write_diff(tmp_path, text=other), "debug_mode = OPTICALFLOW")
    unset = full.replace("set debug_mode = AUTOPILOT_ALTITUDE\n", "")
    refused_start(write_diff(tmp_path, text=unset), "debug_mode = NONE")


def test_a_cut_or_foreign_diff_is_refused(tmp_path):
    # R1: a file cut before the rate profile falls back to Betaflight's
    # default curve (thr_hover 50, thr_expo 0) and gives other sticks
    full = APPROVED_DIFF.format(extra="")
    refused_start(write_diff(tmp_path, text=full.split("profile 0")[0]), "rateprofile")
    refused_start(
        write_diff(tmp_path, text=full.replace("# version\n", "")), "# version"
    )
    no_hover = full.replace("set ap_hover_throttle = 1230\n", "")
    refused_start(write_diff(tmp_path, text=no_hover), "does not set ap_hover_throttle")
    refused_start(tmp_path / "none.txt", "none.txt")  # no such file


def test_a_diff_that_changes_the_stick_another_way_is_refused(tmp_path):
    # E9: rc.c L723-L733 (3D, low-voltage cutoff) are not modelled
    refused_start(write_diff(tmp_path, "set vbat_cutoff_percent = 80"), "vbat_cutoff")
    refused_start(write_diff(tmp_path, "feature 3D"), "3D")


def test_newest_diff_skips_before_files(tmp_path):
    for name in (
        "diff_all_2026-12-10_114904.txt",
        "diff_all_2026-12-14_184001.txt",
        "diff_all_2026-12-15_090000_before.txt",
        "cli_read_2026-12-16_000000.txt",
    ):
        (tmp_path / name).write_text("")
    assert pc_hold.newest_diff(tmp_path).name == "diff_all_2026-12-14_184001.txt"
    assert pc_hold.newest_diff(tmp_path / "missing") is None


def test_confirm_settings_needs_yes(tmp_path):
    # R1: only the operator knows the diff is what the FC has now
    path = write_diff(tmp_path)
    assert pc_hold.confirm_settings(path, STICKS, ask=lambda _: "yes")
    assert not pc_hold.confirm_settings(path, STICKS, ask=lambda _: "y")
    assert not pc_hold.confirm_settings(path, STICKS, ask=lambda _: "")

    def closed(_):
        raise EOFError

    assert not pc_hold.confirm_settings(path, STICKS, ask=closed)


def test_run_header_names_the_diff_and_its_hash(tmp_path):
    # I2: the log says which file and sticks the run flew with
    path = write_diff(tmp_path)
    args = type(
        "Args", (), {"hold_s": 60.0, "min_battery": 14.0, "mask": 111, "rate": 50}
    )
    lines = pc_hold.run_header(path, STICKS, args)
    assert "sha256" in lines[0] and str(path) in lines[0]
    assert "1881 us" in lines[2]


def test_commands_map_to_setpoint_throttle_and_flags():
    assert STICKS.climb.throttle == STICKS.climb.throttle_us - 1000
    assert STICKS.climb.flags == pc_hold.SETPOINT_FLAG_HOLD == 1
    assert pc_hold.HOLD_CENTRE.throttle == 500 and pc_hold.HOLD_CENTRE.mode == 1
    assert pc_hold.NEUTRAL.mode == 0 and pc_hold.NEUTRAL.flags == 0
    assert pc_hold.NEUTRAL.throttle == 0


def test_alarm_texts_tell_the_pilot_to_act_now():
    # R3/E3: without ALTHOLD stick 1500 is below hover: the drone sinks
    assert "WILL SINK" in pc_hold.ALTHOLD_LOST_TEXT
    assert "NOW" in pc_hold.ALTHOLD_LOST_TEXT and "NOW" in pc_hold.SPEED_TEXT
    assert "holding" not in pc_hold.ALTHOLD_LOST_TEXT.lower()


# ---------- take-off checks ----------


def ground(modes=ARMED | ANGLE | OVERRIDE, range_cm=1, alt_cm=0):
    return dataclasses.replace(tele(range_cm=range_cm, modes=modes), alt_cm=alt_cm)


def fly(range_cm, modes=FLYING, **changes):
    return dataclasses.replace(tele(range_cm=range_cm, modes=modes), **changes)


def idle_pilot(min_battery=pc_hold.MIN_BATTERY_V, hold_s=60.0, sticks=STICKS):
    pilot = pc_hold.HoldPilot(min_battery, sticks, hold_s)
    pilot._idle_state()  # the real way into idle: the tracker says ground
    pilot.preflight_ok = True  # a sure disarm seen before this arm
    return pilot


def test_takeoff_is_accepted_when_every_check_passes():
    pilot = idle_pilot()
    said = pilot.takeoff(1.0, inputs(t=ground()), now=10.0)
    assert pilot.phase == pc_hold.ENGAGE, said
    assert pilot.target_cm == 100


def check_refused(inp, reason, min_battery=pc_hold.MIN_BATTERY_V):
    pilot = idle_pilot(min_battery)
    said = pilot.takeoff(1.0, inp, now=0.0)
    assert pilot.phase == pc_hold.IDLE
    assert said.startswith("t refused"), said
    assert reason in said, said


def test_takeoff_refused_without_sa_arm():
    check_refused(inputs(t=ground(modes=OVERRIDE)), "FC not armed")


def test_takeoff_refused_with_sd_at_the_pilot():
    check_refused(inputs(t=ground(modes=ARMED)), "override not active")


def test_takeoff_refused_without_a_rangefinder_reading():
    check_refused(inputs(t=ground(range_cm=-1)), "no rangefinder")


def test_range_zero_is_no_reading():
    # Betaflight without USE_RANGEFINDER answers MSP_SONAR_ALTITUDE with 0
    assert pc_hold.RANGE_MIN_VALID_CM == 1
    check_refused(inputs(t=ground(range_cm=0)), "no rangefinder")


def test_takeoff_refused_on_a_low_battery():
    check_refused(
        inputs(t=ground(), s=state(vbat=1380)), "battery 13.80 V below 14.00 V"
    )


def test_takeoff_refused_without_state():
    # I10
    check_refused(pc_hold.Inputs(ground(), 0.05, None, 1e9), "battery unknown")


def test_takeoff_refused_without_fresh_telemetry():
    check_refused(inputs(t=ground(), tele_age=0.6), "no fresh FC_TELEMETRY")
    check_refused(pc_hold.Inputs(None, 1e9, state(), 0.1), "no fresh FC_TELEMETRY")


def test_takeoff_refused_unless_the_esp_streams():
    check_refused(
        inputs(t=ground(), s=state(esp_state=EspState.SESSION_IDLE)), "not STREAMING"
    )


def test_takeoff_refused_in_fc_failsafe():
    check_refused(inputs(t=ground(modes=ARMED | OVERRIDE | FAILSAFE)), "failsafe")


def test_takeoff_refused_off_the_ground():
    check_refused(inputs(t=ground(range_cm=6, alt_cm=6)), "not on the ground")


def test_takeoff_refused_when_the_fc_altitude_does_not_track_the_mtf():
    # The 2026-12-14 run before seame_min1: MTF 10 cm, FC -12 cm
    check_refused(inputs(t=ground(range_cm=1, alt_cm=-12)), "does not track")
    check_refused(inputs(t=ground(range_cm=1, alt_cm=6)), "does not track")
    pilot = idle_pilot()
    pilot.takeoff(1.0, inputs(t=ground(range_cm=5, alt_cm=-5)), now=0.0)
    assert pilot.phase == pc_hold.ENGAGE  # 5 cm and -5 cm are on the limit


def test_takeoff_refused_while_the_althold_bit_is_still_on():
    # R7/E5: right after a landing the 5 Hz bit can still be on
    check_refused(inputs(t=ground(modes=FLYING)), "still reports ALTHOLD")


def test_takeoff_only_from_idle():
    for phase in (pc_hold.SETTLE, pc_hold.HOLD, pc_hold.TAKEOFF, pc_hold.LAND):
        pilot = idle_pilot()
        pilot.phase = phase
        said = pilot.takeoff(1.0, inputs(t=ground()), now=0.0)
        assert said.startswith("t refused") and "only from the ground" in said
        assert pilot.phase == phase


def test_target_is_bounded():
    assert pc_hold.parse_target(["t"]) == 1.0
    assert pc_hold.parse_target(["t", "1.5"]) == 1.5
    for bad in ("1.6", "0.1", "x"):
        try:
            pc_hold.parse_target(["t", bad])
        except ValueError:
            continue
        raise AssertionError(bad)


# ---------- engage ----------


def engaging_pilot(target=1.0, hold_s=60.0, sticks=STICKS):
    pilot = idle_pilot(hold_s=hold_s, sticks=sticks)
    pilot.takeoff(target, inputs(t=ground()), now=0.0)
    assert pilot.phase == pc_hold.ENGAGE
    return pilot


def climbing_pilot(target=1.0, hold_s=60.0, sticks=STICKS):
    """Climbing since t = 0.2 s from 1 cm, not yet off the ground."""
    pilot = engaging_pilot(target, hold_s, sticks)
    cmd, said = pilot.step(inputs(t=ground(modes=FLYING)), 0.2)
    assert pilot.phase == pc_hold.TAKEOFF, said
    assert cmd == sticks.climb
    return pilot


def lifted_pilot(target=1.0, hold_s=60.0, sticks=STICKS):
    """Off the ground at 12 cm at t = 1.0 s."""
    pilot = climbing_pilot(target, hold_s, sticks)
    cmd, said = pilot.step(inputs(t=fly(12)), 1.0)
    assert cmd == sticks.climb and "lift-off at 12 cm" in said
    return pilot


def test_engage_holds_centre_until_the_fc_reports_althold():
    pilot = engaging_pilot()
    cmd, said = pilot.step(inputs(t=ground()), 0.1)
    assert cmd == pc_hold.HOLD_CENTRE and said is None  # 1500 us: raised and in band
    cmd, said = pilot.step(inputs(t=ground(modes=FLYING)), 0.4)
    assert cmd == STICKS.climb and "ALTHOLD on after 0.4 s" in said
    assert "19.9 cm/s" in said


def test_engage_timeout_on_the_ground_goes_idle():
    pilot = engaging_pilot()
    cmd, _ = pilot.step(inputs(t=ground()), 1.0)
    assert cmd == pc_hold.HOLD_CENTRE  # 1.0 s: still waiting
    cmd, said = pilot.step(inputs(t=ground()), 1.05)
    # 2026-12-16: never throttle low while armed: LANDED, the land stick
    # (ALTHOLD never on: raw, about motor idle) until SA
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LANDED
    assert "ALTHOLD not on after 1.0 s" in said and "disarm with SA" in said


def test_engage_timeout_says_which_condition_failed():
    # I7: core.c L1166-L1185 conditions, from the channels the FC uses
    def timeout_with(rc):
        pilot = engaging_pilot()
        t = dataclasses.replace(ground(), rc=rc)
        return pilot.step(inputs(t=t), 1.1)[1]

    no_aux3 = timeout_with((1500, 1500, 1500, 1500, 1900, 1500, 1500, 1000))
    assert "AUX3 = 1500" in no_aux3
    low = timeout_with((1500, 1500, 1500, 1200, 1900, 1500, 2000, 1000))
    assert "throttle 1200 us below 1288" in low
    other = timeout_with((1500, 1500, 1500, 1500, 1900, 1500, 2000, 1000))
    assert "no altitude" in other


def test_engage_timeout_off_the_ground_holds():
    pilot = engaging_pilot()
    cmd, said = pilot.step(inputs(t=ground(range_cm=12, alt_cm=12)), 1.1)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD, said


def test_engage_cancelled_by_sd_on_the_ground_goes_idle():
    pilot = engaging_pilot()
    cmd, said = pilot.step(inputs(t=ground(modes=ARMED)), 0.2)
    assert cmd == STICKS.descend and "override not active" in said
    assert pilot.phase == pc_hold.LANDED


def test_engage_without_telemetry_holds_never_neutral():
    pilot = engaging_pilot()
    cmd, said = pilot.step(inputs(t=ground(), tele_age=0.6), 0.2)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD, said


def test_engage_rides_a_short_rangefinder_gap():
    # R4: one dropout must not cancel; a long one on the ground goes idle
    pilot = engaging_pilot()
    pilot.step(inputs(t=ground()), 0.05)
    cmd, said = pilot.step(inputs(t=ground(range_cm=-1)), 0.1)
    assert cmd == pc_hold.HOLD_CENTRE and said is None
    cmd, said = pilot.step(inputs(t=ground(range_cm=-1)), 0.35)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.ENGAGE
    cmd, said = pilot.step(inputs(t=ground(range_cm=-1)), 0.45)
    assert cmd == STICKS.descend and "no rangefinder reading" in said
    assert pilot.phase == pc_hold.LANDED


# ---------- idle, settle ----------


def test_idle_sends_neutral():
    cmd, said = idle_pilot().step(inputs(t=ground()), 0.0)
    assert cmd == pc_hold.NEUTRAL and said is None


def test_idle_armed_high_up_holds_instead_of_cutting():
    # R5: SD handed to the PC in the air must not cut the throttle
    # 2026-12-16: one reading above 5 cm ends the pre-flight latch: hold at
    # once (before, one reading was "not yet" and sent throttle low)
    pilot = idle_pilot()
    cmd, said = pilot.step(inputs(t=fly(60, modes=ARMED | OVERRIDE)), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD, said
    assert not pilot.preflight_ok and pilot.may_fly
    for t in (0.2, 0.31):
        cmd, _ = pilot.step(inputs(t=fly(61, modes=ARMED | OVERRIDE)), t)
        assert cmd == pc_hold.HOLD_CENTRE


def test_idle_blip_and_disarmed_stay_idle():
    # 2026-12-16: a blip above 5 cm while armed in idle ends the pre-flight
    # latch: hold, and t needs a disarm and a new arm
    pilot = idle_pilot()
    pilot.step(inputs(t=fly(60, modes=ARMED | OVERRIDE)), 0.0)
    cmd, _ = pilot.step(inputs(t=ground()), 0.2)
    assert cmd == pc_hold.HOLD_CENTRE and not pilot.preflight_ok
    said = pilot.takeoff(1.0, inputs(t=ground()), 0.3)
    assert said.startswith("t refused"), said  # holding, and the latch is gone
    disarmed = idle_pilot()
    for t in (0.0, 0.5, 1.0):
        cmd, _ = disarmed.step(inputs(t=fly(60, modes=OVERRIDE)), t)
        assert cmd == pc_hold.NEUTRAL


def test_default_pilot_uses_the_approved_settings():
    assert pc_hold.HoldPilot().climb_cmd == STICKS.climb


def test_start_holds_until_telemetry_shows_the_ground():
    pilot = pc_hold.HoldPilot()
    assert pilot.phase == pc_hold.SETTLE
    cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)  # nothing known yet
    assert cmd == pc_hold.HOLD_CENTRE
    # Round 6: armed at the start, the floor needs HOLD_TO_IDLE_S of 1-5 cm
    # (one low reading in the air must not cut the throttle)
    cmd, said = pilot.step(inputs(t=tele(range_cm=5)), 0.1)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.SETTLE, said
    cmd, said = pilot.step(inputs(t=tele(range_cm=5)), 1.1)
    # Armed at the start: no sure disarm seen, so LANDED (never throttle low)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LANDED, said
    disarmed = pc_hold.HoldPilot()  # disarmed: the motors are stopped, at once
    cmd, _ = disarmed.step(inputs(t=tele(range_cm=5, modes=OVERRIDE)), 0.1)
    assert cmd == pc_hold.NEUTRAL and disarmed.phase == pc_hold.IDLE


def test_start_in_the_air_holds():
    pilot = pc_hold.HoldPilot()
    cmd, _ = pilot.step(inputs(t=tele(range_cm=80)), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD


# ---------- climb ----------


def test_climbs_then_holds_at_target_minus_5_cm():
    pilot = lifted_pilot()
    cmd, _ = pilot.step(inputs(t=fly(94)), 5.0)
    assert cmd == STICKS.climb
    cmd, said = pilot.step(inputs(t=fly(95)), 6.0)
    assert cmd == pc_hold.HOLD_CENTRE and "target reached" in said
    assert "landing by itself in 60 s" in said
    assert pilot.phase == pc_hold.HOLD
    cmd, _ = pilot.step(inputs(t=fly(80)), 7.0)
    assert cmd == pc_hold.HOLD_CENTRE  # hold never climbs again by itself


def test_slow_lift_off_keeps_climbing_past_the_old_timer():
    # R2/E1/I4: the old timer gave up after 5 s from the start; a lift-off
    # after 4 s must still climb (the FC target is only 50 cm ahead)
    pilot = climbing_pilot()
    for t in (1.0, 2.0, 3.0, 4.0, 5.5):
        cmd, said = pilot.step(inputs(t=ground(modes=FLYING)), t)
        assert cmd == STICKS.climb, said
    cmd, said = pilot.step(inputs(t=fly(12)), 5.9)
    assert cmd == STICKS.climb and "lift-off" in said


def test_no_lift_off_gives_up_and_lands():
    pilot = climbing_pilot()
    cmd, said = pilot.step(inputs(t=ground(modes=FLYING)), 6.3)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LAND
    assert "no lift-off after 6 s" in said


def test_climb_limit_after_lift_off_never_claims_the_fc_target():
    # R2/E1: from 12 cm: 2 x 88 / 19.9 = 8.8 s; the message says what is known
    pilot = lifted_pilot()
    height, t = 12, 1.0
    cmd = STICKS.climb
    said = None
    while cmd == STICKS.climb and t < 30:
        t = round(t + 0.5, 1)
        height += 2
        cmd, said = pilot.step(inputs(t=fly(height)), t)
    assert cmd == pc_hold.HOLD_CENTRE and "climb not finished" in said
    assert "up to 50 cm above the drone" in said and "takes it there" not in said
    assert abs(t - 1.0 - 8.84) < 0.5
    assert pilot.land_at is not None  # still lands by itself


def test_fc_target_in_debug2_ends_the_climb_with_autopilot_altitude():
    # I4: debug[2] is targetAltitudeCm (autopilot_multirotor.c L340)
    pilot = lifted_pilot(sticks=AUTOPILOT)
    t = fly(60, debug=(1250, 100, 100, 60))
    cmd, said = pilot.step(inputs(t=t), 2.0)
    assert cmd == pc_hold.HOLD_CENTRE and "FC target at 100 cm (debug[2])" in said
    plain = lifted_pilot()  # debug_mode NONE: debug[2] means nothing
    cmd, _ = plain.step(inputs(t=t), 2.0)
    assert cmd == STICKS.climb


def test_telemetry_loss_while_climbing_holds():
    pilot = lifted_pilot()
    cmd, said = pilot.step(inputs(t=fly(40), tele_age=0.5), 1.5)
    assert cmd == pc_hold.HOLD_CENTRE and "no fresh FC_TELEMETRY" in said
    assert pilot.phase == pc_hold.HOLD


def test_a_failed_check_while_climbing_holds():
    pilot = lifted_pilot()
    cmd, said = pilot.step(inputs(t=fly(40, modes=ARMED | ALTHOLD)), 1.5)
    assert cmd == pc_hold.HOLD_CENTRE and "the pilot took over" in said
    assert pilot.phase == pc_hold.HOLD and pilot.land_on_handback


def test_althold_off_while_climbing_raises_the_alarm():
    pilot = lifted_pilot()
    cmd, said = pilot.step(inputs(t=fly(40, modes=ARMED | ANGLE | OVERRIDE)), 1.5)
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.ALTHOLD_LOST_TEXT in said
    assert pilot.phase == pc_hold.HOLD and pilot.alarm == pc_hold.ALTHOLD_LOST_TEXT


def test_short_rangefinder_gap_while_climbing_freezes_then_climbs():
    # R4: one dropout froze the climb for good before
    pilot = lifted_pilot()
    cmd, said = pilot.step(inputs(t=fly(-1)), 1.1)
    assert cmd == pc_hold.HOLD_CENTRE and said is None
    assert pilot.phase == pc_hold.TAKEOFF
    cmd, _ = pilot.step(inputs(t=fly(20)), 1.3)
    assert cmd == STICKS.climb


def test_long_rangefinder_gap_while_climbing_holds():
    pilot = lifted_pilot()
    pilot.step(inputs(t=fly(-1)), 1.1)
    cmd, _ = pilot.step(inputs(t=fly(-1)), 1.35)
    assert pilot.phase == pc_hold.TAKEOFF
    cmd, said = pilot.step(inputs(t=fly(-1)), 1.41)
    assert cmd == pc_hold.HOLD_CENTRE and "no rangefinder reading for 0.3 s" in said


def test_battery_sag_does_not_stop_the_climb():
    pilot = lifted_pilot()
    cmd, _ = pilot.step(inputs(t=fly(20), s=state(vbat=1300)), 1.5)
    assert cmd == STICKS.climb


def test_slow_values_do_not_block_the_climb():
    # max_age_ms is the oldest value (debug, current...): not a height gate
    pilot = lifted_pilot()
    cmd, _ = pilot.step(inputs(t=fly(20, max_age_ms=0xFFFF)), 1.5)
    assert cmd == STICKS.climb


def test_climb_time_is_the_fc_target_travel():
    rate = STICKS.climb_rate_cms
    assert abs(pc_hold.climb_time_s(100, 11, rate) - 4.47) < 0.01
    assert pc_hold.climb_time_s(100, -1, rate) == 100 / rate  # no reading counts as 0
    assert pc_hold.climb_time_s(30, 29, rate) == pc_hold.CLIMB_TIME_MIN_S
    # Landing budget: 100 / 19.93 x 2 = 10.04 s (E8)
    assert abs(pc_hold.land_timeout_s(100, STICKS.land_rate_cms) - 10.04) < 0.01


def test_frozen_range_after_lift_off_holds():
    pilot = lifted_pilot()
    cmd, _ = pilot.step(inputs(t=fly(13)), 2.0)
    assert cmd == STICKS.climb  # 1 cm in 1 s: still inside the window
    cmd, said = pilot.step(inputs(t=fly(13)), 2.6)
    assert cmd == pc_hold.HOLD_CENTRE and "not rising" in said


def test_speed_above_the_limit_raises_the_speed_alarm():
    # R1/E2: 101 cm/s is what a mismatched FC gives; 20 cm/s never trips it
    pilot = lifted_pilot()
    height = 12
    for i in range(1, 7):
        cmd, said = pilot.step(inputs(t=fly(height + 2 * i)), 1.0 + 0.1 * i)
        assert cmd == STICKS.climb, said
    fast = lifted_pilot()
    for i in range(1, 7):
        cmd, said = fast.step(inputs(t=fly(12 + 10 * i)), 1.0 + 0.1 * i)
        if cmd != STICKS.climb:
            break
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.SPEED_TEXT in said
    assert fast.alarm == pc_hold.SPEED_TEXT
    assert fast.land(inputs(t=fly(70)), 2.0).startswith("l refused")


def test_speed_meter_counts_each_message_once():
    meter = pc_hold.SpeedMeter()
    one = fly(10)
    for now in (0.0, 0.1, 0.2):  # the same message, seen by the 50 Hz loop
        meter.add(inputs(t=one, tele_age=now), now)
    assert len(meter.samples) == 1
    meter.add(inputs(t=fly(-1)), 0.3)  # a gap starts it over
    assert len(meter.samples) == 0 and meter.speed_cms() is None


def test_overshoot_while_climbing_brings_it_back_and_still_lands():
    # E4: the old reaction froze the target above and cancelled the landing
    pilot = lifted_pilot(target=0.5)
    jumped = fly(30, alt_cm=71)
    cmd, said = pilot.step(inputs(t=jumped), 1.3)
    assert cmd == pc_hold.HOLD_CENTRE and "above target" in said
    assert pilot.land_at is not None
    cmd, said = pilot.step(inputs(t=fly(72)), 3.0)
    assert cmd == STICKS.descend and "bringing it down to 50 cm" in said
    cmd, _ = pilot.step(inputs(t=fly(60)), 4.0)
    assert cmd == STICKS.descend
    cmd, said = pilot.step(inputs(t=fly(50)), 5.0)
    assert cmd == pc_hold.HOLD_CENTRE and "back at 50 cm" in said


# ---------- hold ----------


def reached_pilot(hold_s=60.0, sticks=STICKS):
    """At the target since t = 6.0 s."""
    pilot = lifted_pilot(hold_s=hold_s, sticks=sticks)
    cmd, said = pilot.step(inputs(t=fly(96)), 6.0)
    assert pilot.phase == pc_hold.HOLD and "target reached" in said
    return pilot


def test_holds_for_hold_s_then_lands_by_itself_with_a_summary():
    pilot = reached_pilot()
    for t in (10.0, 30.0, 65.9):
        cmd, said = pilot.step(inputs(t=fly(100)), t)
        assert cmd == pc_hold.HOLD_CENTRE and said is None
    cmd, said = pilot.step(inputs(t=fly(100)), 66.0)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LAND
    assert "held 60 s" in said and "hold summary: 4 samples, mean motor 1150" in said
    assert "debug_mode NONE: no hover throttle" in said  # R10


def test_hover_summary_with_autopilot_altitude_counts_the_clamp():
    # I5/E7: one sample per message, ALTHOLD on, after HOVER_SETTLE_S;
    # debug[0] at ap_throttle_max is shown as a share
    pilot = reached_pilot(sticks=AUTOPILOT)
    at_max = fly(100, debug=(1500, 100, 100, 100))
    normal = fly(100, debug=(1240, 100, 100, 100))
    pilot.step(inputs(t=normal), 7.0)  # settling: not counted
    for now in (9.1, 9.2, 9.3):
        pilot.step(inputs(t=normal), now)  # the same message 3 times: 1 sample
    pilot.step(inputs(t=at_max), 9.4)
    pilot.step(inputs(t=fly(100, modes=ARMED | OVERRIDE)), 9.5)  # no ALTHOLD
    said = pilot.land(inputs(t=fly(100)), 10.0)
    assert "2 samples" in said and "mean ALTHOLD throttle 1370 us" in said
    assert "50 % of samples at the ap_throttle_min/max limit" in said


def test_h_cancels_the_automatic_landing():
    pilot = reached_pilot()
    said = pilot.hold_here(inputs())
    assert "no automatic landing" in said and "up to 50 cm" in said
    cmd, _ = pilot.step(inputs(t=fly(100)), 100.0)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD


def test_h_after_a_hold_prints_the_hover_summary():
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(100)), 10.0)
    said = pilot.hold_here(inputs())
    assert said.startswith("hold summary: 1 samples")


def test_speed_alarm_in_hold_is_said_once_and_keeps_holding():
    # Rising 100 cm/s in hold: above target + 20 the overshoot correction
    # sends the land stick first; once the speed meter has 0.4 s of data the
    # alarm wins and only the centre stick goes out, with no automatic landing.
    pilot = reached_pilot()
    said_lines = []
    cmds = []
    for i in range(1, 10):
        cmd, said = pilot.step(inputs(t=fly(100 + 10 * i)), 7.0 + 0.1 * i)
        cmds.append(cmd)
        if said is not None:
            said_lines.append(said)
    assert set(cmds) <= {pc_hold.HOLD_CENTRE, STICKS.descend}
    assert cmds[-3:] == [pc_hold.HOLD_CENTRE] * 3
    alarms = [line for line in said_lines if pc_hold.SPEED_TEXT in line]
    assert len(alarms) == 1 and pilot.alarm == pc_hold.SPEED_TEXT
    assert pilot.land_at is None and not pilot.correcting


def test_automatic_landing_retries_until_it_can_start():
    # R9: one bad sample at the 60 s mark cancelled it for good
    pilot = reached_pilot(hold_s=5.0)
    cmd, said = pilot.step(inputs(t=fly(-1)), 11.0)
    assert cmd == pc_hold.HOLD_CENTRE and "automatic landing waits" in said
    cmd, said = pilot.step(inputs(t=fly(-1)), 11.6)
    assert said is None  # said once
    cmd, said = pilot.step(inputs(t=fly(100)), 12.2)
    assert cmd == STICKS.descend and "held 5 s" in said


def test_althold_off_while_holding_raises_the_alarm_once():
    pilot = reached_pilot()
    no_althold = ARMED | ANGLE | OVERRIDE
    cmd, said = pilot.step(inputs(t=fly(96, modes=no_althold)), 7.0)
    assert cmd == pc_hold.HOLD_CENTRE and said == pc_hold.ALTHOLD_LOST_TEXT
    _, said = pilot.step(inputs(t=fly(96, modes=no_althold)), 7.1)
    assert said is None
    _, said = pilot.step(inputs(t=fly(96)), 7.2)  # back on
    assert said == "ALTHOLD on again" and pilot.alarm is None
    _, said = pilot.step(inputs(t=fly(96, modes=no_althold)), 7.3)
    assert said == pc_hold.ALTHOLD_LOST_TEXT


def test_automatic_landing_never_sends_the_land_stick_without_althold():
    # E6: the land stick in ANGLE is a low raw throttle in the air
    pilot = reached_pilot(hold_s=5.0)
    no_althold = fly(97, modes=ARMED | ANGLE | OVERRIDE)
    for t in (10.0, 11.0, 11.6, 12.2):
        cmd, _ = pilot.step(inputs(t=no_althold), t)
        assert cmd == pc_hold.HOLD_CENTRE


# ---------- landing ----------


def holding_pilot():
    """Holding, ground or air not known yet."""
    pilot = idle_pilot()
    pilot.phase = pc_hold.HOLD
    pilot.where = None
    return pilot


def test_land_refused_with_althold_off_in_the_air():
    # E6
    pilot = holding_pilot()
    said = pilot.land(inputs(t=fly(80, modes=ARMED | ANGLE | OVERRIDE)), 0.0)
    assert said.startswith("l refused") and "WILL SINK" in said
    assert pilot.phase == pc_hold.HOLD


def test_land_descends_then_goes_neutral_at_2_cm_for_1_s():
    pilot = holding_pilot()
    said = pilot.land(inputs(t=fly(100)), 0.0)
    assert "landing to 2 cm at 19.9 cm/s (throttle 1130 us)" in said
    for i in range(1, 40):  # one message every 0.1 s, 100 cm down to 7 cm
        cmd, _ = pilot.step(inputs(t=fly(100 - round(2.4 * i))), 0.1 * i)
        assert cmd == STICKS.descend
    steps = [
        (4.0, 3, STICKS.descend),  # 3 cm: not yet
        (4.5, 2, STICKS.descend),  # 2 cm, just now
        (4.9, 3, STICKS.descend),  # bounced: the 1 s starts again
        (5.0, 1, STICKS.descend),
    ]
    for t, height, want in steps:
        cmd, _ = pilot.step(inputs(t=fly(height)), t)
        assert cmd == want, (t, height)
    cmd, said = pilot.step(inputs(t=fly(1)), 6.0)
    assert cmd == STICKS.descend and "landed" in said and "disarm with SA" in said
    assert pilot.phase == pc_hold.LANDED and "never throttle low" in said


def test_land_on_the_floor_is_never_cut_by_the_timeout():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(10)), 0.0)  # timeout 4 s
    pilot.step(inputs(t=fly(1)), 3.5)
    cmd, _ = pilot.step(inputs(t=fly(1)), 4.1)
    assert cmd == STICKS.descend  # past the timeout but on the floor: no hold
    cmd, _ = pilot.step(inputs(t=fly(1)), 4.5)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LANDED


def test_land_rides_a_rangefinder_gap_near_the_floor():
    # R4: dropouts at 5-20 cm (CHANGELOG 2026-12-14) must not stop a landing
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(60)), 0.0)
    pilot.step(inputs(t=fly(18)), 1.9)
    pilot.step(inputs(t=fly(15)), 2.0)  # round 7 E3: two readings <= 20 cm
    for t in (2.1, 2.5, 3.0):
        cmd, said = pilot.step(inputs(t=fly(-1)), t)
        assert cmd == STICKS.descend and pilot.phase == pc_hold.LAND, said
    cmd, _ = pilot.step(inputs(t=fly(1)), 3.2)
    assert cmd == STICKS.descend


def test_land_waits_through_a_gap_high_up_then_goes_on():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(100)), 0.0)
    pilot.step(inputs(t=fly(80)), 1.0)
    cmd, said = pilot.step(inputs(t=fly(-1)), 1.5)
    assert cmd == pc_hold.HOLD_CENTRE and said is None
    assert pilot.phase == pc_hold.LAND
    cmd, _ = pilot.step(inputs(t=fly(78)), 2.0)
    assert cmd == STICKS.descend


def test_land_gap_until_the_timeout_holds():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(100)), 0.0)  # timeout 10.04 s
    pilot.step(inputs(t=fly(80)), 1.0)
    cmd, said = pilot.step(inputs(t=fly(-1)), 10.1)
    assert cmd == pc_hold.HOLD_CENTRE and "land with the radio" in said


def test_land_without_telemetry_holds():
    pilot = holding_pilot()
    pilot.phase = pc_hold.LAND
    cmd, _ = pilot.step(inputs(tele_age=1.0), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE


def test_land_with_althold_off_in_the_air_raises_the_alarm():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(80)), 0.0)
    cmd, said = pilot.step(inputs(t=fly(60, modes=ARMED | ANGLE | OVERRIDE)), 1.0)
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.ALTHOLD_LOST_TEXT in said


def test_land_gap_with_althold_off_raises_the_alarm():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(80)), 0.0)
    gap = fly(-1, modes=ARMED | ANGLE | OVERRIDE)
    cmd, said = pilot.step(inputs(t=gap), 1.0)
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.ALTHOLD_LOST_TEXT in said
    assert pilot.phase == pc_hold.HOLD


def test_land_ground_check_ends_a_landing_at_4_cm():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(60)), 0.0)
    cmd, _ = pilot.step(inputs(t=fly(4)), 1.0)
    assert cmd == STICKS.descend
    cmd, _ = pilot.step(inputs(t=fly(4)), 2.5)
    assert cmd == STICKS.descend  # still for 1.5 s only
    cmd, said = pilot.step(inputs(t=fly(4)), 3.1)
    assert cmd == STICKS.descend and "on the ground" in said
    assert pilot.phase == pc_hold.LANDED


def test_land_never_takes_a_still_drone_at_8_cm_as_the_ground():
    # R6: MTF 8 cm is about 12 cm real: ground effect, not the floor
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(100)), 0.0)  # timeout 10.04 s
    cmd, _ = pilot.step(inputs(t=fly(8)), 3.0)
    assert cmd == STICKS.descend
    cmd, _ = pilot.step(inputs(t=fly(8)), 9.0)
    assert cmd == STICKS.descend
    cmd, said = pilot.step(inputs(t=fly(8)), 10.1)
    assert cmd == pc_hold.HOLD_CENTRE and "land with the radio" in said
    assert pilot.phase == pc_hold.HOLD  # never throttle low in the air


def test_vario_deadband_is_written_down():
    # I11: Betaflight reports 0 for |v| <= 10 cm/s
    assert pc_hold.BF_VARIO_DEADBAND_CMS == 10
    assert pc_hold.LAND_VARIO_STILL_CMS < pc_hold.BF_VARIO_DEADBAND_CMS + 10


def test_land_from_idle_is_refused():
    pilot = idle_pilot()
    assert pilot.land(inputs(), 0.0).startswith("l refused")


def test_hold_from_idle_needs_arm_and_override():
    pilot = idle_pilot()
    assert pilot.hold_here(inputs(t=tele(modes=ARMED))).startswith("h refused")
    assert pilot.phase == pc_hold.IDLE
    assert pilot.hold_here(pc_hold.Inputs()).startswith("h refused")  # I10
    # Round 5 I2: idle is on the ground; HOLD there engaged ALTHOLD on the
    # floor. Idle holds by itself in the air
    assert pilot.hold_here(inputs()).startswith("h refused: idle on the ground")
    assert pilot.phase == pc_hold.IDLE


def test_stop_sends_nothing_and_refuses_takeoff():
    pilot = idle_pilot()
    pilot.stop()
    assert pilot.step(inputs(), 0.0) == (None, None)
    assert pilot.takeoff(1.0, inputs(t=ground()), 0.0).startswith("t refused")
    assert pilot.hold_here(inputs()).startswith("h refused")  # I10
    assert pilot.on_new_session(inputs()) is None
    assert pilot.phase == pc_hold.STOPPED


def test_new_session_while_flying_holds_never_neutral():
    for phase in (pc_hold.TAKEOFF, pc_hold.HOLD, pc_hold.LAND):
        pilot = idle_pilot()
        pilot.phase = phase
        pilot.land_at = 99.0
        # even if the last reading looked low: the phase says airborne
        assert "type a" in pilot.on_new_session(inputs(t=tele(range_cm=5)))
        assert pilot.phase == pc_hold.HOLD and pilot.land_at is None
        cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)  # first SETPOINT: the HOLD one
        assert cmd == pc_hold.HOLD_CENTRE


def test_new_session_while_engaging_follows_the_height():
    pilot = engaging_pilot()
    pilot.on_new_session(inputs(t=ground()))
    assert pilot.phase == pc_hold.IDLE
    pilot = engaging_pilot()
    pilot.on_new_session(inputs(t=tele(range_cm=20)))
    assert pilot.phase == pc_hold.HOLD


def test_new_session_when_idle_but_high_holds():
    pilot = idle_pilot()
    pilot.on_new_session(inputs(t=tele(range_cm=40)))
    assert pilot.phase == pc_hold.HOLD


def test_new_session_with_unknown_height_holds_until_known():
    pilot = idle_pilot()
    pilot.on_new_session(pc_hold.Inputs())  # no telemetry seen
    assert pilot.phase == pc_hold.SETTLE
    cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE


def test_new_session_on_the_ground_goes_idle():
    pilot = idle_pilot()
    assert "type a" in pilot.on_new_session(inputs(t=tele(range_cm=5)))
    assert pilot.phase == pc_hold.IDLE
    disarmed = idle_pilot()
    disarmed.on_new_session(inputs(t=tele(range_cm=-1, modes=OVERRIDE)))
    assert disarmed.phase == pc_hold.IDLE  # disarmed: motors stopped


# ---------- the loop keeps going ----------


class BrokenFile:
    def write(self, text):
        raise OSError(28, "No space left on device")

    def close(self):
        raise OSError(5, "I/O error")


def test_csv_write_error_is_logged_once_and_never_raises():
    said = []
    log = pc_hold.CsvLog(BrokenFile(), said.append)
    log.write(["a", 1])
    log.write(["b", 2])
    log.close()
    assert len(said) == 1 and "CSV log stopped" in said[0]


def test_loop_errors_are_logged_once_per_kind():
    said = []
    errors = pc_hold.LoopErrors(said.append)
    errors.report(OSError("net down"))
    errors.report(OSError("net down"))
    errors.report(ValueError("bad"))
    assert len(said) == 2 and "still sending" in said[0]


# ---------- frames ----------


def open_link():
    link = pc_hold.HoldLink(PSK, nonce=bytes([0x11] * 16))
    link.hello()
    ack = HelloAck(
        session_id=SESSION, esp_nonce=bytes([0x42] * 16), fw_version=b"x" * 12
    )
    frame = encode_frame(
        Header(type=MsgType.HELLO_ACK, session_id=SESSION, seq=1),
        encode_hello_ack(ack),
        PSK,
    )
    assert link.take_ack(frame)
    return link


def test_hold_setpoint_carries_the_hold_flag_and_passes_the_esp():
    link = open_link()
    udp = Receiver(Role.ESP, Transport.UDP)
    udp.start_session(SESSION, link.keys.ground_to_esp)
    result, f = udp.receive(link.hold_setpoint(STICKS.climb))
    assert result == RxResult.ACCEPTED
    sp = decode_setpoint(f.payload)
    assert sp.mode == 1 and sp.throttle == STICKS.climb.throttle_us - 1000
    assert sp.flags == 1 and sp.roll == 0 and sp.pitch == 0 and sp.yaw_rate == 0
    rc = setpoint_to_rc(sp)
    assert (
        rc[2] == STICKS.climb.throttle_us and rc[6] == 2000
    )  # AUX3: ALTHOLD + POS HOLD
    result, f = udp.receive(link.hold_setpoint(pc_hold.NEUTRAL))
    rc = setpoint_to_rc(decode_setpoint(f.payload))
    assert rc[2] == 1000 and rc[6] == 1500


def test_fc_telemetry_frame_is_decoded():
    from sd_protocol.messages import encode_fc_telemetry

    link = open_link()
    t = tele(range_cm=87)
    frame = encode_frame(
        Header(type=MsgType.FC_TELEMETRY, session_id=SESSION, seq=1),
        encode_fc_telemetry(t),
        link.keys.esp_to_ground,
    )
    assert link.telemetry(frame) == t


def test_fc_telemetry_comes_from_the_twin():
    # I9: the local fallback decode is gone
    from sd_protocol import messages

    assert pc_hold.FcTelemetry is messages.FcTelemetry
    assert not hasattr(pc_hold, "TELEMETRY_FALLBACK")


# ---------- page data and CSV ----------


def live_with_data():
    live = pc_hold.Live()
    live.tele, live.tele_t = tele(range_cm=87, modes=ARMED | ANGLE | ALTHOLD), 9.9
    live.state, live.state_t = state(), 9.8
    live.last_cmd = pc_hold.HOLD_CENTRE
    return live


def test_data_json_has_what_the_page_shows():
    pilot = pc_hold.HoldPilot()
    pilot.phase = pc_hold.HOLD
    data = pc_hold.build_data(live_with_data(), pilot, now=10.0)
    json.dumps(data)  # serialisable
    assert data["phase"] == "hold" and data["target_cm"] == 100
    assert data["pc"] == {"mode": 1, "throttle_us": 1500, "hold": True}
    fc = data["fc"]
    assert fc["range_cm"] == 87 and fc["throttle_us"] == 1000
    assert fc["modes"]["ARMED"] and fc["modes"]["ALTHOLD"]
    assert not fc["modes"]["OVERRIDE"] and not fc["modes"]["FAILSAFE"]
    assert fc["sd"] == "PC (LED off)" and fc["sa"] == "ARM"
    assert fc["balance"] == {"front_minus_back": 100.0, "left_minus_right": 0.0}
    assert fc["amps"] == 2.5 and fc["mah"] == 42 and fc["debug"] == [1250, 100, 0, 0]
    st = data["state"]
    assert st["esp_state"] == "STREAMING" and st["vbat"] == 15.6
    assert st["roll_deg"] == 1.5 and st["pitch_deg"] == -2.5
    assert data["link"]["tele_fresh"] is True
    assert data["land_in_s"] is None and "hover 1230" in data["sticks"]
    pilot.land_at = 40.0
    assert pc_hold.build_data(live_with_data(), pilot, now=10.0)["land_in_s"] == 30.0
    assert data["alarm"] is None


def test_page_shows_the_alarm_first():
    # I3: the banner stayed green when ALTHOLD dropped in the air
    pilot = pc_hold.HoldPilot()
    pilot.althold_alarm = True
    data = pc_hold.build_data(live_with_data(), pilot, now=10.0)
    assert data["alarm"] == pc_hold.ALTHOLD_LOST_TEXT
    assert 'if(d.alarm){banner=d.alarm;bcls="alarm";}' in pc_hold.PAGE


def test_data_json_before_anything_arrives():
    data = pc_hold.build_data(pc_hold.Live(), pc_hold.HoldPilot(), now=1.0)
    assert data["fc"] is None and data["state"] is None and data["pc"] is None
    assert data["link"]["tele_fresh"] is False
    assert data["link"]["tele_age_s"] is None


def test_switch_positions():
    assert pc_hold.sd_position(1000) == "PC (LED off)"
    assert pc_hold.sd_position(2000) == "PILOT (LED on)"
    assert pc_hold.sd_position(0) == "?"
    assert pc_hold.sa_position(1000) == "OFF" and pc_hold.sa_position(1700) == "ARM"


def test_motor_balance_left_right():
    # QUAD X: 1 rear right, 2 front right, 3 rear left, 4 front left
    b = pc_hold.motor_balance((1000, 1000, 1100, 1100))
    assert b == {"front_minus_back": 0.0, "left_minus_right": 100.0}


def test_csv_row_matches_the_header():
    pilot = idle_pilot()
    live = live_with_data()
    row = pc_hold.csv_row(1.5, live, pilot, now=10.0)
    assert len(row) == len(pc_hold.CSV_HEADER)
    named = dict(zip(pc_hold.CSV_HEADER, row))
    assert named["pc_throttle_us"] == 1500 and named["pc_hold"] == 1
    assert named["range_cm"] == 87 and named["rc7"] == 1000 and named["motor1"] == 1200
    assert named["vbat_c"] == 1560 and named["tele_age_s"] == "0.100"
    empty = pc_hold.csv_row(0.0, pc_hold.Live(), pilot, now=0.0)
    assert len(empty) == len(pc_hold.CSV_HEADER)
    assert empty[3] == "" and empty[7] == ""
    # I2: the messages since the previous row go in the last column
    with_event = pc_hold.csv_row(1.5, live, pilot, 10.0, "target reached | hold")
    assert dict(zip(pc_hold.CSV_HEADER, with_event))["event"] == "target reached | hold"


def test_events_log_writes_each_line_and_survives_errors(tmp_path):
    # I2: messages and the hold summary outlive the terminal
    path = pc_hold.events_path(tmp_path / "pc_hold_2026-12-15_100000.csv")
    assert path.name == "pc_hold_2026-12-15_100000.log"
    log = pc_hold.EventLog(open(path, "w"))
    log.write(1.25, "take-off to 1.00 m")
    assert path.read_text() == "     1.25 take-off to 1.00 m\n"  # flushed at once
    log.close()
    broken = pc_hold.EventLog(BrokenFile())
    broken.write(1.0, "x")
    broken.write(2.0, "y")  # stopped after the first error, never raises
    assert broken.fh is None


def test_csv_flush_error_is_logged_once():
    said = []

    class NoFlush:
        def write(self, text):
            return len(text)

        def flush(self):
            raise OSError(28, "No space left on device")

    log = pc_hold.CsvLog(NoFlush(), said.append)
    log.flush()
    log.flush()
    assert len(said) == 1


def test_csv_goes_under_results():
    path = pc_hold.csv_path(0.0)
    assert path.parent.name == "results" and path.name.startswith("pc_hold_")


def test_page_is_self_contained():
    page = pc_hold.PAGE
    assert "/data.json" in page and "setInterval(poll,100)" in page
    assert "http://" not in page and "https://" not in page  # no CDN
    assert "<script src" not in page and "<link" not in page


def test_link_ok_with_fresh_telemetry_and_streaming():
    assert pc_hold.link_is_ok(inputs())


def test_link_lost_when_telemetry_is_old():
    assert not pc_hold.link_is_ok(inputs(tele_age=pc_hold.TELEMETRY_LOSS_S))


def test_link_lost_when_the_esp_is_in_link_failsafe():
    assert not pc_hold.link_is_ok(inputs(s=state(EspState.LINK_FAILSAFE)))


def test_takeover_text_tells_the_pilot_what_to_do():
    assert "PILOT TAKES OVER" in pc_hold.TAKEOVER_TEXT
    assert "SD to pilot" in pc_hold.TAKEOVER_TEXT
    assert pc_hold.TAKEOVER_TEXT in pc_hold.PAGE


def test_fc_throttle_is_read_from_the_msp_rc_order():
    # MSP_RC: roll, pitch, yaw, throttle, AUX1.. (seen on the drone 2026-12-10)
    live = live_with_data()
    live.tele = pc_hold.FcTelemetry(
        **{
            **live.tele.__dict__,
            "rc": (1500, 1500, 1520, 1000, 1000, 1500, 1500, 1000),
        }
    )
    fc = pc_hold.build_data(live, pc_hold.HoldPilot(), now=10.0)["fc"]
    assert fc["throttle_us"] == 1000


def test_page_command_accepts_the_flight_buttons():
    assert pc_hold.page_command(b'{"line": "a"}') == "a"
    assert pc_hold.page_command(b'{"line": "t  1.0"}') == "t 1.0"
    assert pc_hold.page_command(b'{"line": "l"}') == "l"


def test_page_command_refuses_quit_unknown_and_junk():
    assert pc_hold.page_command(b'{"line": "q"}') is None
    assert pc_hold.page_command(b'{"line": "x"}') is None
    assert pc_hold.page_command(b'{"line": ""}') is None
    assert pc_hold.page_command(b'{"line": 5}') is None
    assert pc_hold.page_command(b"[1]") is None
    assert pc_hold.page_command(b"not json") is None
    assert pc_hold.page_command(b"\xff") is None
    assert pc_hold.page_command(b'{"line": "t ' + b"1" * 30 + b'"}') is None


def test_page_button_reaches_the_command_queue_only_with_the_header():
    import urllib.error
    import urllib.request

    commands = pc_hold.Commands()
    server = pc_hold.start_page(pc_hold.Shared(), 0, commands)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/cmd"
    body = json.dumps({"line": "t 1.0"}).encode()
    try:
        no_header = urllib.request.Request(url, data=body, method="POST")
        try:
            urllib.request.urlopen(no_header, timeout=2)
            raise AssertionError("POST without the header was accepted")
        except urllib.error.HTTPError as e:
            assert e.code == 403
        assert commands.take() == []

        ok = urllib.request.Request(
            url, data=body, method="POST", headers={"X-PC-Hold": "1"}
        )
        with urllib.request.urlopen(ok, timeout=2) as r:
            assert r.status == 204
        assert commands.take() == ["t 1.0"]
        assert commands.take() == []
    finally:
        server.shutdown()
        server.server_close()


def test_page_lists_the_commands():
    for text in ("cmd('a')", "cmd('t 1.0')", "cmd('h')", "cmd('l')", "cmd('k')"):
        assert text in pc_hold.PAGE


# ---------- review round 2 (2026-12-15) ----------
# Each test fails when its fix is reverted (mutation check, same day).


def overshooting_pilot():
    """Reached at 6.0 s, then 125 cm at 7.0 s: correcting with the land stick."""
    pilot = reached_pilot()
    cmd, said = pilot.step(inputs(t=fly(125)), 7.0)
    assert cmd == STICKS.descend and pilot.correcting, said
    return pilot


def test_overshoot_correction_stops_on_stale_telemetry():
    # R1: it went on sending 1130 us for 120 s on one old message
    pilot = overshooting_pilot()
    old = fly(125)
    cmd, _ = pilot.step(inputs(t=old, tele_age=0.6), 7.6)
    assert cmd == pc_hold.HOLD_CENTRE and not pilot.correcting
    for t in (8.0, 20.0, 120.0):
        cmd, _ = pilot.step(inputs(t=old, tele_age=t - 7.0), t)
        assert cmd == pc_hold.HOLD_CENTRE


def test_overshoot_on_fc_altitude_alone_never_flips():
    # R6/I4: started on alt_cm, ended on range_cm: 1130/1500 every frame
    pilot = reached_pilot()
    split = fly(98, alt_cm=130)  # range at the target, FC altitude high
    cmds = [
        pilot.step(inputs(t=fly(98, alt_cm=130)), 7.0 + 0.02 * i)[0] for i in range(20)
    ]
    assert set(cmds) == {pc_hold.HOLD_CENTRE} and not pilot.correcting
    above = fly(110, alt_cm=130)  # both above the target: it corrects
    cmd, _ = pilot.step(inputs(t=above), 8.0)
    assert cmd == STICKS.descend
    assert split.alt_cm == 130


def test_settings_mismatch_survives_an_althold_flicker_and_a_new_session():
    # I2/E2: one ALTHOLD drop used to erase the speed alarm and free `l`
    pilot = lifted_pilot()
    for i in range(1, 7):
        cmd, said = pilot.step(inputs(t=fly(12 + 10 * i)), 1.0 + 0.1 * i)
    assert pilot.mismatch is not None and pilot.alarm == pc_hold.SPEED_TEXT
    pilot.step(inputs(t=fly(80, modes=ARMED | ANGLE | OVERRIDE)), 2.0)
    pilot.step(inputs(t=fly(80)), 2.1)
    assert pilot.alarm == pc_hold.SPEED_TEXT
    assert pilot.land(inputs(t=fly(80)), 2.2).startswith("l refused")
    pilot.on_new_session(inputs(t=ground()))
    assert pilot.phase == pc_hold.HOLD  # it was flying: hold, never idle
    pilot.step(inputs(t=ground(modes=OVERRIDE)), 3.0)  # disarmed on the floor
    # on the ground: a notice to restart, not the take-over alarm (round 3 I5)
    assert pilot.phase == pc_hold.IDLE and pilot.alarm is None
    assert pilot.notice == pc_hold.MISMATCH_NOTICE
    assert pc_hold.build_data(live_with_data(), pilot, now=3.0)["notice"]
    assert pilot.takeoff(1.0, inputs(t=ground()), 3.1).startswith("t refused")


def test_mismatch_is_logged_once():
    pilot = lifted_pilot()
    lines = []
    for i in range(1, 30):
        _, said = pilot.step(inputs(t=fly(12 + 10 * i)), 1.0 + 0.1 * i)
        if said is not None:
            lines.append(said)
    assert sum(pc_hold.SPEED_TEXT in line for line in lines) == 1


def autopilot_lifted_pilot():
    """Like lifted_pilot, with debug[2] (the FC target) 2 cm above the drone."""
    pilot = climbing_pilot(sticks=AUTOPILOT)
    cmd, said = pilot.step(inputs(t=fly(12, debug=(1300, 100, 14, 0))), 1.0)
    assert cmd == AUTOPILOT.climb and "lift-off at 12 cm" in said
    return pilot


def test_fc_target_racing_ahead_is_a_mismatch():
    # R2, I1 (errors): an FC with other settings moves its target at 100 cm/s
    # while the drone climbs at 20 cm/s; debug[2] shows it before the drone does
    pilot = autopilot_lifted_pilot()
    said = None
    for i in range(1, 8):
        racing = fly(12 + 2 * i, debug=(1300, 100, 14 + 10 * i, 0))
        cmd, said = pilot.step(inputs(t=racing), 1.0 + 0.1 * i)
        if cmd != AUTOPILOT.climb:
            break
    assert cmd == pc_hold.HOLD_CENTRE and "FC target" in said
    assert pilot.mismatch is not None


def test_fc_target_at_the_asked_rate_is_no_mismatch():
    pilot = autopilot_lifted_pilot()
    for i in range(1, 10):
        steady = fly(12 + 2 * i, debug=(1300, 100, 14 + 2 * i, 0))
        cmd, said = pilot.step(inputs(t=steady), 1.0 + 0.1 * i)
        assert cmd == AUTOPILOT.climb, said


def test_no_alarm_while_the_pilot_flies():
    # R3/I1/E1: SD at the pilot, a manual climb at 100 cm/s in ANGLE.
    # Round 3 R1: idle still goes to hold in the air (no alarm), so that SD
    # flipped to ground control never gets throttle low.
    pilot = idle_pilot()
    lines = []
    for i in range(30):
        manual = fly(6 + 10 * i, modes=ARMED | ANGLE)
        cmd, said = pilot.step(inputs(t=manual), 0.1 * i)
        assert cmd == pc_hold.HOLD_CENTRE  # round 4: at once with the pilot
        if said is not None:
            lines.append(said)
    assert len(lines) == 1 and "the pilot flies, 6 cm while idle" in lines[0]
    assert pilot.notice == pc_hold.PILOT_NOTICE
    assert pilot.alarm is None and pilot.mismatch is None


def test_sd_flipped_to_the_pc_in_the_air_never_gets_throttle_low():
    # round 3 R1 (blocker): idle sent 1000 us, HOLD off, until 0.3 s after
    # the override bit came on
    pilot = idle_pilot()
    for i in range(5):
        pilot.step(inputs(t=fly(100, modes=ARMED | ANGLE)), 0.1 * i)  # the pilot
    cmd, _ = pilot.step(inputs(t=fly(100, modes=ARMED | ANGLE | OVERRIDE)), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = pilot.step(inputs(t=fly(100)), 0.6)  # ALTHOLD on: holds
    assert cmd == pc_hold.HOLD_CENTRE and pilot.alarm is None


def test_idle_still_neutral_on_the_ground_and_when_disarmed():
    pilot = idle_pilot()
    for t in (0.0, 0.5, 1.0):
        assert (
            pilot.step(inputs(t=ground(modes=ARMED | ANGLE)), t)[0] == pc_hold.NEUTRAL
        )
        assert pilot.step(inputs(t=fly(80, modes=ANGLE)), t + 0.1)[0] == pc_hold.NEUTRAL


def test_hold_with_the_pilot_flying_raises_no_alarm():
    pilot = holding_pilot()
    for i in range(30):
        manual = fly(100 - 10 * i if i < 9 else 3, modes=ARMED | ANGLE)
        _, said = pilot.step(inputs(t=manual), 0.1 * i)
        assert said is None or "LANDED" in said, said
    # On the floor it ends in LANDED, whose red line asks for SA
    assert pilot.alarm in (None, pc_hold.LANDED_TEXT) and pilot.mismatch is None


def test_hold_goes_back_to_idle_when_disarmed():
    # E3: no way back from hold before; a later `a` gave 1500 + HOLD on the floor
    pilot = holding_pilot()
    cmd, said = pilot.step(inputs(t=ground(modes=OVERRIDE)), 0.0)
    assert cmd == pc_hold.NEUTRAL and pilot.phase == pc_hold.IDLE
    assert "disarmed" in said
    assert pilot.takeoff(1.0, inputs(t=ground()), 1.0).startswith("take-off")


def test_hold_goes_back_to_idle_when_the_pilot_has_it_on_the_ground():
    pilot = holding_pilot()
    on_floor = ground(modes=ARMED | ANGLE)  # armed, override off
    cmd, _ = pilot.step(inputs(t=on_floor), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = pilot.step(inputs(t=on_floor), 0.9)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=on_floor), 1.0)
    assert pilot.phase == pc_hold.LANDED and "on the ground (1 cm for 1 s)" in said
    assert cmd == STICKS.descend  # ALTHOLD never on, never raised: raw idle
    # round 4 E3: also with the override on (the PC's sticks) a hold on the
    # ground goes back to idle; before, a hop by the pilot then SD to the PC
    # left ALTHOLD on the floor with no way back
    on_floor_pc = holding_pilot()
    for t in (0.0, 0.9):
        cmd, _ = on_floor_pc.step(inputs(t=ground(modes=FLYING)), t)
        assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = on_floor_pc.step(inputs(t=ground(modes=FLYING)), 1.0)
    assert cmd == STICKS.descend and on_floor_pc.phase == pc_hold.LANDED


def test_landing_handed_to_the_pilot_holds_quietly():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(80)), 0.0)
    cmd, said = pilot.step(inputs(t=fly(60, modes=ARMED | ANGLE)), 1.0)
    assert cmd == pc_hold.HOLD_CENTRE and "the pilot flies" in said
    assert pilot.alarm is None


def test_althold_alarm_while_sinking_is_logged_once():
    # R4: the two alarms took turns every 20 ms
    pilot = reached_pilot()
    lines = []
    for i in range(50):  # loop 50 Hz, a message every 0.1 s, 80 cm/s down
        message = i // 5
        cm = 96 - 8 * message if message < 11 else 10
        sinking = fly(cm, modes=ARMED | ANGLE | OVERRIDE)
        _, said = pilot.step(inputs(t=sinking), 7.0 + 0.02 * i)
        if said is not None:
            lines.append(said)
    assert lines == [pc_hold.ALTHOLD_LOST_TEXT]
    # sinking without ALTHOLD is not a settings mismatch, though 80 cm/s
    assert pilot.speed.speed_cms() is not None and pilot.mismatch is None


def test_idle_airborne_timer_rides_rangefinder_gaps():
    # E4: every dropout restarted the 0.3 s timer. Round 6 R4: "air" needs
    # AIR_READINGS readings over 0.3 s and completes only on a reading, not
    # in a gap; a gap does not reset the count
    pilot = idle_pilot()
    high = fly(60, modes=ARMED | OVERRIDE)
    gap = fly(-1, modes=ARMED | OVERRIDE)
    steps = [(0.0, high), (0.1, gap), (0.2, high), (0.29, gap), (0.31, gap)]
    for t, tele_now in steps:
        cmd, _ = pilot.step(inputs(t=tele_now), t)
        assert cmd != pc_hold.NEUTRAL  # 2026-12-16: holds from the first 60
        assert pilot.where != pc_hold.AIR
    cmd, _ = pilot.step(inputs(t=fly(60, modes=ARMED | OVERRIDE)), 0.4)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.where == pc_hold.AIR


def test_fc_target_in_debug2_is_ignored_before_lift_off():
    # I5: a 0.3 m goal is inside the 50 cm lead while still on the ground
    pilot = climbing_pilot(target=0.3, sticks=AUTOPILOT)
    on_floor = dataclasses.replace(ground(modes=FLYING), debug=(1300, 100, 30, 0))
    cmd, said = pilot.step(inputs(t=on_floor), 3.0)
    assert cmd == AUTOPILOT.climb, said


def test_no_lift_off_says_the_motors_and_the_althold_throttle():
    # I6
    pilot = climbing_pilot()
    stuck = dataclasses.replace(ground(modes=FLYING), debug=(1480, 100, 50, 0))
    _, said = pilot.step(inputs(t=stuck), 6.3)
    assert "mean motor 1150" in said and "debug[0] 1480" in said


def test_diff_without_the_flight_set_up_is_refused(tmp_path):
    # R7, I2 (errors): altitude_source and the override mask
    full = APPROVED_DIFF.format(extra="")
    baro = full.replace("RANGEFINDER_ONLY", "RANGEFINDER_PREFER")
    refused_start(
        write_diff(tmp_path, text=baro), "altitude_source = RANGEFINDER_PREFER"
    )
    mask8 = full.replace("mask = 111", "mask = 8")
    refused_start(write_diff(tmp_path, text=mask8), "msp_override_channels_mask = 8")
    no_mask = full.replace("set msp_override_channels_mask = 111\n", "")
    refused_start(write_diff(tmp_path, text=no_mask), "does not set msp_override")


def test_printed_help_names_every_key():
    # E7: the start-up help stopped before k and q
    help_text = pc_hold.__doc__.split("\n\n")[2]
    for key in ("a ", "t [M]", "h ", "l ", "k ", "q "):
        assert "    " + key in help_text, key


def test_csv_row_has_speed_alarm_and_flags():
    # I7
    pilot = lifted_pilot()
    for i in range(1, 7):
        pilot.step(inputs(t=fly(12 + 10 * i)), 1.0 + 0.1 * i)
    named = dict(
        zip(pc_hold.CSV_HEADER, pc_hold.csv_row(2.0, live_with_data(), pilot, 2.0))
    )
    assert named["alarm"] == "MISMATCH" and named["lifted"] == 1
    assert float(named["pc_speed_cms"]) > 60 and named["correcting"] == 0
    assert len(named["wall_time"]) == 8
    # Round 6 I4: ground or air in every row
    assert named["where"] == "air" and named["floor_ok"] == 0


def test_live_note_feeds_the_page_and_the_csv_once():
    # I2: the event column was only filled inside run()
    live = pc_hold.Live()
    live.note(1.5, "target reached")
    live.note(1.6, "hold")
    assert live.messages[-1] == "[    1.6] hold"
    assert live.take_events() == "target reached | hold"
    assert live.take_events() == ""


def test_hover_samples_wait_for_the_settle_time():
    # R5/E5: distinct messages before HOVER_SETTLE_S must not count
    pilot = reached_pilot(sticks=AUTOPILOT)
    for i in range(10):
        pilot.step(inputs(t=fly(100, debug=(1600, 0, 0, 0))), 6.1 + 0.2 * i)
    assert pilot.hover.count == 0
    pilot.step(inputs(t=fly(100, debug=(1240, 0, 0, 0))), 9.1)
    assert pilot.hover.count == 1


def test_hover_samples_need_the_override_and_height():
    pilot = reached_pilot(sticks=AUTOPILOT)
    pilot.step(inputs(t=fly(100, modes=ARMED | ANGLE | ALTHOLD)), 9.5)  # pilot
    assert pilot.hover.count == 0
    low = reached_pilot(sticks=AUTOPILOT)
    low.step(inputs(t=fly(4)), 9.6)  # on the floor, the PC flies
    assert low.hover.count == 0 and low.phase == pc_hold.HOLD
    low.step(inputs(t=fly(100)), 9.7)
    assert low.hover.count == 1


def test_land_ground_check_needs_a_still_vario():
    # R5/E5: the vario test could be removed with no failure
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(60)), 0.0)
    moving = fly(4, vario_cms=20)
    pilot.step(inputs(t=moving), 1.0)
    cmd, _ = pilot.step(inputs(t=fly(4, vario_cms=20)), 3.1)
    assert cmd == STICKS.descend


def test_speed_alarm_also_while_landing():
    pilot = holding_pilot()
    pilot.land(inputs(t=fly(150)), 0.0)
    for i in range(1, 7):
        cmd, said = pilot.step(inputs(t=fly(150 - 15 * i)), 0.1 * i)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.mismatch is not None


def test_new_session_starts_the_speed_meter_over():
    pilot = reached_pilot()
    for i, t in enumerate((6.9, 7.0, 7.1, 7.2, 7.3)):
        pilot.step(inputs(t=fly(100 + i % 2)), t)
    pilot.on_new_session(inputs(t=fly(100)))
    # about 100 cm before the session, 140 cm after: not a speed
    for i, t in enumerate((7.45, 7.55, 7.65)):
        cmd, said = pilot.step(inputs(t=fly(140 + i)), t)
    assert pilot.mismatch is None, said


def test_pilot_flying_fast_in_althold_is_no_mismatch():
    # R3: SD at the pilot with ALTHOLD on: the radio's stick, not the diff
    pilot = holding_pilot()
    pilot_althold = ARMED | ANGLE | ALTHOLD  # override off
    for i in range(10):
        cmd, said = pilot.step(inputs(t=fly(20 + 10 * i, modes=pilot_althold)), 0.1 * i)
        assert cmd == pc_hold.HOLD_CENTRE and said is None, said
    assert pilot.mismatch is None and pilot.alarm is None


def test_hover_samples_wait_again_after_an_overshoot():
    # the land stick of the correction is not a hover throttle
    pilot = reached_pilot(sticks=AUTOPILOT)
    pilot.step(inputs(t=fly(125)), 9.0)  # corrects
    _, said = pilot.step(inputs(t=fly(100)), 10.0)  # 25 cm/s down
    assert said.startswith("back at 100 cm")
    for i in range(1, 10):
        pilot.step(inputs(t=fly(100, debug=(1240, 0, 0, 0))), 10.0 + 0.3 * i)
    assert pilot.hover.count == 0  # 10.0 + 2.7 s: still settling
    pilot.step(inputs(t=fly(100, debug=(1240, 0, 0, 0))), 13.1)
    assert pilot.hover.count == 1 and pilot.alarm is None


def test_diff_needs_both_override_bits_and_the_altitude_source(tmp_path):
    full = APPROVED_DIFF.format(extra="")
    no_aux3 = full.replace("mask = 111", "mask = 47")  # 1+2+4+8+32: no 64
    refused_start(write_diff(tmp_path, text=no_aux3), "msp_override_channels_mask = 47")
    no_throttle = full.replace("mask = 111", "mask = 107")  # 111 - 4
    refused_start(
        write_diff(tmp_path, text=no_throttle), "msp_override_channels_mask = 107"
    )
    no_source = full.replace("set altitude_source = RANGEFINDER_ONLY\n", "")
    refused_start(write_diff(tmp_path, text=no_source), "does not set altitude_source")


# ---------- review round 3 (2026-12-15) ----------


def engaging_with(debug, alt_cm=0):
    """AUTOPILOT_ALTITUDE sticks after `t`; the FC reports ALTHOLD with `debug`."""
    pilot = engaging_pilot(sticks=AUTOPILOT)
    on_floor = dataclasses.replace(ground(modes=FLYING, alt_cm=alt_cm), debug=debug)
    cmd, said = pilot.step(inputs(t=on_floor), 0.2)
    return pilot, cmd, said


def test_climb_waits_for_this_althold_s_debug():
    # round 3 R2 + round 4 R2/I1: the last landing's target (-40) is still in
    # debug[]; the climb starts only with values of this ALTHOLD, so no jump
    # reaches the FC-target meter
    pilot, cmd, _ = engaging_with((1150, 100, -40, 2))
    assert pilot.phase == pc_hold.ENGAGE and cmd == pc_hold.HOLD_CENTRE
    fresh = dataclasses.replace(ground(modes=FLYING), debug=(1240, 100, 1, 1))
    cmd, said = pilot.step(inputs(t=fresh), 0.3)
    assert pilot.phase == pc_hold.TAKEOFF and cmd == AUTOPILOT.climb, said
    for i in range(10):  # the target from 1, 20 cm/s
        moving = dataclasses.replace(
            ground(modes=FLYING), debug=(1300, 100, 3 + 2 * i, 0)
        )
        cmd, said = pilot.step(inputs(t=moving), 0.4 + 0.1 * i)
        assert cmd == AUTOPILOT.climb, said
    assert pilot.mismatch is None


def test_an_fc_without_autopilot_altitude_cancels_the_take_off():
    # round 4 R2/I1: the diff says AUTOPILOT_ALTITUDE, the FC has NONE:
    # debug[] stays 0 and both FC-target checks would be off
    pilot, cmd, _ = engaging_with((0, 0, 0, 0))
    assert pilot.phase == pc_hold.ENGAGE and cmd == pc_hold.HOLD_CENTRE
    zeros = dataclasses.replace(ground(modes=FLYING), debug=(0, 0, 0, 0))
    cmd, said = pilot.step(inputs(t=zeros), 1.1)
    assert cmd == AUTOPILOT.descend and pilot.phase == pc_hold.LANDED
    assert "debug[0] = 0" in said and "debug_mode AUTOPILOT_ALTITUDE saved" in said


def test_autopilot_debug_shape():
    s = pc_hold.althold_curve.APPROVED
    tele = dataclasses.replace(ground(modes=FLYING), debug=(1240, 100, 2, 1))
    assert pc_hold.autopilot_debug_problem(tele, s) is None
    for debug, word in (
        ((1099, 100, 0, 0), "debug[0]"),
        ((1501, 100, 0, 0), "debug[0]"),
        ((1240, 99, 0, 0), "debug[1]"),
        ((1240, 201, 0, 0), "debug[1]"),
        ((1240, 100, 16, 0), "debug[2]"),
        ((1240, 100, 150, 140), "debug[2]"),  # a flight that ended in the air
        ((1240, 100, 0, -16), "debug[3]"),
    ):
        bad = dataclasses.replace(tele, debug=debug)
        assert word in pc_hold.autopilot_debug_problem(bad, s), debug
    edge = dataclasses.replace(tele, debug=(1100, 200, 15, -15))
    assert pc_hold.autopilot_debug_problem(edge, s) is None


def test_overshoot_correction_gives_up_when_the_drone_does_not_come_down():
    # R5: no time or fall limit before
    pilot = overshooting_pilot()  # 125 cm at 7.0 s
    for t in (7.5, 8.5, 9.0):
        cmd, _ = pilot.step(inputs(t=fly(125)), t)
        assert cmd == STICKS.descend
    cmd, said = pilot.step(inputs(t=fly(125)), 9.1)
    assert cmd == pc_hold.HOLD_CENTRE and "correction stopped" in said
    assert "lower in 2 s" in said and not pilot.correcting
    cmd, said = pilot.step(inputs(t=fly(125)), 9.2)  # no new correction
    assert cmd == pc_hold.HOLD_CENTRE and said is None


def test_overshoot_correction_has_a_time_limit():
    pilot = overshooting_pilot()  # 25 cm over the target: max(4, 2 x 1.25) = 4 s
    for t, cm in ((8.5, 123), (10.0, 121), (10.9, 120)):
        cmd, _ = pilot.step(inputs(t=fly(cm)), t)
        assert cmd == STICKS.descend
    cmd, said = pilot.step(inputs(t=fly(119)), 11.1)
    assert cmd == pc_hold.HOLD_CENTRE and "time limit" in said


def test_one_rangefinder_outlier_is_no_mismatch():
    # I2: one 140 cm reading in a hold at 100 cm read as +80 cm/s for good
    pilot = reached_pilot()
    # The outlier reads fast twice, 0.5 s apart: as the newest sample, then
    # as the oldest one in the window. Not twice in a row: no mismatch.
    heights = [100] * 5 + [140] + [100] * 8
    for i, cm in enumerate(heights):
        pilot.step(inputs(t=fly(cm)), 7.0 + 0.1 * i)
    assert pilot.mismatch is None


def test_one_message_counts_once_at_50_hz():
    pilot = reached_pilot()
    for i in range(5):
        pilot.step(inputs(t=fly(100)), 7.0 + 0.1 * i)
    fast = fly(150)  # one message, seen by 5 loop passes
    for i in range(5):
        pilot.step(inputs(t=fast), 7.5 + 0.02 * i)
    assert pilot.mismatch is None


def test_fc_target_racing_during_an_overshoot_correction_is_a_mismatch():
    # E3: the land stick on an FC with climb rate 30 moves the target at 162 cm/s
    pilot = reached_pilot(sticks=AUTOPILOT)
    cmd, _ = pilot.step(inputs(t=fly(125, debug=(1300, 100, 100, 125))), 7.0)
    assert pilot.correcting
    for i in range(1, 8):
        racing = fly(125 - i, debug=(1300, 100, 100 - 16 * i, 125 - i))
        cmd, said = pilot.step(inputs(t=racing), 7.0 + 0.1 * i)
        if pilot.mismatch is not None:
            break
    assert cmd == pc_hold.HOLD_CENTRE and "FC target" in said
    named = dict(
        zip(pc_hold.CSV_HEADER, pc_hold.csv_row(8.0, live_with_data(), pilot, 8.0))
    )
    assert float(named["fc_target_cms"]) < -100  # I4: the FC-target rate column


def test_fc_target_jump_in_a_plain_hold_is_no_mismatch():
    # the PC does not move the target in hold: debug[2] is not tracked there
    pilot = reached_pilot(sticks=AUTOPILOT)
    for i in range(8):
        pilot.step(
            inputs(t=fly(100, debug=(1300, 100, 100 + 8 * i, 100))), 7.0 + 0.1 * i
        )
    assert pilot.mismatch is None


def test_mismatch_comes_before_the_althold_alarm():
    pilot = holding_pilot()
    pilot.mismatch = "x"
    pilot.mismatch_text = pc_hold.SPEED_TEXT
    pilot.althold_alarm = True
    assert pilot.alarm == pc_hold.SPEED_TEXT


def test_overshoot_correction_ends_on_the_rangefinder_only():
    pilot = overshooting_pilot()
    cmd, _ = pilot.step(inputs(t=fly(110, alt_cm=90)), 7.6)  # FC altitude below
    assert cmd == STICKS.descend and pilot.correcting
    cmd, said = pilot.step(inputs(t=fly(99, alt_cm=130)), 8.0)  # FC altitude above
    assert cmd == pc_hold.HOLD_CENTRE and said.startswith("back at 99 cm")


def test_no_althold_alarm_on_the_ground():
    pilot = holding_pilot()
    cmd, said = pilot.step(
        inputs(t=ground(modes=ARMED | ANGLE | OVERRIDE, range_cm=2)), 0.0
    )
    assert cmd == pc_hold.HOLD_CENTRE and said is None and pilot.alarm is None


def test_hold_does_not_go_to_idle_on_stale_telemetry():
    pilot = holding_pilot()
    for t in (0.0, 1.0, 2.0):
        cmd, _ = pilot.step(inputs(t=ground(modes=OVERRIDE), tele_age=0.6), t)
        assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD


def test_pilot_ground_time_restarts_after_a_hop():
    pilot = holding_pilot()
    on_floor = ground(modes=ARMED | ANGLE)
    pilot.step(inputs(t=on_floor), 0.0)
    pilot.step(inputs(t=ground(modes=ARMED | ANGLE)), 0.6)
    pilot.step(inputs(t=fly(30, modes=ARMED | ANGLE)), 0.7)
    # Round 6: from 30 cm the floor needs a descent (15), not a jump
    pilot.step(inputs(t=fly(15, modes=ARMED | ANGLE)), 0.75)
    for t in (0.8, 1.5):
        cmd, _ = pilot.step(inputs(t=ground(modes=ARMED | ANGLE)), t)
        assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = pilot.step(inputs(t=ground(modes=ARMED | ANGLE)), 1.8)
    # It went to 30 cm (may have flown) and ALTHOLD is off: the centre stick
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.LANDED


def test_idle_clears_the_althold_alarm_and_lifted():
    # I4/E4: `lifted` stayed 1 in the CSV after the flight
    pilot = lifted_pilot()
    pilot.althold_alarm = True
    pilot.step(inputs(t=ground(modes=OVERRIDE)), 2.0)  # disarmed
    pilot.step(inputs(t=ground(modes=OVERRIDE)), 2.1)
    assert pilot.phase == pc_hold.IDLE
    assert not pilot.althold_alarm and not pilot.lifted


def test_csv_shows_the_althold_alarm_and_the_correction():
    pilot = overshooting_pilot()
    named = dict(
        zip(pc_hold.CSV_HEADER, pc_hold.csv_row(7.0, live_with_data(), pilot, 7.0))
    )
    assert named["correcting"] == 1 and named["alarm"] == ""
    pilot.althold_alarm = True
    named = dict(
        zip(pc_hold.CSV_HEADER, pc_hold.csv_row(7.1, live_with_data(), pilot, 7.1))
    )
    assert named["alarm"] == "NO_ALTHOLD"


def test_page_text_has_no_fixed_battery_or_mask():
    # R6: the page said 14.0 V and mask 111 whatever the arguments
    page = pc_hold.PAGE
    assert "14.0 V" not in page and "mask 111" not in page


def test_automatic_landing_waits_for_the_overshoot_correction():
    pilot = reached_pilot(hold_s=1.5)  # lands by itself at 7.5 s
    cmd, _ = pilot.step(inputs(t=fly(125)), 7.0)
    assert pilot.correcting
    cmd, _ = pilot.step(inputs(t=fly(124)), 7.6)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.HOLD
    pilot.step(inputs(t=fly(100)), 8.0)  # back at the target: now it lands
    cmd, said = pilot.step(inputs(t=fly(100)), 8.1)
    assert pilot.phase == pc_hold.LAND, said


def test_a_new_take_off_may_correct_again():
    pilot = overshooting_pilot()
    for t in (7.5, 8.5, 9.0, 9.1):
        pilot.step(inputs(t=fly(125)), t)
    assert pilot.correction_off
    pilot._reached("next flight", 20.0)
    cmd, _ = pilot.step(inputs(t=fly(125)), 21.0)
    assert cmd == STICKS.descend and pilot.correcting


def test_page_shows_the_mismatch_notice():
    assert "else if(d.notice){banner=d.notice;" in pc_hold.PAGE


def test_no_overshoot_correction_while_the_pilot_flies():
    pilot = reached_pilot()
    cmd, said = pilot.step(inputs(t=fly(140, modes=ARMED | ANGLE | ALTHOLD)), 7.0)
    assert cmd == pc_hold.HOLD_CENTRE and not pilot.correcting, said
    cmd, said = pilot.step(inputs(t=fly(140)), 7.5)  # SD back: hold here
    assert cmd == pc_hold.HOLD_CENTRE and not pilot.correcting
    assert "landing by itself in 60 s" in said
    for t in (8.0, 30.0, 67.4):  # no correction at 140 cm: the pilot left it there
        cmd, _ = pilot.step(inputs(t=fly(140)), t)
        assert cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=fly(140)), 67.5)
    assert cmd == STICKS.descend and pilot.phase == pc_hold.LAND, said


# ---------- review round 4 (2026-12-15) ----------

PILOT_FLIES = ARMED | ANGLE  # SD at the pilot: override off


def test_idle_holds_when_the_pilot_flies_without_a_reading():
    # R1: the MTF gives -1 while the pilot flies; SD to the PC then got 1000 us
    pilot = idle_pilot()
    blind = fly(-1, modes=PILOT_FLIES)
    for t in (0.0, 0.1, 0.2):
        cmd, _ = pilot.step(inputs(t=blind), t)
        assert cmd == pc_hold.NEUTRAL
    cmd, said = pilot.step(inputs(t=blind), 0.31)
    assert cmd == pc_hold.HOLD_CENTRE and "no rangefinder reading" in said
    cmd, _ = pilot.step(inputs(t=fly(-1)), 0.4)  # SD to the PC
    assert cmd == pc_hold.HOLD_CENTRE


def test_idle_on_the_ground_rides_dropouts_with_the_override_on():
    # before `t` (SD at ground control) dropouts on the floor stay neutral
    pilot = idle_pilot()
    pilot.step(inputs(t=ground()), 0.0)
    for t in (0.1, 0.5, 2.0):
        cmd, _ = pilot.step(inputs(t=ground(range_cm=-1)), t)
        assert cmd == pc_hold.NEUTRAL


def test_idle_holds_on_stale_telemetry_after_seeing_the_drone_high():
    # R1/I3: stale telemetry after 120 cm gave 1000 us, and again for 0.3 s
    # once it came back
    # Round 5 E2: one unconfirmed high reading must not arm it; once the
    # tracker says "air" (IDLE_AIRBORNE_S), stale telemetry holds
    # 2026-12-16: the 120 cm reading already holds; stale telemetry after
    # it keeps holding
    pilot = idle_pilot()
    pilot.step(inputs(t=fly(120, modes=ARMED | ANGLE | OVERRIDE)), 0.0)
    cmd, _ = pilot.step(
        inputs(t=fly(120, modes=ARMED | ANGLE | OVERRIDE), tele_age=0.8), 0.1
    )
    assert cmd == pc_hold.HOLD_CENTRE and pilot.where == pc_hold.GROUND
    idle_air = idle_pilot()
    idle_air.where = pc_hold.AIR  # as after IDLE_AIRBORNE_S of high readings
    cmd, said = idle_air.step(
        inputs(t=fly(120, modes=ARMED | ANGLE | OVERRIDE), tele_age=0.8), 0.2
    )
    assert cmd == pc_hold.HOLD_CENTRE and "known to be in the air" in said
    # Last seen on the floor, then stale: the armed state is not known any
    # more, so no throttle low: the last command was neutral (a gap),
    # then a floor reading again gives LANDED (the latch is gone)
    stale_ground = idle_pilot()
    stale_ground.step(inputs(t=ground()), 0.0)
    cmd, _ = stale_ground.step(inputs(t=ground(), tele_age=0.8), 0.1)
    assert cmd != pc_hold.NEUTRAL and not stale_ground.preflight_ok


def test_speed_meter_worked_example():
    meter = pc_hold.SpeedMeter()
    for t, cm in (
        (0.0, 100),
        (0.1, 102),
        (0.2, 140),
        (0.3, 106),
        (0.4, 108),
        (0.5, 110),
    ):
        meter.add(inputs(t=fly(cm), tele_age=0.0), t)
    assert abs(meter.speed_cms() - 20.0) < 1e-6


def test_speed_meter_needs_five_samples_and_skips_repeats():
    meter = pc_hold.SpeedMeter()
    for t, cm in ((0.0, 100), (0.1, 110), (0.2, 120), (0.3, 130)):
        meter.add(inputs(t=fly(cm), tele_age=0.0), t)
    assert meter.speed_cms() is None  # 4 samples
    meter.add(inputs(t=fly(130), tele_age=0.0), 0.4)  # the same reading again
    assert len(meter.samples) == 4


def test_one_outlier_repeated_in_two_messages_is_no_mismatch():
    # R4: the ESP copies the last reading into every message
    pilot = reached_pilot()
    heights = [100] * 5 + [140, 140] + [100] * 10
    for i, cm in enumerate(heights):
        pilot.step(inputs(t=fly(cm)), 7.0 + 0.1 * i)
    assert pilot.mismatch is None


def test_one_outlier_with_bunched_arrivals_is_no_mismatch():
    # I2/E1: arrivals 0.45 / 0.50 s apart gave a sticky mismatch (8 % of runs)
    jitter = [0.0, 0.03, -0.03, 0.02, -0.02, 0.03, -0.03, 0.0, 0.02, -0.02]
    for start in range(len(jitter)):
        pilot = reached_pilot()
        for i in range(16):
            cm = 140 if i == 6 else 100 + (i % 2)
            t = 7.0 + 0.1 * i + jitter[(start + i) % len(jitter)]
            pilot.step(inputs(t=fly(cm)), t)
        assert pilot.mismatch is None, start


def test_a_real_fast_climb_is_still_a_mismatch():
    pilot = reached_pilot()
    for i in range(12):
        pilot.step(inputs(t=fly(100 + 8 * i)), 7.0 + 0.1 * i)  # 80 cm/s
    assert pilot.mismatch is not None and "drone +80 cm/s" in pilot.mismatch


def test_handback_after_a_fast_pilot_climb_is_no_mismatch():
    # R3: the meter still held the pilot's climb when SD came back
    pilot = reached_pilot()
    for i in range(8):
        pilot.step(
            inputs(t=fly(100 + 10 * i, modes=PILOT_FLIES | ALTHOLD)), 7.0 + 0.1 * i
        )
    for i in range(8):
        pilot.step(inputs(t=fly(171 + (i % 2))), 7.8 + 0.1 * i)
    assert pilot.mismatch is None


def test_correction_cut_by_stale_telemetry_does_not_start_again():
    # R5: it restarted with a new budget after every gap
    pilot = overshooting_pilot()
    cmd, said = pilot.step(inputs(t=fly(125), tele_age=0.6), 7.6)
    assert cmd == pc_hold.HOLD_CENTRE and "no new correction" in said
    cmd, said = pilot.step(inputs(t=fly(125)), 7.7)
    assert cmd == pc_hold.HOLD_CENTRE and not pilot.correcting


def test_takeover_drops_the_correction_and_the_automatic_landing():
    # R6/E2/E4/I6: the land stick came back with SD, the landing was blocked
    # or lost without a word
    pilot = overshooting_pilot()  # reached at 6.0, lands at 66.0
    cmd, said = pilot.step(inputs(t=fly(125, modes=PILOT_FLIES | ALTHOLD)), 7.1)
    assert cmd == pc_hold.HOLD_CENTRE and "the pilot took over" in said
    assert not pilot.correcting and pilot.land_at is None
    assert pilot.alarm is None and pilot.notice == pc_hold.PILOT_NOTICE_LAND
    for t in (30.0, 70.0):  # no landing while the pilot flies
        cmd, _ = pilot.step(inputs(t=fly(90, modes=PILOT_FLIES | ALTHOLD)), t)
        assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD
    assert pilot.land(inputs(t=fly(90, modes=PILOT_FLIES | ALTHOLD)), 70.1).startswith(
        "l refused: the pilot flies"
    )
    cmd, said = pilot.step(inputs(t=fly(90)), 71.0)  # SD back
    assert cmd == pc_hold.HOLD_CENTRE and "landing by itself in 60 s" in said
    cmd, said = pilot.step(inputs(t=fly(90)), 131.0)
    assert pilot.phase == pc_hold.LAND, said


def test_takeover_of_a_landing_lands_again_after_the_handback():
    pilot = holding_pilot()
    pilot.step(inputs(t=fly(80)), 0.0)  # the PC flies
    pilot.land(inputs(t=fly(80)), 0.1)
    cmd, said = pilot.step(inputs(t=fly(70, modes=PILOT_FLIES | ALTHOLD)), 0.5)
    assert pilot.phase == pc_hold.HOLD and "the pilot took over" in said
    _, said = pilot.step(inputs(t=fly(70)), 1.0)
    assert "landing by itself in 60 s" in said


def test_handback_of_a_plain_hold_waits_for_l():
    pilot = holding_pilot()  # `h`: no automatic landing
    pilot.step(inputs(t=fly(80)), 0.0)
    pilot.step(inputs(t=fly(80, modes=PILOT_FLIES | ALTHOLD)), 0.1)
    cmd, said = pilot.step(inputs(t=fly(80)), 0.2)
    assert cmd == pc_hold.HOLD_CENTRE and "l lands" in said and pilot.land_at is None


def test_handback_on_the_ground_is_idle_at_once():
    # E3: a hop by the pilot, then SD to the PC on the floor
    pilot = idle_pilot()
    pilot.step(inputs(t=fly(30, modes=PILOT_FLIES)), 0.0)
    assert pilot.phase == pc_hold.HOLD
    # Round 6: the hop (one 30 cm reading) never made it "air"; the hold
    # goes back to idle after a floor run of 1 s, also once SD is back
    cmd, _ = pilot.step(inputs(t=ground(modes=PILOT_FLIES)), 0.3)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=ground()), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE and "last known on the ground" in said
    cmd, said = pilot.step(inputs(t=ground()), 1.3)
    assert pilot.phase == pc_hold.LANDED and "on the ground (1 cm for 1 s)" in said


def test_alarms_are_notices_while_the_pilot_flies():
    # I5/E5: 'SD to pilot NOW' stayed red with the pilot already flying
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(90, modes=ARMED | ANGLE | OVERRIDE)), 7.0)
    assert pilot.alarm == pc_hold.ALTHOLD_LOST_TEXT
    pilot.step(inputs(t=fly(90, modes=PILOT_FLIES)), 7.1)
    assert pilot.alarm is None and pilot.notice == pc_hold.PILOT_NOTICE_LAND
    pilot.mismatch = "x"
    pilot.mismatch_text = pc_hold.SPEED_TEXT
    assert pilot.alarm is None and pilot.notice == pc_hold.MISMATCH_NOTICE
    pilot.step(inputs(t=fly(90, modes=ARMED | ANGLE | OVERRIDE)), 7.2)  # SD back
    assert pilot.alarm == pc_hold.SPEED_TEXT


def test_two_messages_in_a_row_make_a_mismatch():
    # FAST_MESSAGES: an accelerating climb is fast in one message first
    pilot = reached_pilot()
    for i, cm in enumerate((100, 101, 100, 101)):
        pilot.step(inputs(t=fly(cm)), 7.0 + 0.1 * i)
    climb = (110, 130, 150)
    fast = None
    for i, cm in enumerate(climb):
        message = fly(cm)
        for k in range(5):  # one message, 5 loop passes
            pilot.step(inputs(t=message), 7.4 + 0.1 * i + 0.02 * k)
        if pilot.speed.speed_cms() is not None and pilot.speed.speed_cms() > 60:
            fast = i
            break
    assert fast is not None and pilot.mismatch is None  # one fast message
    pilot.step(inputs(t=fly(170)), 7.5 + 0.1 * fast)
    assert pilot.mismatch is not None  # the next one makes two


def test_fast_messages_must_be_in_a_row():
    # 100 / 140 every other message: the medians flip fast, calm, fast...
    pilot = reached_pilot()
    pattern = [100, 101, 100, 101, 100, 140, 100, 140, 100, 101, 100, 140, 100, 101]
    for i, cm in enumerate(pattern):
        pilot.step(inputs(t=fly(cm)), 7.0 + 0.1 * i)
    assert pilot.mismatch is None


def test_fc_target_racing_while_landing_is_a_mismatch():
    # the land stick on an FC with climb rate 30 moves the target at 162 cm/s
    pilot = reached_pilot(sticks=AUTOPILOT)
    pilot.land(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 7.0)
    for i in range(1, 8):
        racing = fly(100 - 2 * i, debug=(1240, 100, 100 - 16 * i, 100 - 2 * i))
        cmd, said = pilot.step(inputs(t=racing), 7.0 + 0.1 * i)
        if pilot.mismatch is not None:
            break
    assert cmd == pc_hold.HOLD_CENTRE and "FC target" in said


def test_a_new_flight_starts_a_new_hover_log():
    pilot = reached_pilot(sticks=AUTOPILOT)
    pilot.step(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 9.5)
    assert pilot.hover.count == 1
    pilot.step(inputs(t=ground(modes=OVERRIDE)), 10.0)  # disarmed: idle, no summary
    assert pilot.phase == pc_hold.IDLE and pilot.hover.count == 1
    pilot.takeoff(1.0, inputs(t=ground()), 20.0)
    pilot.step(inputs(t=ground(modes=FLYING)), 20.1)
    pilot.step(inputs(t=fly(12)), 20.5)
    pilot.step(inputs(t=fly(96)), 25.0)
    assert pilot.phase == pc_hold.HOLD and pilot.hover.count == 0


def test_handback_while_the_drone_still_rises_is_no_mismatch():
    # R3: the pilot climbs at 80 cm/s and hands back; the drone coasts on
    # (the reviewer's run: 121, 127, 131, 133 cm)
    pilot = idle_pilot()
    for i in range(14):
        pilot.step(inputs(t=fly(10 + 8 * i, modes=PILOT_FLIES | ALTHOLD)), 0.1 * i)
    for i, cm in enumerate((121, 127, 131, 133, 134, 133, 134)):
        pilot.step(inputs(t=fly(cm)), 1.4 + 0.1 * i)
    assert pilot.mismatch is None


def test_a_disarm_forgets_the_interrupted_flight():
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(100, modes=PILOT_FLIES | ALTHOLD)), 7.0)
    assert pilot.land_on_handback
    pilot.step(inputs(t=ground(modes=ANGLE)), 8.0)  # the pilot lands, disarms
    assert pilot.phase == pc_hold.IDLE and not pilot.land_on_handback
    for i, t in enumerate((9.0, 9.1, 9.2, 9.3)):  # flies again by radio: "air"
        pilot.step(inputs(t=fly(60 + i, modes=PILOT_FLIES)), t)
    _, said = pilot.step(inputs(t=fly(60)), 9.5)  # and hands back
    assert "l lands" in said and pilot.land_at is None


# ---------- round 6: one ground/air decision (review round 5) ----------


def test_false_low_readings_at_one_metre_never_go_idle():
    # Round 5 I1: 1 s of 1-5 cm readings during a PC hold at 1 m sent the
    # throttle low in the air. The low run came from 96 cm: no ground
    pilot = reached_pilot()
    assert pilot.where == pc_hold.AIR
    for i in range(30):  # 3 s of a false 3 cm
        cmd, _ = pilot.step(inputs(t=fly(3)), 7.0 + 0.1 * i)
        assert cmd != pc_hold.NEUTRAL and pilot.phase == pc_hold.HOLD
    assert pilot.where == pc_hold.AIR


def test_a_real_descent_is_the_ground_after_hold_to_idle_s():
    # The pilot lands (override off): 60, 40, 20, 10, then the floor
    pilot = reached_pilot()
    for i, cm in enumerate((60, 40, 20, 10)):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), 7.0 + 0.1 * i)
    cmd, _ = pilot.step(inputs(t=ground(modes=PILOT_FLIES)), 7.4)
    assert cmd == pc_hold.HOLD_CENTRE  # the run starts after 10 cm
    cmd, _ = pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 8.0)  # a gap
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 8.4)
    # the run ends its 1 s in the gap: ground, but no floor reading now
    assert pilot.where == pc_hold.GROUND and cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=ground(modes=PILOT_FLIES)), 8.5)
    assert pilot.phase == pc_hold.LANDED and "on the ground (1 cm for 1 s)" in said


def test_a_reading_above_the_floor_ends_the_ground_run():
    pilot = reached_pilot()
    for i, cm in enumerate((40, 20, 3, 3)):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), 7.0 + 0.1 * i)
    pilot.step(inputs(t=fly(30, modes=PILOT_FLIES)), 7.5)  # it went up again
    for t in (7.6, 8.4):
        cmd, _ = pilot.step(inputs(t=ground(modes=PILOT_FLIES)), t)
        assert cmd == pc_hold.HOLD_CENTRE  # 30 -> 1 is no descent
    assert pilot.where == pc_hold.AIR


def test_handback_on_the_floor_in_a_gap_holds_without_alarm():
    # Round 5 R1/E1: SD to the PC on the floor during an MTF gap. The PC
    # holds (no floor reading: never throttle low), with no red alarm, and
    # goes to idle on the first floor reading
    pilot = idle_pilot()
    pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 0.0)
    cmd, _ = pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 0.4)
    assert pilot.phase == pc_hold.HOLD and pilot.where == pc_hold.GROUND
    cmd, said = pilot.step(inputs(t=fly(-1, modes=ARMED | ANGLE | OVERRIDE)), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE and "no floor reading for 1 s now" in said
    for t in (0.6, 2.0, 3.0):  # ALTHOLD off, long after the HOLD: no alarm
        cmd, _ = pilot.step(inputs(t=fly(-1, modes=ARMED | ANGLE | OVERRIDE)), t)
        assert cmd == pc_hold.HOLD_CENTRE and pilot.alarm is None
    cmd, _ = pilot.step(inputs(t=ground()), 3.1)
    assert cmd == pc_hold.HOLD_CENTRE  # one floor reading is not enough
    cmd, _ = pilot.step(inputs(t=ground()), 4.2)  # 1 s after 3.1 (float)
    assert cmd != pc_hold.NEUTRAL and pilot.phase == pc_hold.LANDED


def test_handback_with_one_low_reading_in_the_air_holds():
    # Round 5 R3: one 1-5 cm reading at the hand-back made it idle
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(90, modes=PILOT_FLIES)), 7.0)
    cmd, said = pilot.step(inputs(t=fly(3)), 7.1)  # SD back, one false 3 cm
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD, said


def test_six_cm_on_the_floor_is_not_the_air():
    # Round 5 I4: a 6-10 cm floor reading must not make it "air" (with the
    # override on idle stays neutral); with the pilot it holds at once, and
    # SD back at 6 cm holds with no alarm until it reads the floor
    pc = idle_pilot()
    for i in range(10):
        cmd, _ = pc.step(inputs(t=fly(8, modes=ARMED | ANGLE | OVERRIDE)), 0.1 * i)
        assert cmd == pc_hold.HOLD_CENTRE  # 2026-12-16: above 5 cm ends the latch
    assert pc.where == pc_hold.GROUND
    pilot = idle_pilot()
    cmd, _ = pilot.step(inputs(t=fly(6, modes=PILOT_FLIES)), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = pilot.step(inputs(t=fly(6, modes=ARMED | ANGLE | OVERRIDE)), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE
    for t in (1.6, 3.0):
        pilot.step(inputs(t=fly(6, modes=ARMED | ANGLE | OVERRIDE)), t)
        assert pilot.alarm is None
    # Round 6 R5: a steady 6-10 cm in hold for 3 s: the near-floor notice
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE
    pilot.step(inputs(t=ground()), 3.1)
    cmd, _ = pilot.step(inputs(t=ground()), 4.2)  # 1 s after 3.1 (float)
    assert cmd != pc_hold.NEUTRAL and pilot.phase == pc_hold.LANDED


def test_a_climb_above_airborne_cm_is_the_air():
    pilot = idle_pilot()
    for i, t in enumerate((0.0, 0.2)):
        cmd, _ = pilot.step(inputs(t=fly(11 + i, modes=PILOT_FLIES)), t)
    assert pilot.where == pc_hold.GROUND
    pilot.step(inputs(t=fly(13, modes=PILOT_FLIES)), 0.3)
    assert pilot.where == pc_hold.AIR


def test_no_althold_alarm_right_after_the_handback():
    # Round 5 judge note: SD back in the air after the pilot flew without
    # ALTHOLD showed "DRONE WILL SINK" before the 5 Hz ALTHOLD bit came
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(90, modes=PILOT_FLIES)), 7.0)
    no_bit = fly(90, modes=ARMED | ANGLE | OVERRIDE)
    pilot.step(inputs(t=no_bit), 7.1)  # SD back
    pilot.step(inputs(t=no_bit), 7.9)
    assert pilot.alarm is None
    pilot.step(inputs(t=no_bit), 8.2)  # ENGAGE_TIMEOUT_S later: a real loss
    assert pilot.alarm == pc_hold.ALTHOLD_LOST_TEXT


def test_h_while_the_pilot_flies_cancels_the_landing_after_the_handback():
    # Round 5 R5/E3: h was undone by the hand-back landing
    pilot = reached_pilot()
    pilot.step(inputs(t=fly(90, modes=PILOT_FLIES)), 7.0)
    assert pilot.notice == pc_hold.PILOT_NOTICE_LAND
    pilot.hold_here(inputs(t=fly(90, modes=PILOT_FLIES)))
    assert pilot.notice == pc_hold.PILOT_NOTICE
    cmd, said = pilot.step(inputs(t=fly(90)), 8.0)
    assert "l lands, h stays" in said and pilot.land_at is None


def test_handback_after_a_mismatch_offers_no_landing():
    # Round 5 I5: the text offered l, which the mismatch refuses
    pilot = reached_pilot()
    pilot.mismatch = "x"
    pilot.step(inputs(t=fly(90, modes=PILOT_FLIES)), 7.0)
    cmd, said = pilot.step(inputs(t=fly(90)), 7.1)
    assert cmd == pc_hold.HOLD_CENTRE and "l refused" in said
    assert "l: now" not in said and pilot.land_at is None


def test_speed_meter_does_not_freeze_on_a_steady_reading():
    # Round 5 I7/E5: a value that stands still added no sample, so the old
    # (fast) speed stayed
    meter = pc_hold.SpeedMeter()
    for i, cm in enumerate((100, 110, 120, 130, 140, 150)):
        meter.add(inputs(t=fly(cm), tele_age=0.0), 0.1 * i)
    assert meter.speed_cms() > 60
    for i in range(6, 14):
        meter.add(inputs(t=fly(150), tele_age=0.0), 0.1 * i)
    # One sample every REPEAT_IS_NEW_S: the old fast samples left the window
    # (too few new ones for a speed: no measurement, not the old 100 cm/s)
    assert meter.speed_cms() is None
    assert all(value == 150 for _, value in meter.samples)


def test_a_gap_does_not_reset_the_fast_count():
    # Round 5 R2: a None speed reset fast_messages, so a mismatch needed
    # two fast messages with no gap between them
    pilot = reached_pilot()
    pilot.fast_messages = 1
    pilot.speed = pc_hold.SpeedMeter()  # no speed yet: no measurement
    pilot._mismatch_check(inputs(t=fly(100)), 7.0)
    assert pilot.fast_messages == 1


def test_one_sample_counts_once_in_the_fast_count():
    # Round 5 I3: the same sample in two messages counted twice
    pilot = reached_pilot()
    pilot.speed = pc_hold.SpeedMeter()
    for i, cm in enumerate((100, 110, 120, 130, 140, 150)):  # 100 cm/s
        pilot.speed.add(inputs(t=fly(cm), tele_age=0.0), 0.1 * i)
    assert pilot.speed.speed_cms() > pc_hold.SPEED_LIMIT_CMS
    pilot.fast_messages = 1
    # A new message with the newest value again (the ESP copied it): the
    # meter adds no sample, so this is no second fast measurement
    pilot.speed.add(inputs(t=fly(150), tele_age=0.0), 0.55)
    assert pilot.speed.grew is False
    pilot._mismatch_check(inputs(t=fly(150)), 7.0)
    assert pilot.fast_messages == 1 and pilot.mismatch is None


def test_engage_failure_text_is_not_contradictory():
    # Round 5 R6: "ALTHOLD not on after 1.0 s: ALTHOLD on, but ..."
    pilot = engaging_pilot(sticks=AUTOPILOT)
    old = ground(modes=FLYING)
    old = dataclasses.replace(old, debug=(1250, 100, -30, 0))
    cmd, said = pilot.step(inputs(t=old), 1.1)
    assert "ALTHOLD not on" not in said and "ALTHOLD on, but debug[]" in said
    pilot = engaging_pilot()
    cmd, said = pilot.step(inputs(t=ground()), 1.1)
    assert "ALTHOLD not on after 1.0 s: FC AUX3" in said


def test_new_session_forgets_the_old_ground():
    # The pilot may have flown while the link was down: unknown again
    pilot = idle_pilot()
    pilot.on_new_session(pc_hold.Inputs())
    assert pilot.phase == pc_hold.SETTLE and pilot.where is None
    cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE


# ---------- round 7: the ground/air decision after review round 6 ----------


def pilot_lands_through_a_gap():
    """The pilot took over a PC hold at 100 cm and came down through a gap
    that started at 25 cm: the floor run is not confirmed ("air" stays)."""
    pilot = reached_pilot()
    t = 7.0
    for cm in (90, 70, 50, 30, 25):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), t)
        t += 0.1
    for _ in range(6):
        pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), t)
        t += 0.1
    for _ in range(40):
        pilot.step(inputs(t=ground(modes=PILOT_FLIES)), t)
        t += 0.1
    assert pilot.where == pc_hold.AIR and pilot.phase == pc_hold.HOLD
    return pilot, t


def test_landed_through_a_gap_says_so_and_only_a_disarm_ends_it():
    # Round 6 R1/E2/I3: endless hold on the floor, "in the air", no notice
    pilot, t = pilot_lands_through_a_gap()
    cmd, said = pilot.step(inputs(t=ground()), t)  # SD back on the floor
    assert cmd == pc_hold.HOLD_CENTRE
    assert "came down from 25 cm, floor not confirmed" in said
    assert "in the air" not in said and pilot.land_at is None
    for _ in range(31):
        t += 0.1
        pilot.step(inputs(t=ground()), t)
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE
    # Challenger round 9 F2: "air" reading the floor looks like a false
    # reading at height, where the land stick would take the FC down: l is
    # refused, also with ALTHOLD on; the pilot, who sees it, disarms
    assert pilot.land(inputs(t=ground()), t).startswith("l refused")
    on = ground(modes=FLYING)  # the HOLD engaged ALTHOLD on the floor
    said = pilot.land(inputs(t=on), t)
    assert said.startswith("l refused") and "SEE it on the floor" in said, said
    cmd, said = pilot.step(inputs(t=ground(modes=OVERRIDE)), t + 0.1)  # SA
    assert pilot.phase == pc_hold.IDLE and cmd == pc_hold.NEUTRAL, said


def test_a_false_low_run_after_one_metre_is_no_ground_at_start():
    # Round 6 R2: with no decision yet, 100, 100, then a false 3 cm for 1 s
    # (FC altitude still 100) went idle and sent throttle low
    pilot = pc_hold.HoldPilot()
    t = 0.0
    for _ in range(2):
        pilot.step(inputs(t=fly(100)), t)
        t += 0.1
    for _ in range(20):
        cmd, _ = pilot.step(inputs(t=fly(3, alt_cm=100)), t)
        assert cmd == pc_hold.HOLD_CENTRE
        t += 0.1
    assert pilot.where != pc_hold.GROUND


def test_a_false_low_run_after_a_new_session_is_no_ground():
    pilot = idle_pilot()
    pilot.on_new_session(pc_hold.Inputs())  # stale: unknown
    t = 0.0
    for _ in range(2):
        pilot.step(inputs(t=fly(100)), t)
        t += 0.1
    for _ in range(20):
        cmd, _ = pilot.step(inputs(t=fly(3, alt_cm=100)), t)
        assert cmd == pc_hold.HOLD_CENTRE
        t += 0.1
    # The same false run with the FC altitude at 0 but after 100 cm: still no
    pilot = idle_pilot()
    pilot.on_new_session(pc_hold.Inputs())
    pilot.step(inputs(t=fly(100)), 0.0)
    for i in range(20):
        cmd, _ = pilot.step(inputs(t=fly(3, alt_cm=0)), 0.1 + 0.1 * i)
        assert cmd == pc_hold.HOLD_CENTRE


def test_start_on_the_floor_with_the_fc_altitude_at_zero_goes_idle():
    pilot = pc_hold.HoldPilot()
    for i in range(12):
        cmd, said = pilot.step(inputs(t=ground()), 0.1 * i)
    # Armed at the start (no sure disarm seen): LANDED, never throttle low
    assert cmd == pc_hold.HoldPilot().descend_cmd and pilot.phase == pc_hold.LANDED
    disarmed = pc_hold.HoldPilot()
    cmd, _ = disarmed.step(inputs(t=ground(modes=OVERRIDE)), 0.0)
    assert cmd == pc_hold.NEUTRAL and disarmed.phase == pc_hold.IDLE


def test_a_new_session_forgets_the_old_runs():
    # Round 6 E3: the old floor run went on in the new session
    pilot = pc_hold.HoldPilot()
    for i in range(3):
        pilot.step(inputs(t=ground()), 0.1 * i)
    pilot.on_new_session(pc_hold.Inputs())
    assert pilot.floor_since is None and pilot.reading_before is None
    cmd, _ = pilot.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 1.6)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase != pc_hold.IDLE


def test_a_false_low_run_while_landing_from_one_metre_does_not_end_it():
    # Round 6 I1/E1: l at 100, 98, 96, then a false 2 cm: "landed" at 1 m
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 7.0)
    pilot.step(inputs(t=fly(98)), 7.1)
    pilot.step(inputs(t=fly(96)), 7.2)
    t = 7.3
    for _ in range(25):  # 2.5 s of 2 cm, well before the 4.9 s plan
        cmd, said = pilot.step(inputs(t=fly(2)), t)
        assert cmd == STICKS.descend and pilot.phase == pc_hold.LAND, said
        t += 0.1


def test_a_real_landing_still_ends_after_one_second_on_the_floor():
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(30)), 7.0)
    t = 7.1
    for cm in (25, 20, 15, 10, 5):
        pilot.step(inputs(t=fly(cm)), t)
        t += 0.1
    for _ in range(12):
        cmd, said = pilot.step(inputs(t=fly(2)), t)
        t += 0.1
        if pilot.phase == pc_hold.LANDED:
            break
    assert pilot.phase == pc_hold.LANDED and "landed" in said


def test_handback_in_idle_without_a_floor_reading_holds():
    # Round 6 I2: SD back while idle at 7 cm, or in a gap, sent throttle low
    pilot = idle_pilot()
    for i, cm in enumerate((3, 5)):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), 0.1 * i)
    cmd, said = pilot.step(inputs(t=fly(7, modes=ARMED | ANGLE | OVERRIDE)), 0.2)
    assert cmd == pc_hold.HOLD_CENTRE and "no floor reading now" in said
    gap = idle_pilot()
    gap.step(inputs(t=fly(3, modes=PILOT_FLIES)), 0.0)
    gap.step(inputs(t=fly(-1, modes=PILOT_FLIES)), 0.1)
    cmd, said = gap.step(inputs(t=fly(-1, modes=ARMED | ANGLE | OVERRIDE)), 0.2)
    assert cmd == pc_hold.HOLD_CENTRE and "no floor reading now" in said
    floor = idle_pilot()  # on a floor reading: idle stays neutral (latch set)
    floor.step(inputs(t=fly(3, modes=PILOT_FLIES)), 0.0)
    cmd, _ = floor.step(inputs(t=fly(2, modes=ARMED | ANGLE | OVERRIDE)), 0.1)
    assert cmd == pc_hold.NEUTRAL and floor.phase == pc_hold.IDLE


def test_readings_swapping_4_and_7_never_flip_idle_and_hold():
    # Round 6 R3/E5: idle and hold swapped on every message
    pilot = idle_pilot()
    cmds = []
    for i in range(30):
        cm = 4 if i % 2 == 0 else 7
        cmd, _ = pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), 0.1 * i)
        cmds.append(cmd)
    changes = sum(1 for a, b in zip(cmds, cmds[1:]) if a != b)
    assert changes <= 1


def test_one_floor_reading_does_not_end_a_stalled_take_off_hold():
    # Round 6 R3: a take-off stalled at 9 cm, then one 5 cm reading: idle
    pilot = climbing_pilot()
    for i, cm in enumerate((3, 5, 7, 9)):
        pilot.step(inputs(t=fly(cm)), 0.3 + 0.1 * i)
    pilot._hold_state()  # the climb stopped (e.g. a gap)
    cmd, _ = pilot.step(inputs(t=fly(5)), 0.8)
    assert cmd == pc_hold.HOLD_CENTRE
    pilot.step(inputs(t=fly(4)), 1.3)
    cmd, said = pilot.step(inputs(t=fly(4)), 1.9)
    assert pilot.phase == pc_hold.LANDED and "for 1 s" in said


def test_air_needs_fresh_readings_not_age():
    # Round 6 R4: one 15 cm message getting older made it "air"
    for cm in (11, 15, 30):
        pilot = idle_pilot()
        one = fly(cm, modes=ARMED | ANGLE | OVERRIDE)
        for i in range(10):
            cmd, _ = pilot.step(inputs(t=one, tele_age=0.05 + 0.04 * i), 0.1 * i)
            assert cmd == pc_hold.HOLD_CENTRE, cm  # 2026-12-16: the latch ends
        assert pilot.where == pc_hold.GROUND


def test_air_needs_air_readings_readings():
    # Two readings 0.35 s apart are not enough: AIR_READINGS (3) in a row
    pilot = idle_pilot()
    high = fly(30, modes=ARMED | ANGLE | OVERRIDE)
    pilot.step(inputs(t=high), 0.0)
    pilot.step(inputs(t=fly(31, modes=ARMED | ANGLE | OVERRIDE)), 0.35)
    assert pilot.where == pc_hold.GROUND
    pilot.step(inputs(t=fly(32, modes=ARMED | ANGLE | OVERRIDE)), 0.4)
    assert pilot.where == pc_hold.AIR


def test_at_start_the_fc_altitude_must_agree_with_the_floor():
    # Round 6 R2: with no reading before, a 3 cm run with the FC altitude at
    # 100 cm is not the ground. Round 13 R2: nor LANDED (the FC thinks it is
    # at 1 m): it holds, and says so after 3 s
    pilot = pc_hold.HoldPilot()
    for i in range(35):
        cmd, _ = pilot.step(inputs(t=fly(3, alt_cm=100)), 0.1 * i)
        assert cmd == pc_hold.HOLD_CENTRE
    assert pilot.where is None and pilot.phase != pc_hold.LANDED
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE


def test_start_armed_on_a_7_cm_floor_raises_no_alarm():
    # Round 6 R5: a 7 cm floor at the start became "air" with the red
    # ALTHOLD alarm on the floor
    pilot = pc_hold.HoldPilot()
    for i in range(50):
        pilot.step(inputs(t=fly(7, modes=ARMED | ANGLE | OVERRIDE)), 0.1 * i)
    assert pilot.where is None and pilot.alarm is None
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE


def test_l_on_a_7_cm_floor_is_not_refused_as_in_the_air():
    pilot = idle_pilot()
    pilot.phase = pc_hold.HOLD  # "ground", reading 7 cm, ALTHOLD off
    said = pilot.land(inputs(t=fly(7, modes=ARMED | ANGLE | OVERRIDE)), 0.0)
    assert pilot.phase == pc_hold.LAND, said
    unknown = holding_pilot()  # no decision yet, 80 cm: refused
    said = unknown.land(inputs(t=fly(80, modes=ARMED | ANGLE | OVERRIDE)), 0.0)
    assert said.startswith("l refused") and "WILL SINK" in said


# ---------- round 8: the landing end and the floor after review round 7 ----------


def autopilot_reached():
    """Holding at 1 m with the FC target at 100 cm (debug[2]) by t = 6.5 s:
    an ALTHOLD that held a target above 20 cm (round 10 R1)."""
    pilot = reached_pilot(sticks=AUTOPILOT)
    for i in range(5):
        pilot.step(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 6.1 + 0.1 * i)
    assert pilot.target_was_high
    return pilot


def land_down_to(pilot, cm, t=7.0):
    """l at 100 cm, then the reading and the FC target down 2 cm every 0.1 s
    (20 cm/s, the land rate) to cm. Returns the next step time."""
    pilot.land(inputs(t=fly(100, debug=(1240, 100, 100, 100))), t)
    height = 100
    while height > cm:
        height = max(height - 2, cm)
        t += 0.1
        pilot.step(inputs(t=fly(height, debug=(1240, 100, height, height))), t)
    assert pilot.phase == pc_hold.LAND and pilot.mismatch is None
    return t + 0.1


def test_a_stuck_false_low_reading_never_ends_the_landing():
    # Round 7 R1: l at 100, 98, 96, then a stuck 2 cm (the FC believes it
    # too, so its target, debug[2], stays at 96): throttle low at 1 m
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 7.0)
    pilot.step(inputs(t=fly(98, debug=(1240, 100, 98, 98))), 7.1)
    pilot.step(inputs(t=fly(96, debug=(1240, 100, 96, 96))), 7.2)
    t = 7.3
    for _ in range(150):  # 15 s
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1500, 100, 96, 2))), t)
        assert cmd != pc_hold.NEUTRAL, said
        t += 0.1


def test_an_autopilot_landing_ends_once_the_fc_target_is_down():
    # Round 10 R7: the FC target comes down at the land rate (2 cm every
    # 0.1 s), never faster than the 40 cm/s check
    pilot = autopilot_reached()
    t = land_down_to(pilot, 4)
    said = None
    for i in range(15):
        target = 2 - 2 * i  # the land stick takes it below the floor
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1200, 100, target, 2))), t)
        t += 0.1
        if pilot.phase == pc_hold.LANDED:
            break
    assert pilot.mismatch is None
    assert (
        pilot.phase == pc_hold.LANDED and "landed" in said and "; ground)" in said
    ), said


def test_frozen_target_time_in_a_gap_does_not_count_as_descent():
    # Round 7 I1/E2: l at 100, one 98, a 5 s gap high up (the PC freezes the
    # target), then 2 cm: the wall clock passed the 4.9 s plan, the stick not
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 7.0)
    pilot.step(inputs(t=fly(98)), 7.1)
    t = 7.2
    for _ in range(50):
        cmd, _ = pilot.step(inputs(t=fly(-1)), t)
        assert cmd == pc_hold.HOLD_CENTRE  # high: frozen
        t += 0.1
    for _ in range(25):  # 2.5 s of a false 2 cm
        cmd, said = pilot.step(inputs(t=fly(2)), t)
        assert cmd != pc_hold.NEUTRAL, said
        assert pilot.phase == pc_hold.LAND, said  # the landing goes on
        t += 0.1
    assert pilot.descend_s < (100 - 2) / STICKS.land_rate_cms


def test_one_low_reading_before_a_gap_is_no_blind_descent():
    # Round 7 E3: one false 2 cm and a gap: blind descent and no time limit
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(80)), 7.0)
    pilot.step(inputs(t=fly(2)), 7.1)
    cmd, _ = pilot.step(inputs(t=fly(-1)), 7.2)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.low_since is None


def test_one_floor_reading_after_a_gap_does_not_end_a_take_off_hold():
    # Round 7 R2: the floor run from idle went on through the take-off
    pilot = engaging_pilot()
    pilot.step(inputs(t=ground(modes=FLYING)), 0.2)
    for i, cm in enumerate((1, 2, 3)):
        pilot.step(inputs(t=fly(cm)), 0.3 + 0.1 * i)
    t = 0.6
    for _ in range(10):  # the floor run from 0.2 s is over 1 s old after this
        cmd, said = pilot.step(inputs(t=fly(-1)), t)
        t += 0.1
    assert pilot.phase == pc_hold.HOLD, said
    cmd, _ = pilot.step(inputs(t=fly(5)), t)
    assert cmd == pc_hold.HOLD_CENTRE  # one reading: not yet
    cmd, said = pilot.step(inputs(t=fly(4)), t + 1.05)
    assert pilot.phase == pc_hold.LANDED and "for 1 s" in said


def test_start_on_the_floor_with_a_wrong_fc_altitude_says_so():
    # Round 7 R3: settle held 1500 forever with no word. Round 13 R2: an FC
    # altitude of 30 cm is not the floor's: it holds, with the notice to
    # disarm with SA if it is on the floor
    pilot = pc_hold.HoldPilot()
    for i in range(35):
        pilot.step(inputs(t=ground(alt_cm=30)), 0.1 * i)
    assert pilot.phase == pc_hold.SETTLE
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE
    pilot.step(inputs(t=ground(alt_cm=5)), 3.5)  # the FC altitude agrees
    assert pilot.phase == pc_hold.LANDED


def test_a_repeated_reading_counts_once_toward_air():
    # Round 7 I2: one poll sent in two messages counted twice
    pilot = idle_pilot()
    for i in range(3):  # 30, 30, 30: one value 0.1 s apart
        pilot.step(inputs(t=fly(30, modes=ARMED | ANGLE | OVERRIDE)), 0.1 * i)
    pilot.step(inputs(t=fly(30, modes=ARMED | ANGLE | OVERRIDE)), 0.3)
    assert pilot.where == pc_hold.GROUND
    moving = idle_pilot()
    for i in range(4):
        moving.step(inputs(t=fly(30 + i, modes=ARMED | ANGLE | OVERRIDE)), 0.1 * i)
    assert moving.where == pc_hold.AIR


def test_air_needs_idle_airborne_s_as_well():
    # Round 7 E5: four readings 0.05 s apart are not 0.3 s
    pilot = idle_pilot()
    for i in range(4):
        pilot.step(inputs(t=fly(60 + i, modes=ARMED | ANGLE | OVERRIDE)), 0.05 * i)
    assert pilot.where == pc_hold.GROUND
    pilot.step(inputs(t=fly(70, modes=ARMED | ANGLE | OVERRIDE)), 0.31)
    assert pilot.where == pc_hold.AIR


def test_the_ground_air_change_goes_to_the_log_once():
    # Round 7 I5
    pilot = idle_pilot()
    for i in range(4):
        pilot.step(inputs(t=fly(30 + i, modes=ARMED | ANGLE | OVERRIDE)), 0.1 * i)
    assert pilot.take_where_change() == "ground/air: ground -> air"
    assert pilot.take_where_change() is None
    pilot.step(inputs(t=ground(modes=OVERRIDE)), 0.5)  # disarmed
    assert pilot.take_where_change() == "ground/air: air -> ground"


def test_a_landing_on_readings_swapping_4_and_6_ends():
    # Round 7 E6: the floor_ok branch decides here
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 0.0)
    t = 0.1
    for cm in (50, 15, 4):
        pilot.step(inputs(t=fly(cm)), t)
        t += 0.1
    said = None
    for i in range(30):
        cm = 6 if i % 2 == 0 else 4
        cmd, said = pilot.step(inputs(t=fly(cm)), t)
        t += 0.1
        if pilot.phase == pc_hold.LANDED:
            break
    assert pilot.phase == pc_hold.LANDED and "on the ground" in said, said


def test_a_second_landing_counts_its_own_land_stick_time():
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 7.0)
    t = 7.1
    for _ in range(50):  # 5 s of land stick, the drone stays high
        pilot.step(inputs(t=fly(99)), t)
        t += 0.1
    pilot.hold_here(inputs(t=fly(99)))
    pilot.step(inputs(t=fly(99)), t)
    t += 0.1
    pilot.land(inputs(t=fly(100)), t)
    assert pilot.descend_s == 0.0
    for _ in range(20):  # 2 s of a false 2 cm after 99
        t += 0.1
        cmd, said = pilot.step(inputs(t=fly(2)), t)
        assert cmd != pc_hold.NEUTRAL, said
        assert pilot.phase == pc_hold.LAND, said  # the landing goes on


def test_althold_lost_near_the_floor_without_a_confirmed_floor_stops_the_landing():
    # The land stick without ALTHOLD is a raw low throttle: only on a
    # confirmed floor
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 7.0)
    pilot.step(inputs(t=fly(98)), 7.1)
    cmd, said = pilot.step(inputs(t=fly(3, modes=ARMED | ANGLE | OVERRIDE)), 7.2)
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.ALTHOLD_LOST_TEXT in said


def test_a_stuck_false_low_reading_is_no_ground_and_the_landing_times_out():
    # False 15 cm then 2 cm at 1 m that the FC believes too: the floor run
    # came from 15 cm (<= LAND_DROPOUT_DESCEND_CM) so it counts, but the FC
    # target (debug[2] 96) stays up, so no ground; the target and the FC
    # altitude are 94 cm apart, so round 8 R1's alarm holds and stops it
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 7.0)
    pilot.step(inputs(t=fly(98, debug=(1240, 100, 98, 98))), 7.1)
    pilot.step(inputs(t=fly(15, debug=(1500, 100, 96, 15))), 7.2)
    t = 7.3
    said = None
    for _ in range(150):  # 15 s, past the 10 s limit
        cmd, said_now = pilot.step(inputs(t=fly(2, debug=(1500, 100, 96, 2))), t)
        assert pilot.where != pc_hold.GROUND
        if said_now:
            said = said_now
        t += 0.1
    assert pilot.phase == pc_hold.HOLD and pilot.alarm == pc_hold.ALT_GAP_TEXT, said
    assert pilot.notice is None  # no "disarm with SA" under the red alarm
    assert pilot.land(inputs(t=fly(2, debug=(1500, 100, 96, 2))), t).startswith(
        "l refused: FC ALTITUDE WRONG"
    )


def test_the_floor_with_the_fc_target_down_is_ground():
    pilot = autopilot_reached()
    t = land_down_to(pilot, 4)
    for _ in range(12):
        pilot.step(inputs(t=fly(2, debug=(1200, 100, 2, 2))), t)
        t += 0.1
    assert pilot.where == pc_hold.GROUND


# ---------- round 9: after review round 8 ----------


def test_a_false_low_reading_in_hold_raises_the_fc_altitude_alarm():
    # Round 8 R1: the FC believes a false 2 cm at 1 m and drives toward its
    # target 98 cm above; no alarm, and a notice to disarm with SA
    pilot = autopilot_reached()
    pilot.step(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 7.0)
    pilot.step(inputs(t=fly(15, debug=(1500, 100, 100, 15))), 7.1)
    t = 7.2
    said = None
    for _ in range(50):
        cmd, said_now = pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2))), t)
        assert cmd == pc_hold.HOLD_CENTRE
        if said_now:
            said = said_now
        t += 0.1
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT and "FC target 100 cm" in said
    assert pilot.notice is None
    said = pilot.land(inputs(t=fly(2, debug=(1500, 100, 100, 2))), t)
    assert said.startswith("l refused: FC ALTITUDE WRONG")
    named = dict(
        zip(pc_hold.CSV_HEADER, pc_hold.csv_row(t, live_with_data(), pilot, t))
    )
    assert named["alarm"] == "ALT_GAP"
    # It stays: back in idle a notice to restart
    pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2), modes=OVERRIDE)), t + 0.1)
    assert pilot.phase == pc_hold.IDLE and pilot.notice == pc_hold.ALT_GAP_NOTICE


def test_the_fc_altitude_alarm_needs_the_gap_for_0_3_s_over_two_messages():
    pilot = autopilot_reached()
    far = fly(2, debug=(1500, 100, 100, 2))
    pilot.step(inputs(t=far), 7.0)
    pilot.step(inputs(t=far), 7.5)  # the same message: not a second one
    assert pilot.mismatch is None
    pilot.step(inputs(t=fly(100, debug=(1240, 100, 100, 100))), 7.6)  # gone
    pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2))), 7.7)
    pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2))), 7.8)
    assert pilot.mismatch is None  # 0.1 s only
    pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2))), 8.05)
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT


def test_a_normal_target_lead_is_no_fc_altitude_alarm():
    # The target leads the altitude by up to 50 cm (alt_hold_multirotor.c
    # L145-L147); with ALTHOLD off debug[] is old and is not checked
    pilot = autopilot_reached()
    t = 7.0
    for _ in range(20):
        pilot.step(inputs(t=fly(100, debug=(1300, 100, 150, 100))), t)
        t += 0.1
    old = fly(100, debug=(1300, 100, 300, 2), modes=ARMED | ANGLE | OVERRIDE)
    for _ in range(20):
        pilot.step(inputs(t=old), t)
        t += 0.1
    assert pilot.mismatch is None


def test_the_fc_altitude_alarm_also_at_the_start():
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    far = ground(modes=FLYING, range_cm=2)
    far = dataclasses.replace(far, debug=(1500, 100, 100, 2))
    for i in range(10):
        pilot.step(inputs(t=dataclasses.replace(far)), 0.1 * i)
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT and pilot.notice is None


def test_a_pilot_landing_without_althold_waits_for_a_disarm():
    # Round 8 R2, round 9 R1, challenger round 9 F1: with ALTHOLD off the
    # floor run is no ground, and ALTHOLD that the PC's hold turns on then
    # takes the reading as its target (alt_hold_multirotor.c L65-L69): a
    # false 2 cm at 1 m gives the same debug[2] 2. So only a disarm ends it.
    pilot = autopilot_reached()
    old = (1300, 100, 100, 100)
    t = 7.0
    for cm in (80, 50, 30, 15, 4, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES, debug=old)), t)
        t += 0.1
    assert pilot.where == pc_hold.AIR and pilot.phase == pc_hold.HOLD
    cmd, said = pilot.step(
        inputs(t=fly(2, modes=ARMED | ANGLE | OVERRIDE, debug=old)), t
    )
    assert cmd == pc_hold.HOLD_CENTRE and "ALTHOLD off" in said, said
    assert "SEE it on the floor" in said
    t += 0.1
    for _ in range(30):  # ALTHOLD on, the target taken at the reading
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1230, 100, 2, 2))), t)
        assert cmd == pc_hold.HOLD_CENTRE, said
        t += 0.1
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE
    cmd, said = pilot.step(inputs(t=ground(modes=OVERRIDE)), t)  # SA disarm
    assert cmd == pc_hold.NEUTRAL and pilot.phase == pc_hold.IDLE, said


def test_a_false_low_run_with_althold_off_in_the_air_is_no_ground():
    # Round 9 R1/I2/E1: the PC holds at 1 m, ALTHOLD drops, a false 15 then
    # 2 cm: no ground, no throttle low (the round-8 code went idle)
    pilot = autopilot_reached()
    no_althold = ARMED | ANGLE | OVERRIDE
    t = 7.0
    for cm in (100, 100, 15) + (2,) * 20:
        cmd, said = pilot.step(
            inputs(t=fly(cm, modes=no_althold, debug=(1300, 100, 100, 100))), t
        )
        assert cmd != pc_hold.NEUTRAL, said
        t += 0.1
    assert pilot.where == pc_hold.AIR
    said = pilot.land(inputs(t=fly(2, modes=no_althold)), t)
    assert said.startswith("l refused: it reads 2 cm"), said
    # Challenger round 9 F1(a): the PC's HOLD turns ALTHOLD back on at the
    # false 2 cm, so debug[2] is 2: still no ground, no throttle low
    for _ in range(20):
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1230, 100, 2, 2))), t)
        assert cmd != pc_hold.NEUTRAL, said
        t += 0.1
    assert pilot.where == pc_hold.AIR
    # The same run while the pilot flies, then SD back: hold, not neutral
    for _ in range(15):
        pilot.step(inputs(t=fly(2, modes=PILOT_FLIES)), t)
        t += 0.1
    cmd, said = pilot.step(inputs(t=fly(2, modes=no_althold)), t)
    assert cmd == pc_hold.HOLD_CENTRE, said


def test_althold_lost_on_the_last_floor_run_holds_and_back_does_not_confirm():
    # Round 8 E1 / round 9 E2: a floor run is no ground without ALTHOLD, so
    # the landing stops (hold); ALTHOLD back during the run took the reading
    # as its target, so it confirms nothing (challenger round 9 F1)
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(20, debug=(1240, 100, 20, 20))), 7.0)
    pilot.step(inputs(t=fly(15, debug=(1240, 100, 15, 15))), 7.05)
    pilot.step(inputs(t=fly(3, debug=(1240, 100, 10, 3))), 7.1)  # floor run
    no_althold = fly(2, modes=ARMED | ANGLE | OVERRIDE, debug=(1240, 100, 20, 2))
    cmd, said = pilot.step(inputs(t=no_althold), 7.2)
    assert cmd == pc_hold.HOLD_CENTRE and pc_hold.ALTHOLD_LOST_TEXT in said
    t = 7.3
    for _ in range(15):
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1230, 100, 1, 2))), t)
        assert cmd == pc_hold.HOLD_CENTRE, said
        t += 0.1


def test_a_landing_with_althold_on_all_the_way_still_ends():
    pilot = autopilot_reached()
    t = land_down_to(pilot, 4)
    said = None
    for cm in (2,) * 15:
        cmd, said = pilot.step(inputs(t=fly(cm, debug=(1200, 100, 2, cm))), t)
        t += 0.1
        if pilot.phase == pc_hold.LANDED:
            break
    assert cmd == AUTOPILOT.descend and "landed" in said, said


def test_a_new_althold_bit_with_the_old_debug_confirms_nothing():
    # Challenger round 9 F1(c): MSP_STATUS (5 Hz) and MSP_DEBUG (10 Hz) are
    # polled apart: the new bit can come with the old debug[]
    pilot = autopilot_reached()
    t = 7.0
    for cm in (100, 100, 15) + (2,) * 15:
        pilot.step(inputs(t=fly(cm, modes=ARMED | ANGLE | OVERRIDE)), t)
        t += 0.1
    cmd, said = pilot.step(inputs(t=fly(2, debug=(1200, 100, 5, 5))), t)
    assert cmd != pc_hold.NEUTRAL and pilot.where == pc_hold.AIR, said


def test_h_after_a_landing_on_the_floor_is_no_altitude_alarm():
    # Challenger round 9 F3: the hold after a landing used the two-sided gap
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(10, debug=(1240, 100, 10, 10))), 7.0)
    pilot.step(inputs(t=fly(4, debug=(1100, 100, -50, 15))), 7.1)
    pilot.hold_here(inputs(t=fly(4, debug=(1100, 100, -50, 15))))
    t = 7.3
    for _ in range(10):
        pilot.step(inputs(t=fly(4, debug=(1100, 100, -50, 15))), t)
        t += 0.1
    assert pilot.mismatch is None


def test_a_false_high_reading_while_landing_raises_the_alarm():
    # Off the floor both ways count (challenger round 9 F4)
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(60, debug=(1240, 100, 60, 60))), 7.0)
    t = 7.1
    for _ in range(6):
        pilot.step(inputs(t=fly(150, debug=(1240, 100, 55, 150))), t)
        t += 0.1
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT


def test_l_on_the_floor_before_althold_says_to_wait():
    # Round 8 I2: the in-air emergency text on the floor; round 9 E3: never
    # "not on yet" when it is known to be in the air
    pilot = holding_pilot()
    said = pilot.land(inputs(t=fly(2, modes=ARMED | ANGLE | OVERRIDE)), 7.0)
    assert said.startswith("l refused: ALTHOLD not on yet"), said
    assert "disarm" not in said
    pilot.where = pc_hold.AIR
    said = pilot.land(inputs(t=fly(2, modes=ARMED | ANGLE | OVERRIDE)), 7.0)
    assert said.startswith("l refused: it reads 2 cm"), said
    said = pilot.land(inputs(t=fly(30, modes=ARMED | ANGLE | OVERRIDE)), 7.0)
    assert said.startswith("l refused: NO ALTHOLD"), said


def test_handback_on_a_floor_run_that_came_down_does_not_say_not_confirmed():
    # Round 8 I1/E2: floor_ok True, but the text said "floor not confirmed"
    pilot = autopilot_reached()
    t = 7.0
    for cm in (30, 15, 4, 2):
        pilot.step(inputs(t=fly(cm, modes=PILOT_FLIES)), t)
        t += 0.1
    cmd, said = pilot.step(inputs(t=fly(2, debug=(1300, 100, 100, 2))), t)
    assert cmd == pc_hold.HOLD_CENTRE
    assert "not confirmed" not in said and "came down from 15 cm" in said, said


def test_settle_on_a_floor_run_that_cannot_end_shows_the_notice():
    # Round 8 R3: a confirmed run that does not end the settle (the FC target
    # is up with ALTHOLD on) said nothing. Round 13: the FC target at 40 cm
    # says it is up: no LANDED on that floor run; the notice says to disarm
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    up = dataclasses.replace(ground(modes=FLYING), debug=(1300, 100, 40, 0))
    for i in range(35):
        cmd, _ = pilot.step(inputs(t=dataclasses.replace(up)), 0.1 * i)
    assert pilot.phase == pc_hold.SETTLE and pilot.mismatch is None
    assert cmd == pc_hold.HOLD_CENTRE
    assert pilot.notice == pc_hold.NEAR_FLOOR_NOTICE
    low = dataclasses.replace(up, debug=(1300, 100, 15, 0))
    cmd, _ = pilot.step(inputs(t=low), 3.5)
    assert pilot.phase == pc_hold.LANDED and cmd == AUTOPILOT.descend


def test_a_stalled_loop_adds_at_most_the_failsafe_time_to_the_descent():
    # Round 8 I7
    pilot = reached_pilot()
    pilot.land(inputs(t=fly(100)), 7.0)
    pilot.step(inputs(t=fly(98)), 7.1)
    pilot.step(inputs(t=fly(97)), 10.1)  # 3 s later
    assert pilot.descend_s <= 2 * pc_hold.DESCEND_STEP_MAX_S


def test_a_false_low_reading_with_the_target_50_cm_up_holds_at_the_time_limit():
    # The target 48 cm above the false FC altitude: inside the 60 cm the
    # alarm allows, so only the target gate keeps the landing from ending,
    # and at the time limit it holds
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(60, debug=(1240, 100, 60, 60))), 7.0)
    pilot.step(inputs(t=fly(55, debug=(1240, 100, 55, 55))), 7.1)
    t = 7.2
    said = None
    for _ in range(100):  # 10 s, past the 6.0 s limit (2 x 60 / 19.93)
        stuck = fly(2, debug=(1400, 100, 50, 2))
        cmd, said_now = pilot.step(inputs(t=stuck), t)
        assert cmd != pc_hold.NEUTRAL, said_now
        if said_now:
            said = said_now
        t += 0.1
    assert pilot.mismatch is None and pilot.phase == pc_hold.HOLD
    assert "landing not done" in said and "FC target 50 cm" in said, said


def test_an_old_gap_from_before_idle_does_not_latch_the_alarm_on_one_message():
    # Challenger round 8: alt_gap_since survived into the next flight
    pilot = autopilot_reached()
    pilot.step(inputs(t=fly(100, debug=(1500, 100, 100, 2))), 7.0)  # gap starts
    pilot._idle_state()
    pilot.step(inputs(t=ground()), 20.0)  # a step in idle: no check runs
    pilot.phase = pc_hold.HOLD  # the next flight, much later
    pilot.where = pc_hold.AIR
    pilot.step(inputs(t=fly(100, debug=(1500, 100, 100, 2))), 40.0)
    pilot.step(inputs(t=fly(100, debug=(1500, 100, 100, 2))), 40.1)
    assert pilot.mismatch is None  # 0.1 s of gap in this flight only


def test_a_target_far_below_the_altitude_while_landing_is_no_alarm():
    # On the floor the land stick takes the target 50 cm below the FC
    # altitude, which can drift up: not a climb on a false reading
    pilot = autopilot_reached()
    pilot.land(inputs(t=fly(10, debug=(1240, 100, 10, 10))), 7.0)
    t = 7.1
    for _ in range(10):
        pilot.step(inputs(t=fly(4, debug=(1100, 100, -50, 15))), t)
        t += 0.1
    assert pilot.mismatch is None


# ---------- round 10: after review round 9 ----------


def hold_with_gap(pilot, target, altitude, start, seconds):
    t = start
    while t < start + seconds:
        pilot.step(inputs(t=fly(100, debug=(1300, 100, target, altitude))), t)
        t += 0.1
    return t


def test_the_fc_altitude_alarm_threshold_is_50_plus_10_cm():
    # Round 9 R2: a margin of 0 passed every test
    pilot = autopilot_reached()
    hold_with_gap(pilot, 160, 100, 7.0, 0.6)
    assert pilot.mismatch is None
    pilot = autopilot_reached()
    hold_with_gap(pilot, 161, 100, 7.0, 0.6)
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT


def test_the_handback_after_the_fc_altitude_alarm_names_it():
    # Round 9 I5
    pilot = autopilot_reached()
    hold_with_gap(pilot, 200, 100, 7.0, 0.6)
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT
    pilot.step(inputs(t=fly(100, modes=PILOT_FLIES)), 8.0)
    cmd, said = pilot.step(inputs(t=fly(100, debug=(1300, 100, 100, 100))), 8.1)
    assert cmd == pc_hold.HOLD_CENTRE and "wrong FC altitude" in said, said


def test_the_fc_altitude_alarm_after_lift_off():
    # Round 9 I5: the check also runs in TAKEOFF
    pilot = lifted_pilot(sticks=AUTOPILOT)
    t = 1.1
    for _ in range(5):
        pilot.step(inputs(t=fly(2, debug=(1500, 100, 80, 2))), t)
        t += 0.1
    assert pilot.alarm == pc_hold.ALT_GAP_TEXT


def test_a_target_far_ahead_before_lift_off_is_a_settings_mismatch():
    # Round 9 I1: only a climb rate other than the --fc-diff's lets the
    # target lead by more than 60 cm on the floor
    pilot = climbing_pilot(sticks=AUTOPILOT)
    ahead = dataclasses.replace(ground(modes=FLYING), debug=(1500, 100, 90, 0))
    t = 0.3
    for _ in range(5):
        pilot.step(inputs(t=dataclasses.replace(ahead)), t)
        t += 0.1
    assert pilot.alarm == pc_hold.SPEED_TEXT, pilot.mismatch


def test_the_fc_altitude_alarm_on_a_floor_reading_says_to_disarm_if_seen():
    # Round 9 R3
    pilot = autopilot_reached()
    said = None
    t = 7.0
    for _ in range(6):
        cmd, line = pilot.step(inputs(t=fly(2, debug=(1500, 100, 100, 2))), t)
        if line:
            said = line
        t += 0.1
    assert "if you SEE it on the floor: disarm with SA" in said, said


def test_a_pilot_takeover_resets_the_start_gap():
    # Round 9 I5: _settle_gap must forget a gap seen before the pilot flew
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    far = dataclasses.replace(
        ground(modes=FLYING, range_cm=8), debug=(1500, 100, 100, 2)
    )
    pilot.step(inputs(t=far), 0.0)  # a gap starts
    pilot.step(inputs(t=dataclasses.replace(far, modes=PILOT_FLIES)), 0.1)
    pilot.step(inputs(t=dataclasses.replace(far)), 5.0)
    pilot.step(inputs(t=dataclasses.replace(far)), 5.1)
    assert pilot.mismatch is None  # 0.1 s of gap since SD came back


def test_the_lift_off_line_has_the_fc_target():
    # Round 9 I4
    pilot = climbing_pilot(sticks=AUTOPILOT)
    cmd, said = pilot.step(inputs(t=fly(12, debug=(1300, 100, 30, 12))), 1.0)
    assert "lift-off at 12 cm, FC target 30 cm, FC altitude 12 cm" in said, said


def test_sd_back_in_idle_on_the_floor_is_logged():
    # Round 9 I2: the PC went neutral with no log line
    pilot = idle_pilot()
    pilot.step(inputs(t=ground(modes=PILOT_FLIES)), 0.0)
    cmd, said = pilot.step(inputs(t=ground()), 0.1)
    assert cmd == pc_hold.NEUTRAL and "stays idle" in said, said


def test_althold_on_just_before_the_floor_run_confirms_nothing():
    # ALTHOLD_BEFORE_RUN_S: on 0.1 s before the floor run, the debug[] in
    # the message can be from before ALTHOLD (two MSP_DEBUG polls needed)
    pilot = holding_pilot()
    pilot.sticks = AUTOPILOT
    pilot.step(inputs(t=fly(8, modes=ARMED | ANGLE | OVERRIDE)), 6.9)
    pilot.step(inputs(t=fly(8, debug=(1200, 100, 8, 8))), 7.0)  # ALTHOLD on
    said = pilot.land(inputs(t=fly(8, debug=(1200, 100, 8, 8))), 7.0)
    assert pilot.phase == pc_hold.LAND, said
    t = 7.05
    for _ in range(40):
        cmd, said = pilot.step(inputs(t=fly(2, debug=(1100, 100, 0, 2))), t)
        assert cmd != pc_hold.NEUTRAL, said
        t += 0.1


def test_l_on_an_unconfirmed_floor_run_plans_from_the_height_before_it():
    # Not known yet (start), a jump from 60 cm to 3 cm: l plans the descent
    # from 60 cm, not from the 3 cm reading
    pilot = holding_pilot()
    pilot.sticks = AUTOPILOT
    pilot.step(inputs(t=fly(60, debug=(1230, 100, 60, 60))), 7.0)
    pilot.step(inputs(t=fly(3, debug=(1230, 100, 60, 3))), 7.1)
    said = pilot.land(inputs(t=fly(3, debug=(1230, 100, 60, 3))), 7.1)
    assert pilot.phase == pc_hold.LAND and pilot.land_from_cm == 60, said


# ---------- mutation survivors of round 10 (goal: at least 99 % killed) ----------


def test_the_correction_target_rate_uses_only_correction_samples():
    # e3: the FC-target meter starts over when a correction starts. Kept,
    # the take-off samples (target climbing) mix with the correction ones
    # (target coming down) and the fc_target_cms column shows a wrong rate.
    # No time sits on the 0.5 s window edge (float sums would decide it).
    pilot = lifted_pilot(sticks=AUTOPILOT)
    for i, value in enumerate((86, 88, 90, 92)):
        climb = fly(value, debug=(1300, 100, value, value))
        pilot.step(inputs(t=climb), 5.6 + 0.1 * i)
    cmd, said = pilot.step(inputs(t=fly(96, debug=(1300, 100, 94, 96))), 6.0)
    assert pilot.phase == pc_hold.HOLD and "target reached" in said
    # The FC altitude above target + 20 cm starts it (range a steady 101..104)
    high = fly(101, alt_cm=125, debug=(1300, 100, 94, 125))
    cmd, said = pilot.step(inputs(t=high), 6.05)
    assert pilot.correcting and cmd == AUTOPILOT.descend, said
    for i in range(6):
        value = 92 - 2 * i
        down = fly(104 - i // 2, alt_cm=124 - i, debug=(1300, 100, value, 124 - i))
        now = 6.08 + 0.09 * i
        pilot.step(inputs(t=down), now)
        row = pc_hold.csv_row(now, live_with_data(), pilot, now)
        cell = dict(zip(pc_hold.CSV_HEADER, row))["fc_target_cms"]
        if i == 0:
            # 1 correction sample: no rate yet. Without the new start the 5
            # take-off samples (arrivals 5.55..5.95 s, all within 0.5 s of
            # 6.03 s) make 6 and a rate is shown
            assert cell == ""
    assert pilot.correcting and pilot.mismatch is None
    # 6 correction samples, 2 cm every 0.09 s: -22.2 cm/s
    assert abs(float(cell) + 2 / 0.09) < 0.5


def test_old_debug_values_are_never_shown_with_althold_off():
    # r10: debug[] keeps the last ALTHOLD's values (debug.h L29); a line
    # must not show them as the FC target now
    pilot = idle_pilot(sticks=AUTOPILOT)
    off = fly(80, modes=ARMED | ANGLE | OVERRIDE, debug=(1300, 100, 2, 80))
    assert pilot._fc_values(inputs(t=off)) == ""
    on = dataclasses.replace(off, modes=FLYING)
    assert pilot._fc_values(inputs(t=on)) == ", FC target 2 cm, FC altitude 80 cm"


# ---------- round 11: after review round 10 ----------

OFF = ARMED | ANGLE | OVERRIDE  # the PC flies, ALTHOLD off


def steps(pilot, t, messages, tele_age=0.05):
    """Step each message 0.1 s apart; returns (next time, commands, lines)."""
    cmds, lines = [], []
    for message in messages:
        cmd, said = pilot.step(inputs(t=message, tele_age=tele_age), t)
        cmds.append(cmd)
        if said:
            lines.append(said)
        t += 0.1
    return t, cmds, lines


def false_12_then_2(pilot, t):
    """ALTHOLD (re-)engages at a false 12 cm (altHoldReset: target 12) for
    0.3 s, then a false 2 cm with the target frozen at 12."""
    t, cmds, _ = steps(pilot, t, [fly(12, debug=(1230, 100, 12, 12))] * 3)
    t, more, _ = steps(pilot, t, [fly(2, debug=(1400, 100, 12, 2))] * 30)
    return t, cmds + more


def test_althold_lost_then_a_false_12_then_2_is_no_ground():
    # Round 10 R1: the trust was timed from the floor run, not from a target
    # held above 20 cm: throttle low at 1 m
    pilot = autopilot_reached()
    t, _, _ = steps(pilot, 7.0, [fly(100, modes=OFF, debug=(1300, 100, 100, 100))] * 3)
    t, cmds = false_12_then_2(pilot, t)
    assert pc_hold.NEUTRAL not in cmds and pilot.where == pc_hold.AIR


def test_a_hand_back_then_a_false_12_then_2_is_no_ground():
    # Round 10 R1, second path: the pilot flew without ALTHOLD, SD back at 1 m
    pilot = autopilot_reached()
    pilot_off = fly(100, modes=PILOT_FLIES & ~ALTHOLD, debug=(1300, 100, 100, 100))
    t, _, _ = steps(pilot, 7.0, [pilot_off] * 10)
    t, _, _ = steps(pilot, t, [fly(100, modes=OFF, debug=(1300, 100, 100, 100))])
    t, cmds = false_12_then_2(pilot, t)
    assert pc_hold.NEUTRAL not in cmds and pilot.where == pc_hold.AIR


def test_a_late_first_message_does_not_make_althold_older():
    # Round 10 R2/I1: ALTHOLD back at a false 2 cm, first seen 0.25 s late
    pilot = autopilot_reached()
    t, _, _ = steps(pilot, 7.0, [fly(100, modes=OFF, debug=(1300, 100, 100, 100))] * 3)
    t, _, _ = steps(pilot, t, [fly(15, modes=OFF, debug=(1300, 100, 100, 100))])
    t, cmds, _ = steps(pilot, t, [fly(2, debug=(1230, 100, 2, 2))], tele_age=0.25)
    t, more, _ = steps(pilot, t, [fly(2, debug=(1230, 100, 2, 2))] * 30)
    assert pc_hold.NEUTRAL not in cmds + more and pilot.where == pc_hold.AIR


def test_a_target_jump_with_the_bit_on_is_a_new_althold():
    # Round 10 R4: the bit is polled at 5 Hz, a short break can be unseen;
    # the target then jumps from 100 to the false 12
    pilot = autopilot_reached()
    t, cmds = false_12_then_2(pilot, 7.0)
    assert pc_hold.NEUTRAL not in cmds and pilot.where == pc_hold.AIR
    assert not pilot.target_was_high


def test_the_old_debug_with_a_new_bit_is_not_a_high_target():
    # debug[] keeps the last ALTHOLD's 100 while ALTHOLD is off (debug.h
    # L29); the first messages of a new ALTHOLD can still carry it
    pilot = autopilot_reached()
    t, _, _ = steps(pilot, 7.0, [fly(100, modes=OFF, debug=(1300, 100, 100, 100))] * 3)
    t, _, _ = steps(pilot, t, [fly(12, debug=(1300, 100, 100, 12))])
    assert not pilot.target_was_high  # 0.1 s after the bit: too early
    t, cmds = false_12_then_2(pilot, t)
    assert pc_hold.NEUTRAL not in cmds and pilot.where == pc_hold.AIR


def test_a_high_target_counts_from_0_2_s_after_the_bit():
    pilot = idle_pilot(sticks=AUTOPILOT)
    pilot.phase = pc_hold.HOLD
    pilot.where = pc_hold.AIR
    high = fly(100, debug=(1300, 100, 100, 100))
    pilot.step(inputs(t=high), 7.0)  # bit first seen: arrival 6.95
    pilot.step(inputs(t=fly(100, debug=(1300, 100, 100, 100))), 7.1)
    assert pilot.althold_on_since == 6.95 and not pilot.target_was_high
    pilot.step(inputs(t=fly(100, debug=(1300, 100, 100, 100)), tele_age=0.0), 7.15)
    assert pilot.target_was_high  # arrival 7.15 = 6.95 + 0.2


def test_a_target_step_within_the_fc_rate_is_the_same_althold():
    # 50 cm/s x 0.5 s + 10 = 35 cm: 35 is the same ALTHOLD, 36 a new one
    # (times exact in binary: 7.0, 7.5, 8.0 with no message age)
    pilot = autopilot_reached()
    pilot.step(inputs(t=fly(100, debug=(1300, 100, 100, 100)), tele_age=0.0), 7.0)
    pilot.step(inputs(t=fly(100, debug=(1300, 100, 65, 100)), tele_age=0.0), 7.5)
    assert pilot.target_was_high
    pilot.step(inputs(t=fly(100, debug=(1300, 100, 29, 100)), tele_age=0.0), 8.0)
    assert not pilot.target_was_high


def test_a_gap_or_a_new_session_breaks_the_althold():
    pilot = autopilot_reached()
    stale = fly(100, debug=(1300, 100, 100, 100))
    pilot.step(inputs(t=stale, tele_age=0.6), 7.0)
    assert pilot.althold_on_since is None and not pilot.target_was_high
    pilot = autopilot_reached()
    pilot.on_new_session(inputs(t=fly(100, debug=(1300, 100, 100, 100))))
    assert pilot.althold_on_since is None and not pilot.target_was_high


def landing_on_the_floor():
    """A PC landing at the land rate down to 2 cm, the FC target with it."""
    pilot = autopilot_reached()
    t = land_down_to(pilot, 2)
    return pilot, t


def floor_messages(count, target=2, modes=FLYING):
    return [fly(2, modes=modes, debug=(1200, 100, target, 2))] * count


def test_a_gap_at_touchdown_still_ends_the_landing():
    # Round 10 R3/E1: the trust was lost for the rest of the run; the drone
    # held on the floor until SA
    pilot, t = landing_on_the_floor()
    t, _, _ = steps(pilot, t, floor_messages(3))
    pilot.step(inputs(t=floor_messages(1)[0], tele_age=0.6), t)
    t, cmds, lines = steps(pilot, t + 0.6, floor_messages(30))
    assert pilot.phase == pc_hold.LANDED and pc_hold.NEUTRAL not in cmds, lines


def test_one_message_without_althold_at_touchdown_still_ends():
    # Round 10 R3/E1 (the open point: Betaflight may drop ALTHOLD at
    # touchdown): the run keeps its trusted FC target
    pilot, t = landing_on_the_floor()
    t, _, _ = steps(pilot, t, floor_messages(3))
    no_bit = floor_messages(1, modes=FLYING & ~ALTHOLD)
    t, _, _ = steps(pilot, t, no_bit)
    t, cmds, lines = steps(pilot, t, floor_messages(30))
    assert pilot.phase == pc_hold.LANDED and pc_hold.NEUTRAL not in cmds, lines


def test_a_reading_above_the_floor_drops_the_kept_target():
    pilot, t = landing_on_the_floor()
    t, _, _ = steps(pilot, t, floor_messages(3))
    assert pilot._run_target() == 2
    t, _, _ = steps(pilot, t, [fly(30, debug=(1200, 100, 2, 30))])
    assert pilot._run_target() is None
    # A new run with ALTHOLD off: nothing trusted, the old 2 does not come back
    t, _, _ = steps(pilot, t, floor_messages(3, modes=ARMED | ANGLE | OVERRIDE))
    assert pilot.floor_since is not None and pilot._run_target() is None


def test_a_hand_back_with_althold_never_high_says_so():
    # Round 10 E4: the text said "ALTHOLD off" while the bit was on
    pilot = autopilot_reached()
    t, _, _ = steps(pilot, 7.0, [fly(100, modes=OFF, debug=(1300, 100, 100, 100))] * 3)
    t, _, _ = steps(pilot, t, [fly(12, modes=OFF, debug=(1300, 100, 100, 12))])
    pilot_on = fly(2, modes=PILOT_FLIES, debug=(1230, 100, 2, 2))
    t, _, _ = steps(pilot, t, [pilot_on] * 5)
    cmd, said = pilot.step(inputs(t=fly(2, debug=(1230, 100, 2, 2))), t)
    assert cmd == pc_hold.HOLD_CENTRE
    assert "ALTHOLD never held one above 20 cm" in said, said


def test_a_landing_that_times_out_on_the_floor_says_to_disarm_if_seen():
    # Round 10 I3: the same choice as l on an unconfirmed floor
    pilot = autopilot_reached()
    t = land_down_to(pilot, 20)
    # the FC target stays at 20: the floor is not confirmed
    t, _, lines = steps(pilot, t, [fly(2, debug=(1200, 100, 20, 2))] * 100)
    timeout = [line for line in lines if line.startswith("landing not done")]
    assert timeout and "if you SEE it on the floor, disarm with SA" in timeout[0]


# ---------- 2026-12-16: never throttle low while armed (council decision) ----------
# The PC sends NEUTRAL (throttle 1000, HOLD off) only when the FC is disarmed
# for sure (disarmed_known), or in idle with the pre-flight latch set (a
# sure disarm seen, nothing since that could be a flight). Every other
# "on the ground" is LANDED: the land stick with HOLD on until SA.


def no_neutral(cmds):
    return pc_hold.NEUTRAL not in cmds


def test_landed_command_is_the_approved_land_stick():
    pilot = idle_pilot(sticks=AUTOPILOT)
    assert pilot.descend_cmd.throttle_us == 1130 and pilot.descend_cmd.hold
    assert althold_rc(1130) == 1083


def althold_rc(stick_us):
    return pc_hold.althold_curve.rc_command(stick_us, pc_hold.althold_curve.APPROVED)


def test_a_stale_debug_after_a_restart_never_cuts():
    # Round 11 R1: debug[2] 25 from the last ALTHOLD, still in the messages
    # 0.3 s after a re-engage at a false 12 cm at 1 m, then a false 3 cm
    pilot = autopilot_reached()
    t = land_down_to(pilot, 25)
    msgs = [
        fly(25 + 5 * i, modes=PILOT_FLIES, debug=(1240, 100, 25, 25)) for i in range(16)
    ]
    msgs += [fly(100, modes=PILOT_FLIES, debug=(1240, 100, 25, 25))] * 10
    msgs += [fly(100, modes=OFF, debug=(1240, 100, 25, 25))] * 2
    msgs += [fly(12, debug=(1240, 100, 25, 25))] * 4
    msgs += [fly(12, debug=(1230, 100, 12, 12))] * 2
    msgs += [fly(3, debug=(1400, 100, 12, 3))] * 30
    t, cmds, lines = steps(pilot, t, msgs)
    assert no_neutral(cmds), lines


def test_a_target_raised_after_a_low_restart_never_cuts():
    # Round 11 I1: ALTHOLD restarts at a false 12, the pilot raises the
    # target to 36 (now "high"), SD back, l: the landing used to end in
    # throttle low at 1 m; now it ends in LANDED (land stick, HOLD on)
    pilot = autopilot_reached()
    pil = PILOT_FLIES | ALTHOLD
    t, cmds, _ = steps(
        pilot, 7.0, [fly(100, modes=pil, debug=(1300, 100, 100, 100))] * 5
    )
    t, more, _ = steps(
        pilot, t, [fly(12, modes=PILOT_FLIES, debug=(1300, 100, 100, 100))]
    )
    cmds += more
    for target in range(12, 38, 2):
        t, more, _ = steps(
            pilot, t, [fly(12, modes=pil, debug=(1300, 100, target, 12))]
        )
        cmds += more
    t, more, _ = steps(pilot, t, [fly(12, debug=(1300, 100, 36, 12))] * 3)
    cmds += more
    pilot.land(inputs(t=fly(12, debug=(1300, 100, 36, 12))), t)
    target = 36
    for _ in range(80):
        t += 0.1
        if pilot.phase == pc_hold.LAND:
            target = max(target - 2, -40)
        cmd, _ = pilot.step(inputs(t=fly(2, debug=(1300, 100, target, 2))), t)
        cmds.append(cmd)
    assert no_neutral(cmds)


def test_a_missed_break_in_a_low_hold_never_cuts():
    # Round 11 E1 / challenger F1: hold at about 30 cm, an unseen re-engage
    # at a false 15, then a false 3 cm
    pilot = autopilot_reached()
    pilot.target_cm = 30
    msgs = [fly(25, debug=(1300, 100, 25, 25))] * 5
    msgs += [fly(15, debug=(1300, 100, 15, 15))] * 2
    msgs += [fly(3, debug=(1300, 100, 15, 3))] * 20
    _, cmds, lines = steps(pilot, 7.0, msgs)
    assert no_neutral(cmds), lines


def test_a_pilot_althold_descent_on_false_readings_never_cuts():
    # Round 11 E3: the pilot's ALTHOLD target comes down on false low
    # readings, then SD back to the PC
    pilot = autopilot_reached()
    pil = PILOT_FLIES | ALTHOLD
    msgs = [fly(35, modes=pil, debug=(1300, 100, 35, 35))] * 5
    msgs += [fly(15, modes=pil, debug=(1300, 100, 35, 15))]
    msgs += [
        fly(3, modes=pil, debug=(1300, 100, max(35 - 2 * i, -10), 3))
        for i in range(1, 21)
    ]
    msgs += [fly(3, debug=(1300, 100, -5, 3))] * 20
    _, cmds, lines = steps(pilot, 7.0, msgs)
    assert no_neutral(cmds), lines


def test_a_false_floor_during_a_landing_at_40_cm_lands_instead_of_cutting():
    # Challenger round 11 F2: at a real 40 cm the reading goes false (15,
    # then a stuck 3); the FC target follows the land stick. Before: throttle
    # low at 40 cm. Now: LANDED, the land stick with ALTHOLD (a controlled
    # descent the FC drives), never throttle low
    pilot = autopilot_reached()
    t = land_down_to(pilot, 40)
    msgs = [fly(15, debug=(1200, 100, 38, 15))]
    msgs += [fly(3, debug=(1200, 100, 36 - 2 * i, 3)) for i in range(40)]
    _, cmds, lines = steps(pilot, t, msgs)
    assert no_neutral(cmds), lines
    assert pilot.phase == pc_hold.LANDED and cmds[-1] == AUTOPILOT.descend


def test_a_debug_stall_or_a_gap_near_the_floor_still_ends_in_landed():
    # Round 11 R2/E2: the landing could not end (held until SA anyway); now
    # the same hold on the floor becomes LANDED, also without the FC target
    pilot = autopilot_reached()
    t = land_down_to(pilot, 20)
    msgs = [fly(max(18 - 2 * i, 2), debug=(1200, 100, 20, 20)) for i in range(8)]
    msgs += [fly(2, debug=(1200, 100, max(2 - 2 * i, -48), 2)) for i in range(150)]
    _, cmds, lines = steps(pilot, t, msgs)
    assert no_neutral(cmds), lines
    assert pilot.phase in (pc_hold.LANDED, pc_hold.HOLD)


# ---- a sure disarm ----


def landed_pilot():
    pilot, t = landing_on_the_floor()
    t, _, _ = steps(pilot, t, floor_messages(15))
    assert pilot.phase == pc_hold.LANDED
    return pilot, t


def phase_pilots():
    """A pilot in each phase that can see a disarm, with a step time."""
    hold = autopilot_reached()
    land = autopilot_reached()
    t_land = land_down_to(land, 50)
    landed, t_landed = landed_pilot()
    settle = pc_hold.HoldPilot(sticks=AUTOPILOT)
    return [(hold, 7.0), (land, t_land), (landed, t_landed), (settle, 0.0)]


def test_a_disarm_bit_without_fresh_fc_health_never_cuts():
    disarmed = ground(modes=OVERRIDE)
    unsure = [
        dict(h=None),  # no FC_HEALTH
        dict(h=health(0), health_age=1.5),  # stale FC_HEALTH
        dict(h=health(pc_hold.ARMED_UNKNOWN)),  # no fresh MSP_STATUS on the ESP
        dict(h=health(0, status_age_ms=600)),  # an old MSP_STATUS
        dict(h=health(1)),  # FC_HEALTH says armed
    ]
    for kwargs in unsure:
        for pilot, t in phase_pilots():
            cmd, said = pilot.step(inputs(t=disarmed, **kwargs), t)
            assert cmd != pc_hold.NEUTRAL, (kwargs, pilot.phase, said)


def test_a_sure_disarm_is_neutral_from_every_phase():
    for pilot, t in phase_pilots():
        cmd, said = pilot.step(inputs(t=ground(modes=OVERRIDE)), t)
        assert cmd == pc_hold.NEUTRAL and pilot.phase == pc_hold.IDLE, said
        assert pilot.preflight_ok and not pilot.may_fly


# ---- the pre-flight latch ----


def disarmed_then_armed():
    """Program start, a sure disarm, then armed with SD at the pilot."""
    pilot = pc_hold.HoldPilot()
    pilot.step(inputs(t=ground(modes=ANGLE)), 0.0)
    assert pilot.phase == pc_hold.IDLE and pilot.preflight_ok
    cmd, _ = pilot.step(inputs(t=ground(modes=ARMED | ANGLE)), 0.1)
    assert cmd == pc_hold.NEUTRAL and pilot.preflight_ok
    return pilot


def test_the_normal_order_keeps_neutral_until_t():
    # Safety Rule #7: arm with SD at the pilot, SD to the PC, a, t
    pilot = disarmed_then_armed()
    cmd, _ = pilot.step(inputs(t=ground()), 0.2)  # SD to the PC
    assert cmd == pc_hold.NEUTRAL
    said = pilot.takeoff(1.0, inputs(t=ground()), 0.3)
    assert pilot.phase == pc_hold.ENGAGE, said
    assert not pilot.preflight_ok  # a flight begins: the latch is gone


def latch_break(modes=ARMED | ANGLE, range_cm=1, throttle=1000, **kw):
    t = dataclasses.replace(ground(modes=modes, range_cm=range_cm), **kw)
    rc = list(t.rc)
    rc[pc_hold.FC_RC_THROTTLE] = throttle
    return dataclasses.replace(t, rc=tuple(rc))


def test_each_latch_break_refuses_t_and_never_cuts_later():
    cases = {
        "the pilot's throttle off stick-low": dict(throttle=1050),
        "a reading above 5 cm": dict(range_cm=6),
        "the ALTHOLD bit": dict(modes=ARMED | ANGLE | ALTHOLD),
        "the FAILSAFE bit": dict(modes=ARMED | ANGLE | FAILSAFE),
    }
    for name, kw in cases.items():
        pilot = disarmed_then_armed()
        pilot.step(inputs(t=latch_break(**kw)), 0.2)
        assert not pilot.preflight_ok, name
        _, cmds, _ = steps(pilot, 0.3, [ground()] * 15)
        assert no_neutral(cmds), name
        said = pilot.takeoff(1.0, inputs(t=ground()), 2.0)
        assert said.startswith("t refused"), (name, said)
    stale = disarmed_then_armed()
    stale.step(inputs(t=ground(modes=ARMED | ANGLE), tele_age=0.6), 0.2)
    assert not stale.preflight_ok
    no_health = disarmed_then_armed()
    no_health.step(inputs(t=ground(modes=ARMED | ANGLE), h=None), 0.2)
    assert not no_health.preflight_ok
    sent = disarmed_then_armed()
    sent.sent_cmd = pc_hold.HOLD_CENTRE
    sent.step(inputs(t=ground(modes=ARMED | ANGLE)), 0.2)
    assert not sent.preflight_ok


def test_the_pilot_without_a_reading_ends_the_latch_after_the_grace():
    pilot = disarmed_then_armed()
    blind = latch_break(range_cm=-1)
    pilot.step(inputs(t=blind), 0.2)
    assert pilot.preflight_ok  # a short gap with the stick low: not yet
    pilot.step(inputs(t=blind), 0.6)
    assert not pilot.preflight_ok


def test_start_or_new_session_while_armed_refuses_t_and_never_cuts():
    pilot = pc_hold.HoldPilot()
    _, cmds, _ = steps(pilot, 0.0, [ground()] * 20)
    assert no_neutral(cmds) and pilot.phase == pc_hold.LANDED
    said = pilot.takeoff(1.0, inputs(t=ground()), 3.0)
    assert said == "t refused: LANDED, disarm with SA first"
    session = disarmed_then_armed()
    session.on_new_session(inputs(t=ground()))
    assert not session.preflight_ok
    _, cmds, _ = steps(session, 0.3, [ground()] * 20)
    assert no_neutral(cmds)


def test_only_a_sure_disarm_sets_the_latch():
    pilot = pc_hold.HoldPilot()
    steps(pilot, 0.0, [ground()] * 30)  # armed on the floor, long
    assert not pilot.preflight_ok
    pilot.step(inputs(t=ground(modes=ANGLE), h=None), 4.0)
    assert not pilot.preflight_ok
    pilot.step(inputs(t=ground(modes=ANGLE)), 4.1)
    assert pilot.preflight_ok


# ---- the LANDED command and its exits ----


def test_landed_sends_the_land_stick_or_the_centre_when_althold_is_off():
    pilot, t = landed_pilot()
    assert pilot.may_fly
    cmd, _ = pilot.step(inputs(t=fly(2, debug=(1200, 100, -30, 2))), t)
    assert cmd == AUTOPILOT.descend
    no_bit = fly(2, modes=ARMED | ANGLE | OVERRIDE, debug=(1200, 100, -30, 2))
    cmd, _ = pilot.step(inputs(t=no_bit), t + 0.1)
    # ALTHOLD off after a flight: raw 1297 (a sink), not raw 1083 (a cut)
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, _ = pilot.step(inputs(t=no_bit, tele_age=0.8), t + 0.2)
    assert cmd == pc_hold.HOLD_CENTRE  # stale: the last choice
    cmd, _ = pilot.step(inputs(t=fly(2, debug=(1200, 100, -30, 2))), t + 0.3)
    assert cmd == AUTOPILOT.descend
    never = engaging_pilot(sticks=AUTOPILOT)  # ALTHOLD never on
    cmd, _ = never.step(inputs(t=ground()), 1.05)
    assert never.phase == pc_hold.LANDED and cmd == AUTOPILOT.descend
    assert not never.may_fly


def test_landed_stays_until_a_sure_disarm():
    pilot, t = landed_pilot()
    msgs = [fly(80, debug=(1200, 100, 30, 80))] * 10  # readings high again
    msgs += [fly(2, modes=PILOT_FLIES | ALTHOLD, debug=(1200, 100, 0, 2))] * 5
    msgs += [fly(2, debug=(1200, 100, 0, 2))] * 5  # SD back to the PC
    t, cmds, _ = steps(pilot, t, msgs)
    assert pilot.phase == pc_hold.LANDED and no_neutral(cmds)
    inp = inputs(t=fly(2, debug=(1200, 100, 0, 2)))
    assert pilot.takeoff(1.0, inp, t) == "t refused: LANDED, disarm with SA first"
    assert pilot.hold_here(inp) == "h refused: LANDED, disarm with SA first"
    assert pilot.land(inp, t).startswith("l refused: LANDED already")
    assert pilot.alarm == pc_hold.LANDED_TEXT and pilot.notice is None
    cmd, said = pilot.step(inputs(t=ground(modes=OVERRIDE)), t)
    assert cmd == pc_hold.NEUTRAL and said == "disarmed: idle (neutral)"


def test_landed_repeats_its_line_every_5_s():
    pilot, t = landed_pilot()
    lines = []
    for i in range(60):
        _, said = pilot.step(inputs(t=floor_messages(1)[0]), t + 0.1 * i)
        if said:
            lines.append(said)
    assert lines and all(line == pc_hold.LANDED_LINE for line in lines)
    assert len(lines) == 1  # 6 s: once (the entry line was 1.5 s before)


def test_k_and_q_need_a_repeat_while_armed():
    pilot, t = landed_pilot()
    armed = inputs(t=floor_messages(1)[0])
    said = pilot.stop_needs_repeat("k", armed, t)
    assert said is not None and "1500 us + HOLD" in said and "k again" in said
    assert pilot.stop_needs_repeat("q", armed, t + 1.0) is not None  # another key
    assert pilot.stop_needs_repeat("q", armed, t + 2.0) is None
    assert pilot.stop_needs_repeat("k", armed, t + 3.0) is not None
    assert pilot.stop_needs_repeat("k", armed, t + 6.5) is not None  # too late
    assert pilot.stop_needs_repeat("k", armed, t + 7.0) is None
    disarmed = inputs(t=ground(modes=OVERRIDE))
    assert pilot.stop_needs_repeat("k", disarmed, t + 9.0) is None


def test_the_send_point_blocks_any_throttle_low_while_armed(monkeypatch):
    pilot = autopilot_reached()
    monkeypatch.setattr(pilot, "_holding", lambda inp, now: (pc_hold.NEUTRAL, None))
    cmd, said = pilot.step(inputs(t=fly(100, debug=(1300, 100, 100, 100))), 7.0)
    assert cmd == AUTOPILOT.descend and pilot.phase == pc_hold.LANDED
    assert said.startswith("BUG: throttle low blocked")


# ---- the invariant over random telemetry ----


class ArmWatch:
    """The rule written apart from the code: NEUTRAL while not disarmed for
    sure only after a sure disarm with nothing since that could be a flight
    (decision of 2026-12-16)."""

    def __init__(self):
        self.clean = False
        self.blind_since = None

    def see(self, inp, now, last_cmd):
        tele = inp.tele
        fresh = tele is not None and inp.tele_age_s < pc_hold.TELEMETRY_LOSS_S
        h = inp.health
        h_fresh = (
            h is not None
            and inp.health_age_s < 1.0
            and h.armed != pc_hold.ARMED_UNKNOWN
        )
        if fresh and h_fresh and tele.modes & ARMED == 0 and h.armed == 0:
            if h.status_age_ms < 500:
                self.clean = True
                self.blind_since = None
                return True
        if last_cmd is not None and last_cmd != pc_hold.NEUTRAL:
            self.clean = False
        if not fresh or not h_fresh:
            self.clean = False
            return False
        pilot = tele.modes & OVERRIDE == 0
        if tele.modes & (ALTHOLD | FAILSAFE):
            self.clean = False
        if pilot and tele.rc[pc_hold.FC_RC_THROTTLE] >= 1050:
            self.clean = False
        if tele.range_cm > pc_hold.GROUND_MAX_CM:
            self.clean = False
        if tele.range_cm < pc_hold.RANGE_MIN_VALID_CM:
            if self.blind_since is None:
                self.blind_since = now
            if pilot and now - self.blind_since >= pc_hold.NO_READING_GRACE_S:
                self.clean = False
        else:
            self.blind_since = None
        return False


def random_inputs(rng, t_now):
    reading = rng.choice([-1, 0, 1, 2, 3, 4, 5, 6, 12, 15, 20, 40, 100])
    modes = ARMED * (rng.random() < 0.95) | ANGLE
    if rng.random() < 0.7:
        modes |= OVERRIDE
    if rng.random() < 0.5:
        modes |= ALTHOLD
    if rng.random() < 0.02:
        modes |= FAILSAFE
    throttle = rng.choice([1000, 1000, 1000, 1049, 1050, 1300, 1500])
    target = rng.choice([-40, 2, 12, 15, 25, 100])
    tele_now = latch_break(
        modes=modes,
        range_cm=reading,
        throttle=throttle,
        alt_cm=rng.choice([reading, 0, 100]),
        debug=(1200, 100, target, rng.choice([reading, 2, 100])),
    )
    h_kind = rng.random()
    armed_bit = modes & ARMED
    if h_kind < 0.8:
        h, age = health(armed_bit), 0.1
    elif h_kind < 0.85:
        h, age = None, 1e9
    elif h_kind < 0.9:
        h, age = health(0), 1.5
    elif h_kind < 0.95:
        h, age = health(pc_hold.ARMED_UNKNOWN), 0.1
    else:
        h, age = health(armed_bit, status_age_ms=700), 0.1
    tele_age = 0.05 if rng.random() < 0.95 else 0.8
    return inputs(t=tele_now, tele_age=tele_age, h=h, health_age=age)


def test_throttle_low_only_after_a_sure_disarm_with_no_flight_since():
    import random

    for seed in range(150):
        rng = random.Random(seed)
        sticks = AUTOPILOT if seed % 2 else STICKS
        pilot = pc_hold.HoldPilot(sticks=sticks)
        watch = ArmWatch()
        last = None
        t = 0.0
        for _ in range(400):
            inp = random_inputs(rng, t)
            sure = watch.see(inp, t, last)
            roll = rng.random()
            if roll < 0.02:
                pilot.takeoff(rng.choice([0.3, 1.0]), inp, t)
            elif roll < 0.03:
                pilot.hold_here(inp)
            elif roll < 0.04:
                pilot.land(inp, t)
            cmd, said = pilot.step(inp, t)
            assert said is None or "BUG" not in said, (seed, t, said)
            if cmd == pc_hold.NEUTRAL:
                assert sure or (watch.clean and pilot.phase == pc_hold.IDLE), (
                    seed,
                    round(t, 1),
                    pilot.phase,
                    said,
                )
            last = cmd
            t += 0.1


# ---- review round 12 (2026-12-16) and the mutants that survived it ----


def test_the_latch_ignores_old_rc_and_range_values():
    # R1: the ESP copies old rc[] and range values into every message for up
    # to 10 s; a pilot flight with frozen values must still end the latch
    for age in (301, 5000, pc_hold.AGE_UNKNOWN):
        pilot = disarmed_then_armed()
        frozen = ground(modes=ARMED | ANGLE)  # rc 1000 and 1 cm, but old
        pilot.step(inputs(t=dataclasses.replace(frozen, max_age_ms=age)), 0.2)
        assert not pilot.preflight_ok, age
        cmd, _ = pilot.step(inputs(t=ground()), 0.3)  # SD back, 1 cm
        assert cmd != pc_hold.NEUTRAL, age
    pilot = disarmed_then_armed()
    edge = dataclasses.replace(ground(modes=ARMED | ANGLE), max_age_ms=300)
    cmd, _ = pilot.step(inputs(t=edge), 0.2)
    assert pilot.preflight_ok and cmd == pc_hold.NEUTRAL  # 300 ms: still fresh


def test_neutral_needs_fresh_values_even_with_the_latch():
    pilot = disarmed_then_armed()
    old = inputs(t=dataclasses.replace(ground(), max_age_ms=301))
    assert pilot.preflight_ok and not pilot._neutral_allowed(old)
    assert pilot._neutral_allowed(inputs(t=ground()))


def test_the_armed_bit_off_without_a_sure_disarm_is_not_the_floor():
    # R3: one message without the ARMED bit (no fresh MSP_STATUS on the ESP,
    # an FC reboot) is not a landing at 1 m
    pilot = autopilot_reached()
    lost = fly(100, modes=0, debug=(1300, 100, 100, 100))
    unknown = inputs(t=lost, h=health(pc_hold.ARMED_UNKNOWN))
    assert pc_hold.on_the_ground(unknown) is None
    for i in range(15):
        cmd, said = pilot.step(unknown, 7.0 + 0.1 * i)
        assert pilot.phase == pc_hold.HOLD, said
        assert cmd == pc_hold.HOLD_CENTRE
    assert pilot.where == pc_hold.AIR
    assert not pilot._on_the_floor(unknown, 9.0)
    sure = inputs(t=ground(modes=0))
    assert pc_hold.on_the_ground(sure) is True and pilot._on_the_floor(sure, 9.0)


def test_may_fly_needs_only_fresh_telemetry():
    # R4: FC_HEALTH stale for the whole flight must not leave may_fly False
    pilot = disarmed_then_armed()
    pilot.step(inputs(t=fly(100), h=None), 0.2)
    assert pilot.may_fly and not pilot.preflight_ok
    bit = disarmed_then_armed()
    bit.step(inputs(t=ground(modes=ARMED | ANGLE | ALTHOLD)), 0.2)  # 1 cm
    assert bit.may_fly
    air = disarmed_then_armed()
    air.where = pc_hold.AIR
    air._update_arm(inputs(t=ground()))
    assert air.may_fly and not air.preflight_ok
    raised = pc_hold.althold_curve.raised_threshold_us(STICKS.settings)
    edge = disarmed_then_armed()
    edge.step(inputs(t=latch_break(throttle=raised)), 0.2)
    assert edge.may_fly
    below = disarmed_then_armed()
    below.step(inputs(t=latch_break(throttle=raised - 1)), 0.2)
    assert not below.may_fly and not below.preflight_ok


def test_the_pcs_own_throttle_never_ends_the_latch():
    # With the override on rc[3] is the PC's throttle, not the pilot's stick
    pilot = disarmed_then_armed()
    pc = latch_break(modes=ARMED | ANGLE | OVERRIDE, throttle=1500)
    pilot.step(inputs(t=pc), 0.2)
    assert pilot.preflight_ok and not pilot.may_fly


def test_the_no_reading_grace_ends_the_latch_at_exactly_0_3_s():
    pilot = disarmed_then_armed()
    blind = latch_break(range_cm=-1)
    pilot.step(inputs(t=blind), 0.2)
    assert 0.5 - 0.2 == pc_hold.NO_READING_GRACE_S
    pilot.step(inputs(t=blind), 0.5)
    assert not pilot.preflight_ok


def test_a_gap_in_idle_on_the_floor_lands_at_once():
    # I2/E2: never 1500 + HOLD on the floor (it raises the throttle and
    # engages ALTHOLD there): LANDED with the land stick at once
    pilot = disarmed_then_armed()
    cmd, said = pilot.step(inputs(t=ground(), tele_age=0.6), 0.2)
    assert pilot.phase == pc_hold.LANDED and cmd == STICKS.descend, said
    assert "no fresh FC_TELEMETRY in idle" in said
    unsure = disarmed_then_armed()
    cmd, said = unsure.step(inputs(t=ground(modes=ANGLE), h=None), 0.2)
    assert unsure.phase == pc_hold.LANDED and cmd == STICKS.descend, said
    assert "disarm not confirmed" in said
    air = disarmed_then_armed()
    air.where = pc_hold.AIR
    cmd, _ = air.step(inputs(t=ground(), tele_age=0.6), 0.2)
    assert air.phase == pc_hold.HOLD and cmd == pc_hold.HOLD_CENTRE
    session = disarmed_then_armed()
    session.on_new_session(inputs(t=ground()))
    assert session.phase == pc_hold.IDLE
    cmd, _ = session.step(inputs(t=ground(), tele_age=0.6), 0.3)
    assert session.phase == pc_hold.LANDED and cmd == STICKS.descend


def test_a_landed_entry_on_stale_telemetry_ignores_an_old_choice():
    pilot = disarmed_then_armed()
    pilot.landed_cmd = pc_hold.HOLD_CENTRE  # from an earlier LANDED
    cmd, _ = pilot.step(inputs(t=ground(), tele_age=0.6), 0.2)
    assert cmd == STICKS.descend


def test_idle_known_in_the_air_holds_even_on_a_floor_reading():
    pilot = idle_pilot()
    pilot.preflight_ok = False
    pilot.where = pc_hold.AIR
    cmd, said = pilot.step(inputs(t=ground()), 1.0)
    assert pilot.phase == pc_hold.HOLD and cmd == pc_hold.HOLD_CENTRE, said
    stale = idle_pilot()
    stale.preflight_ok = False
    stale.air_since = 0.5  # air readings counting, not yet "air"
    cmd, _ = stale.step(inputs(t=ground(), tele_age=0.6), 1.0)
    assert stale.phase == pc_hold.LANDED and cmd == STICKS.descend


def test_t_without_the_latch_is_refused_with_its_reason():
    # E3: the refusal had no test
    pilot = idle_pilot()
    pilot.preflight_ok = False
    said = pilot.takeoff(1.0, inputs(t=ground()), 1.0)
    assert said == (
        "t refused: arm history unknown or the drone may have flown since the "
        "arm; disarm with SA and arm again"
    )
    assert pilot.phase == pc_hold.IDLE


def test_the_stop_warning_says_what_the_esp_will_do():
    # R5/E5: after throttle low the ESP sends throttle low, then stops
    pilot = disarmed_then_armed()
    pilot.sent_cmd = pc_hold.NEUTRAL
    armed = inputs(t=ground())
    said = pilot.stop_needs_repeat("k", armed, 1.0)
    assert "the ESP will send throttle low, then stop" in said
    pilot.sent_cmd = STICKS.descend
    said = pilot.stop_needs_repeat("q", armed, 2.0)
    assert "1500 us + HOLD" in said


def test_a_stop_repeat_counts_at_exactly_3_s_and_only_once():
    pilot, t = landed_pilot()
    armed = inputs(t=floor_messages(1)[0])
    t0 = 100.0
    assert pilot.stop_needs_repeat("k", armed, t0) is not None
    assert pilot.stop_needs_repeat("k", armed, t0 + 3.0) is None
    t1 = 200.0
    assert pilot.stop_needs_repeat("k", armed, t1) is not None
    assert pilot.stop_needs_repeat("k", armed, t1 + 1.0) is None
    assert pilot.stop_needs_repeat("k", armed, t1 + 2.0) is not None  # anew


def test_fc_health_and_a_sure_disarm_at_the_edges():
    off = ground(modes=ANGLE)
    assert not pc_hold.health_fresh(inputs(t=off, h=health(0), health_age=1.0))
    assert pc_hold.health_fresh(inputs(t=off, h=health(0), health_age=0.99))
    assert not pc_hold.disarmed_known(inputs(t=off, h=health(0, status_age_ms=500)))
    assert pc_hold.disarmed_known(inputs(t=off, h=health(0, status_age_ms=499)))
    # The ARMED bit on and FC_HEALTH armed 0: not a sure disarm
    assert not pc_hold.disarmed_known(inputs(t=ground(), h=health(0)))


def test_a_new_session_keeps_landed():
    pilot, t = landed_pilot()
    said = pilot.on_new_session(inputs(t=floor_messages(1)[0]))
    assert said == "new session: still LANDED (land stick, HOLD on) until SA"
    assert pilot.phase == pc_hold.LANDED


def test_the_latch_only_counts_in_idle():
    pilot = disarmed_then_armed()
    armed = inputs(t=ground())
    pilot.phase = pc_hold.HOLD
    assert pilot.preflight_ok and not pilot._neutral_allowed(armed)
    pilot.preflight_ok = False
    assert pilot._neutral_allowed(inputs(t=ground(modes=ANGLE)))  # sure disarm


def test_ground_checks_the_latch_as_idle_from_any_phase():
    pilot = disarmed_then_armed()
    pilot.phase = pc_hold.SETTLE
    cmd, said = pilot._ground(inputs(t=ground()), 0.3, "idle line", "why")
    assert cmd == pc_hold.NEUTRAL and said == "idle line"
    assert pilot.phase == pc_hold.IDLE


def test_landed_says_its_line_5_s_after_entry_not_before():
    pilot = disarmed_then_armed()
    t0 = 10.0
    _, said = pilot.step(inputs(t=ground(), tele_age=0.6), t0)
    assert pilot.phase == pc_hold.LANDED and pc_hold.LANDED_LINE in said
    _, said = pilot.step(inputs(t=ground()), t0 + 0.1)
    assert said is None  # the entry line was just said
    _, said = pilot.step(inputs(t=ground()), t0 + 5.0)
    assert said == pc_hold.LANDED_LINE  # exactly 5 s


def test_the_csv_row_has_the_latch_and_may_fly_in_their_columns():
    pilot = disarmed_then_armed()
    pilot.may_fly = True
    pilot.preflight_ok = False
    live = pc_hold.Live()
    row = pc_hold.csv_row(1.0, live, pilot, now=1.0)
    header = pc_hold.CSV_HEADER
    assert row[header.index("preflight_ok")] == 0
    assert row[header.index("may_fly")] == 1


def test_the_start_lands_only_on_a_floor_reading_now():
    # A floor run can end its time in a gap; with no reading now the settle
    # holds. Never seen in the air, the hold goes to LANDED after 1 s of
    # floor readings in it (round 12 R2: not 1500 + HOLD on the floor)
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    t, _, _ = steps(pilot, 0.0, [ground()] * 10)
    assert pilot.phase == pc_hold.SETTLE
    cmd, _ = pilot.step(inputs(t=ground(range_cm=-1)), 1.0)
    assert pilot._floor_for(1.0) and cmd == pc_hold.HOLD_CENTRE
    assert pilot.phase == pc_hold.HOLD and pilot.where is None
    t, cmds, _ = steps(pilot, 1.1, [ground()] * 10)
    assert set(cmds) == {pc_hold.HOLD_CENTRE} and pilot.phase == pc_hold.HOLD
    cmd, said = pilot.step(inputs(t=ground()), t)
    assert pilot.phase == pc_hold.LANDED and cmd == AUTOPILOT.descend, said
    assert "never seen in the air" in said


def test_a_hold_after_a_flight_needs_the_confirmed_floor():
    # Seen in the air: a floor run alone is not the floor (a false reading at
    # 1 m); the hold stays until the tracker confirms it or SA
    pilot = autopilot_reached()
    assert pilot.where == pc_hold.AIR
    t, cmds, _ = steps(pilot, 7.0, [fly(2, debug=(1300, 100, 100, 2))] * 20)
    assert pilot.phase == pc_hold.HOLD and set(cmds) == {pc_hold.HOLD_CENTRE}


def test_a_floor_run_came_down_from_20_cm_or_less():
    pilot = pc_hold.HoldPilot()
    assert not pilot._run_came_down()  # no run
    pilot.floor_since = 1.0
    assert pilot._run_came_down()  # a run with nothing before it
    pilot.floor_from = pc_hold.LAND_DROPOUT_DESCEND_CM
    assert pilot._run_came_down()
    pilot.floor_from = pc_hold.LAND_DROPOUT_DESCEND_CM + 1
    assert not pilot._run_came_down()
    pilot.floor_since = None
    pilot.floor_from = None
    assert not pilot._run_came_down()


def test_a_wrong_fc_altitude_alarm_keeps_the_hold_at_the_start():
    # Round 13 R1: a false 2 cm at 1 m after a restart (FC target 100): the
    # PC holds; the floor run never makes it LANDED
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    false_low = fly(2, debug=(1250, 100, 100, 2))
    for i in range(30):
        cmd, said = pilot.step(inputs(t=false_low), 0.1 * i)
        assert pilot.phase != pc_hold.LANDED, said
    assert pilot.phase in (pc_hold.SETTLE, pc_hold.HOLD)
    assert cmd == pc_hold.HOLD_CENTRE
    # A latched alarm alone also blocks it (target and altitude both 2)
    alarmed = pc_hold.HoldPilot(sticks=AUTOPILOT)
    alarmed.mismatch = 0.0
    alarmed.mismatch_text = pc_hold.ALT_GAP_TEXT
    low = fly(2, debug=(1250, 100, 2, 2))
    for i in range(30):
        cmd, said = alarmed.step(inputs(t=low), 0.1 * i)
        assert alarmed.phase != pc_hold.LANDED, said
    assert alarmed.alarm == pc_hold.ALT_GAP_TEXT


def test_a_hand_back_into_landed_says_why():
    # Round 13 R4: the hand-back's line was dropped
    pilot = disarmed_then_armed()
    old = dataclasses.replace(ground(), max_age_ms=301)  # SD back, old values
    _, said = pilot.step(inputs(t=old), 0.2)
    assert pilot.phase == pc_hold.LANDED
    assert said is not None and pc_hold.LANDED_LINE in said


def test_the_unconfirmed_floor_needs_nothing_against_it():
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    ok = inputs(t=ground(modes=FLYING, alt_cm=5))
    assert pilot._unconfirmed_floor_ok(ok)
    assert not pilot._unconfirmed_floor_ok(inputs(t=ground(alt_cm=6)))
    assert not pilot._unconfirmed_floor_ok(inputs(t=ground(alt_cm=-6)))
    up = dataclasses.replace(ground(modes=FLYING), debug=(1300, 100, 16, 0))
    assert not pilot._unconfirmed_floor_ok(inputs(t=up))
    off = dataclasses.replace(ground(), debug=(1300, 100, 16, 0))  # old debug
    assert pilot._unconfirmed_floor_ok(inputs(t=off))
    pilot.mismatch = 1.0
    assert not pilot._unconfirmed_floor_ok(ok)


def test_a_hold_never_seen_in_the_air_needs_the_fc_altitude_about_0():
    # Round 13 R2 in the hold branch: the FC altitude at 30 cm keeps the hold
    pilot = pc_hold.HoldPilot(sticks=AUTOPILOT)
    t, _, _ = steps(pilot, 0.0, [ground()] * 10)
    pilot.step(inputs(t=ground(range_cm=-1)), 1.0)  # a gap: hold
    assert pilot.phase == pc_hold.HOLD and pilot.where is None
    t, cmds, _ = steps(pilot, 1.1, [ground(alt_cm=30)] * 20)
    assert pilot.phase == pc_hold.HOLD and set(cmds) == {pc_hold.HOLD_CENTRE}
    cmd, _ = pilot.step(inputs(t=ground()), t)  # the FC altitude agrees
    assert pilot.phase == pc_hold.LANDED and cmd == AUTOPILOT.descend
