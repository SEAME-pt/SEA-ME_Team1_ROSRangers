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
        rc=(1500, 1500, 1500, 1500, 1900, 1500, 1500, 1000),
        motor=tuple(motor),
        debug=(1, -2, 3, -4),
        amperage_ca=250,
        mah_drawn=42,
        modes=modes,
        max_age_ms=max_age_ms,
    )


def state(esp_state=EspState.STREAMING, vbat=1560):
    return State(esp_state, 1, 7, 0, 15, -25, 90, vbat, 0, 0, 0, 0, 0, 0)


def inputs(t=None, s=None, tele_age=0.05, state_age=0.2):
    if t is None:
        t = tele()
    if s is None:
        s = state()
    return pc_hold.Inputs(t, tele_age, s, state_age)


# ---------- stick values ----------


def test_stick_values_sit_on_the_right_side_of_the_althold_band():
    # ADR-010 (2026-12-09): the band is about 1245-1805 us of stick.
    assert 1245 < pc_hold.THROTTLE_CENTRE_US < 1805
    assert 1805 < pc_hold.CLIMB_STICK_US <= 1805 + 195 * 0.15  # a slow climb
    assert 1050 < pc_hold.LAND_STICK_US < 1245
    assert 1245 - pc_hold.LAND_STICK_US <= 195 * 0.15  # a slow descent


def test_commands_map_to_setpoint_throttle_and_flags():
    assert pc_hold.CLIMB.throttle == pc_hold.CLIMB_STICK_US - 1000
    assert pc_hold.CLIMB.flags == pc_hold.SETPOINT_FLAG_HOLD == 1
    assert pc_hold.HOLD_CENTRE.throttle == 500 and pc_hold.HOLD_CENTRE.mode == 1
    assert pc_hold.NEUTRAL.mode == 0 and pc_hold.NEUTRAL.flags == 0
    assert pc_hold.NEUTRAL.throttle == 0


# ---------- take-off checks ----------


def test_takeoff_is_accepted_when_every_check_passes():
    pilot = pc_hold.HoldPilot()
    said = pilot.takeoff(1.0, inputs(), now=10.0)
    assert pilot.phase == pc_hold.TAKEOFF, said
    assert pilot.target_cm == 100


def check_refused(inp, reason, min_battery=pc_hold.MIN_BATTERY_V):
    pilot = pc_hold.HoldPilot(min_battery)
    said = pilot.takeoff(1.0, inp, now=0.0)
    assert pilot.phase != pc_hold.TAKEOFF
    assert said.startswith("t refused"), said
    assert reason in said, said


def test_takeoff_refused_without_sa_arm():
    check_refused(inputs(t=tele(modes=OVERRIDE)), "FC not armed")


def test_takeoff_refused_with_sd_at_the_pilot():
    check_refused(inputs(t=tele(modes=ARMED)), "override not active")


def test_takeoff_refused_without_a_rangefinder_reading():
    check_refused(inputs(t=tele(range_cm=-1)), "no rangefinder")


def test_range_zero_is_no_reading():
    # Betaflight without USE_RANGEFINDER answers MSP_SONAR_ALTITUDE with 0
    assert pc_hold.RANGE_MIN_VALID_CM == 1
    check_refused(inputs(t=tele(range_cm=0)), "no rangefinder")
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(t=tele(range_cm=1)), now=0.0)
    assert pilot.phase == pc_hold.TAKEOFF  # 1 cm (on the ground) is a reading
    cmd, said = pilot.step(inputs(t=tele(range_cm=0)), 0.1)
    assert cmd == pc_hold.HOLD_CENTRE and "no rangefinder" in said


def test_takeoff_refused_on_a_low_battery():
    check_refused(inputs(s=state(vbat=1380)), "battery 13.80 V below 14.00 V")


def test_takeoff_refused_without_fresh_telemetry():
    check_refused(inputs(tele_age=0.6), "no fresh FC_TELEMETRY")
    check_refused(pc_hold.Inputs(None, 1e9, state(), 0.1), "no fresh FC_TELEMETRY")


def test_slow_values_do_not_block_the_takeoff():
    # max_age_ms is the oldest value (debug, current...): not a height gate
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(t=tele(max_age_ms=0xFFFF)), now=0.0)
    assert pilot.phase == pc_hold.TAKEOFF
    cmd, _ = pilot.step(inputs(t=tele(range_cm=30, max_age_ms=0xFFFF)), 0.5)
    assert cmd == pc_hold.CLIMB


def test_takeoff_refused_unless_the_esp_streams():
    check_refused(inputs(s=state(esp_state=EspState.SESSION_IDLE)), "not STREAMING")


def test_takeoff_refused_in_fc_failsafe():
    check_refused(inputs(t=tele(modes=ARMED | OVERRIDE | FAILSAFE)), "failsafe")


def test_target_is_bounded():
    assert pc_hold.parse_target(["t"]) == 1.0
    assert pc_hold.parse_target(["t", "1.5"]) == 1.5
    for bad in ("1.6", "0.1", "x"):
        try:
            pc_hold.parse_target(["t", bad])
        except ValueError:
            continue
        raise AssertionError(bad)


# ---------- the state machine ----------


def idle_pilot():
    pilot = pc_hold.HoldPilot()
    pilot.phase = pc_hold.IDLE
    return pilot


def test_idle_sends_neutral():
    cmd, said = idle_pilot().step(inputs(), 0.0)
    assert cmd == pc_hold.NEUTRAL and said is None


def test_start_holds_until_telemetry_shows_the_ground():
    pilot = pc_hold.HoldPilot()
    assert pilot.phase == pc_hold.SETTLE
    cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)  # nothing known yet
    assert cmd == pc_hold.HOLD_CENTRE
    cmd, said = pilot.step(inputs(t=tele(range_cm=5)), 0.1)
    assert cmd == pc_hold.NEUTRAL and pilot.phase == pc_hold.IDLE, said


def test_start_in_the_air_holds():
    pilot = pc_hold.HoldPilot()
    cmd, _ = pilot.step(inputs(t=tele(range_cm=80)), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE and pilot.phase == pc_hold.HOLD


def test_climbs_then_holds_at_target_minus_5_cm():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    cmd, _ = pilot.step(inputs(t=tele(range_cm=50)), 1.0)
    assert cmd == pc_hold.CLIMB
    cmd, _ = pilot.step(inputs(t=tele(range_cm=94)), 2.0)
    assert cmd == pc_hold.CLIMB
    cmd, said = pilot.step(inputs(t=tele(range_cm=95)), 3.0)
    assert cmd == pc_hold.HOLD_CENTRE and "target reached" in said
    assert pilot.phase == pc_hold.HOLD
    cmd, _ = pilot.step(inputs(t=tele(range_cm=80)), 4.0)
    assert cmd == pc_hold.HOLD_CENTRE  # hold never climbs again by itself


def test_telemetry_loss_while_climbing_holds():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    cmd, said = pilot.step(inputs(t=tele(range_cm=40), tele_age=0.5), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE and "no fresh FC_TELEMETRY" in said
    assert pilot.phase == pc_hold.HOLD


def test_a_failed_check_while_climbing_holds():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    cmd, said = pilot.step(inputs(t=tele(range_cm=40, modes=ARMED)), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE and "override not active" in said


def test_battery_sag_does_not_stop_the_climb():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    cmd, _ = pilot.step(inputs(t=tele(range_cm=40), s=state(vbat=1300)), 0.5)
    assert cmd == pc_hold.CLIMB


def test_climb_time_is_the_fc_target_travel():
    # 99 cm from the ground at 22 cm/s = 4.5 s; a tiny climb gets the minimum
    assert abs(pc_hold.climb_time_s(100, 1) - 4.5) < 0.01
    assert pc_hold.climb_time_s(100, -1) == 100 / 22  # no reading counts as 0
    assert pc_hold.climb_time_s(30, 29) == pc_hold.CLIMB_TIME_MIN_S
    # Landing budget: 100 / 23 x 2 = 8.7 s
    assert abs(pc_hold.land_timeout_s(100) - 8.70) < 0.01


def test_stick_values_match_betaflight_2026_6_2_rates():
    # The worked example in pc_hold: Betaflight's throttle curve (fc/rc.c,
    # min_check 1050, thr_mid 50, thr_hover 30, thr_expo 80) and the
    # ALTHOLD band (ap_hover_throttle 1300, deadband 40 %, climb rate 30).
    import math

    def bezier(x, p0x, p1x, p2x, p0y, p1y, p2y):
        a = p0x - 2 * p1x + p2x
        b = 2 * p1x - 2 * p0x
        c = p0x - x
        if abs(a) < 1e-6:
            t = -c / b
        else:
            t = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
            if not 0 <= t <= 1:
                t = (-b - math.sqrt(b * b - 4 * a * c)) / (2 * a)
        return (1 - t) ** 2 * p0y + 2 * (1 - t) * t * p1y + t * t * p2y

    mid, expo, hover_y = 0.5, 0.8, 0.3
    table = []
    for i in range(12):
        x = i / 11
        if x <= mid:
            y = bezier(x, 0, mid / 2, mid, 0, hover_y / 2 * (1 + expo), hover_y)
        else:
            cp2y = 1 + (hover_y - 1) / 2 * (1 + expo)
            y = bezier(x, mid, (1 + mid) / 2, 1, hover_y, cp2y, 1)
        table.append(round(1000 + 1000 * y))

    def rc_command(stick):
        tmp = (min(max(stick, 1050), 2000) - 1050) * 1000 // 950
        idx, rem = divmod(tmp * 11, 1000)
        if idx >= 11:
            return table[11]
        return table[idx] + (table[idx + 1] - table[idx]) * rem // 1000

    def rate_cms(stick):
        low, high = 1300 - 0.4 * 300, 1300 + 0.4 * 700
        cmd = rc_command(stick)
        if cmd > high:
            return (cmd - high) / (2000 - high) * 300
        if cmd < low:
            return ((cmd - 1000) / (low - 1000) - 1) * 300
        return 0.0

    assert round(rate_cms(pc_hold.CLIMB_STICK_US)) == pc_hold.CLIMB_RATE_CMS
    assert round(-rate_cms(pc_hold.LAND_STICK_US)) == pc_hold.LAND_RATE_CMS
    assert rate_cms(pc_hold.THROTTLE_CENTRE_US) == 0.0


def test_climb_ends_when_the_fc_target_is_at_the_goal():
    # Rising 4 cm per s: the drone lags; after 80 / 22 = 3.6 s the FC target
    # is at 1 m, the stick goes to centre and Betaflight finishes the climb.
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    height, t = 20, 0.0
    cmd = pc_hold.CLIMB
    while cmd == pc_hold.CLIMB and t < 20:
        t += 0.5
        height += 2
        cmd, said = pilot.step(inputs(t=tele(range_cm=height)), t)
    assert cmd == pc_hold.HOLD_CENTRE and "FC target at 100 cm after 3.6 s" in said
    assert t == 4.0


def test_slow_lift_off_is_not_a_stuck_rangefinder():
    # With props the drone may sit on the ground for seconds while the motors
    # spin up: no "not rising" before it leaves the ground.
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(t=tele(range_cm=1)), now=0.0)
    for t in (0.5, 1.0, 2.0, 3.0):
        cmd, said = pilot.step(inputs(t=tele(range_cm=1)), t)
        assert cmd == pc_hold.CLIMB, said
    cmd, _ = pilot.step(inputs(t=tele(range_cm=12)), 3.5)
    assert cmd == pc_hold.CLIMB


def test_frozen_range_after_lift_off_holds():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(t=tele(range_cm=1)), now=0.0)
    cmd, _ = pilot.step(inputs(t=tele(range_cm=15)), 0.5)  # off the ground
    assert cmd == pc_hold.CLIMB
    cmd, _ = pilot.step(inputs(t=tele(range_cm=16)), 1.5)
    assert cmd == pc_hold.CLIMB  # 1 cm in 1 s: still inside the window
    cmd, said = pilot.step(inputs(t=tele(range_cm=16)), 2.1)
    assert cmd == pc_hold.HOLD_CENTRE and "not rising" in said


def test_overshoot_holds():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(0.5, inputs(), now=0.0)
    # The rangefinder still reads low, the FC altitude is above target + 20 cm
    t = tele(range_cm=30)
    jumped = dataclasses.replace(t, alt_cm=71)
    cmd, said = pilot.step(inputs(t=jumped), 0.5)
    assert cmd == pc_hold.HOLD_CENTRE and "above target" in said
    pilot.takeoff(0.5, inputs(), now=1.0)
    cmd, said = pilot.step(inputs(t=tele(range_cm=71)), 1.2)
    assert cmd == pc_hold.HOLD_CENTRE and "above target" in said


def test_land_descends_then_goes_neutral_at_15_cm():
    pilot = pc_hold.HoldPilot()
    pilot.takeoff(1.0, inputs(), now=0.0)
    pilot.hold_here(inputs())
    assert "landing" in pilot.land(inputs(t=tele(range_cm=100)), 0.0)
    cmd, _ = pilot.step(inputs(t=tele(range_cm=60)), 1.0)
    assert cmd == pc_hold.DESCEND
    cmd, said = pilot.step(inputs(t=tele(range_cm=15)), 2.0)
    assert cmd == pc_hold.NEUTRAL and "landed" in said
    assert pilot.phase == pc_hold.IDLE


def test_land_without_a_reading_holds():
    pilot = pc_hold.HoldPilot()
    pilot.phase = pc_hold.LAND
    cmd, said = pilot.step(inputs(t=tele(range_cm=-1)), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE and "no rangefinder" in said
    pilot.phase = pc_hold.LAND
    cmd, _ = pilot.step(inputs(tele_age=1.0), 0.0)
    assert cmd == pc_hold.HOLD_CENTRE


def test_land_ground_check_ends_a_landing_above_15_cm():
    pilot = pc_hold.HoldPilot()
    pilot.phase = pc_hold.HOLD
    pilot.land(inputs(t=tele(range_cm=60)), 0.0)
    cmd, _ = pilot.step(inputs(t=tele(range_cm=25)), 1.0)
    assert cmd == pc_hold.DESCEND
    cmd, _ = pilot.step(inputs(t=tele(range_cm=25)), 2.5)
    assert cmd == pc_hold.DESCEND  # still for 1.5 s only
    cmd, said = pilot.step(inputs(t=tele(range_cm=25)), 3.1)
    assert cmd == pc_hold.NEUTRAL and "on the ground" in said


def test_land_never_takes_a_still_drone_high_up_as_the_ground():
    pilot = pc_hold.HoldPilot()
    pilot.phase = pc_hold.HOLD
    pilot.land(inputs(t=tele(range_cm=100)), 0.0)  # timeout 100 / 23 x 2 = 8.7 s
    cmd, _ = pilot.step(inputs(t=tele(range_cm=60)), 3.0)
    assert cmd == pc_hold.DESCEND
    cmd, _ = pilot.step(inputs(t=tele(range_cm=60)), 8.0)
    assert cmd == pc_hold.DESCEND  # still at 60 cm: not the ground
    cmd, said = pilot.step(inputs(t=tele(range_cm=60)), 9.0)
    assert cmd == pc_hold.HOLD_CENTRE and "land with the radio" in said
    assert pilot.phase == pc_hold.HOLD  # never throttle low in the air


def test_land_from_idle_is_refused():
    pilot = idle_pilot()
    assert pilot.land(inputs(), 0.0).startswith("l refused")


def test_hold_from_idle_needs_arm_and_override():
    pilot = idle_pilot()
    assert pilot.hold_here(inputs(t=tele(modes=ARMED))).startswith("h refused")
    assert pilot.phase == pc_hold.IDLE
    pilot.hold_here(inputs())
    assert pilot.phase == pc_hold.HOLD


def test_stop_sends_nothing_and_refuses_takeoff():
    pilot = pc_hold.HoldPilot()
    pilot.stop()
    assert pilot.step(inputs(), 0.0) == (None, None)
    assert pilot.takeoff(1.0, inputs(), 0.0).startswith("t refused")
    assert pilot.on_new_session(inputs()) is None
    assert pilot.phase == pc_hold.STOPPED


def test_new_session_while_flying_holds_never_neutral():
    for phase in (pc_hold.TAKEOFF, pc_hold.HOLD, pc_hold.LAND):
        pilot = pc_hold.HoldPilot()
        pilot.phase = phase
        # even if the last reading looked low: the phase says airborne
        assert "type a" in pilot.on_new_session(inputs(t=tele(range_cm=5)))
        assert pilot.phase == pc_hold.HOLD
        cmd, _ = pilot.step(pc_hold.Inputs(), 0.0)  # first SETPOINT: the HOLD one
        assert cmd == pc_hold.HOLD_CENTRE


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
    result, f = udp.receive(link.hold_setpoint(pc_hold.CLIMB))
    assert result == RxResult.ACCEPTED
    sp = decode_setpoint(f.payload)
    assert sp.mode == 1 and sp.throttle == pc_hold.CLIMB_STICK_US - 1000
    assert sp.flags == 1 and sp.roll == 0 and sp.pitch == 0 and sp.yaw_rate == 0
    rc = setpoint_to_rc(sp)
    assert rc[2] == pc_hold.CLIMB_STICK_US and rc[6] == 2000  # AUX3: ALTHOLD + POS HOLD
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


def test_twin_api_is_used_not_the_fallback():
    assert pc_hold.TELEMETRY_FALLBACK is False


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
    assert fc["range_cm"] == 87 and fc["throttle_us"] == 1500
    assert fc["modes"]["ARMED"] and fc["modes"]["ALTHOLD"]
    assert not fc["modes"]["OVERRIDE"] and not fc["modes"]["FAILSAFE"]
    assert fc["sd"] == "PC (LED off)" and fc["sa"] == "ARM"
    assert fc["balance"] == {"front_minus_back": 100.0, "left_minus_right": 0.0}
    assert fc["amps"] == 2.5 and fc["mah"] == 42 and fc["debug"] == [1, -2, 3, -4]
    st = data["state"]
    assert st["esp_state"] == "STREAMING" and st["vbat"] == 15.6
    assert st["roll_deg"] == 1.5 and st["pitch_deg"] == -2.5
    assert data["link"]["tele_fresh"] is True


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
