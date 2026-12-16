"""Unit tests of althold_curve.py (#236): Betaflight 2026.6.2's throttle curve
and ALTHOLD climb rate, repeated on the PC. The expected numbers are the worked
examples in pc_hold.py before 2026-12-15 (checked against Betaflight's source)
and the values approved for the first take-off tests."""

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "bench")
)

import althold_curve as ac  # noqa: E402

# The FC settings until 2026-12-15: hover 1300, climb rate 30 dm/s
OLD = ac.FcThrottleSettings(
    alt_hold_climb_rate=30, ap_hover_throttle=1300, ap_throttle_max=1900
)
NEW = ac.APPROVED


def test_throttle_curve_table():
    # thr_mid 50, thr_hover 30, thr_expo 80 (both setting sets share the curve)
    assert ac.lookup_table(NEW) == [
        1000,
        1090,
        1165,
        1223,
        1266,
        1293,
        1317,
        1380,
        1479,
        1616,
        1789,
        2000,
    ]


def test_linear_curve_is_a_straight_line_from_min_check():
    # thr_mid 50, thr_hover 50, thr_expo 0: a straight line from min_check
    # (1050) to 2000, so 1525 -> 1500 (E8: not stick = rcCommand)
    flat = ac.FcThrottleSettings(thr_hover=50, thr_expo=0)
    assert ac.lookup_table(flat)[0] == 1000 and ac.lookup_table(flat)[-1] == 2000
    assert abs(ac.rc_command(1525, flat) - 1500) <= 1


def test_rc_command_matches_the_old_worked_examples():
    assert ac.rc_command(1500, OLD) == 1297
    assert ac.rc_command(1825, OLD) == 1611
    assert ac.rc_command(1225, OLD) == 1166
    assert ac.rc_command(900, OLD) == 1000  # below min_check: the curve's floor
    assert ac.rc_command(2100, OLD) == 2000


def test_old_rates_match_the_old_worked_examples():
    # 1825 -> +22.1 cm/s, 1225 -> -23.3 cm/s, 1500 -> hold
    assert abs(ac.target_rate_cms(1825, OLD) - 22.1) < 0.1
    assert abs(ac.target_rate_cms(1225, OLD) + 23.3) < 0.1
    assert ac.target_rate_cms(1500, OLD) == 0.0


def test_band_for_the_approved_settings():
    low, high = ac.band(NEW)
    assert round(low) == 1138 and round(high) == 1538
    assert ac.max_rate_cms(NEW) == 50.0


def test_stick_for_rate_never_goes_faster_than_asked():
    climb = ac.stick_for_rate(20, NEW)
    land = ac.stick_for_rate(-20, NEW)
    assert climb == 1881 and ac.rc_command(climb, NEW) == 1722
    assert land == 1130 and ac.rc_command(land, NEW) == 1083
    assert 19.9 < ac.target_rate_cms(climb, NEW) <= 20
    assert -20 <= ac.target_rate_cms(land, NEW) < -19.9
    # one more us would be faster than 20 cm/s
    assert ac.target_rate_cms(climb + 1, NEW) > 20
    assert ac.target_rate_cms(land - 1, NEW) < -20


def test_stick_for_rate_refuses_what_no_stick_gives():
    for rate in (0.001, -0.001):
        tiny = ac.FcThrottleSettings(alt_hold_climb_rate=0)
        try:
            ac.stick_for_rate(rate, tiny)
        except ValueError:
            continue
        raise AssertionError(rate)


def test_raised_threshold_and_band_checks():
    assert ac.raised_threshold_us(NEW) == 1288  # 1050 + 25 % of 950 = 1287.5
    assert ac.in_band(1500, NEW)
    assert not ac.in_band(1040, NEW)  # below min_check: "throttle low"
    assert not ac.in_band(1881, NEW)


def test_hover_zero_is_not_supported():
    try:
        ac.band(ac.FcThrottleSettings(ap_hover_throttle=0))
    except ValueError as e:
        assert "capture" in str(e)
    else:
        raise AssertionError("accepted")


DIFF = """# diff all
set alt_hold_climb_rate = 30
set alt_hold_deadband = 40
set ap_hover_throttle = 1300

profile 0

# profile 0
set thr_hover = 99

rateprofile 0

# rateprofile 0
set thr_expo = 80
set thr_hover = 30

rateprofile 1

# rateprofile 1
set thr_hover = 70
set thr_expo = 10

battery_profile 0

# restore original rateprofile selection
rateprofile {in_use}
"""


def test_settings_from_diff_reads_the_rate_profile_in_use(tmp_path):
    path = tmp_path / "diff.txt"
    path.write_text(DIFF.format(in_use=0))
    s = ac.settings_from_diff(path)
    assert s.thr_hover == 30 and s.thr_expo == 80
    assert s.thr_mid == 50  # not in the diff: Betaflight's default
    assert s.ap_hover_throttle == 1300 and s.alt_hold_climb_rate == 30
    assert s.ap_throttle_max == 1900 and s.min_check == 1050  # defaults
    path.write_text(DIFF.format(in_use=1))
    s = ac.settings_from_diff(path)
    assert s.thr_hover == 70 and s.thr_expo == 10


def test_settings_from_the_committed_diff():
    repo = pathlib.Path(__file__).resolve().parents[3]
    path = repo / "drone/config/betaflight/2026.6.2/diff_all_2026-12-14_184001.txt"
    s = ac.settings_from_diff(path)
    assert s == OLD


def test_throttle_curve_matches_betaflight_c():
    # I8: golden rows from a float32 C build of rc.c (quadraticBezier and
    # initRcProcessing at e0b7bb01b), an independent check of lookup_table.
    # (The x control points are always evenly spaced, so a = 0 and _bezier's
    # quadratic-root branch is never used, in Python or in Betaflight.)
    golden = {
        (30, 30, 80): [
            1000,
            1142,
            1239,
            1293,
            1317,
            1358,
            1418,
            1497,
            1594,
            1711,
            1846,
            2000,
        ],
        (70, 40, 50): [
            1000,
            1075,
            1142,
            1203,
            1258,
            1305,
            1346,
            1380,
            1430,
            1565,
            1755,
            2000,
        ],
    }
    for (mid, hover, expo), table in golden.items():
        s = ac.FcThrottleSettings(thr_mid=mid, thr_hover=hover, thr_expo=expo)
        assert ac.lookup_table(s) == table, (mid, hover, expo)


def full_diff(extra=""):
    return (
        "# version\n# Betaflight 2026.6.2\n\n# master\n"
        "set alt_hold_climb_rate = 5\nset alt_hold_deadband = 40\n"
        "set ap_hover_throttle = 1230\nset ap_throttle_max = 1500\n"
        "set altitude_source = RANGEFINDER_ONLY\nset msp_override_channels_mask = 111\n"
        "set debug_mode = AUTOPILOT_ALTITUDE\nset serial_update_rate_hz = 500\n"
        f"{extra}\n"
        "rateprofile 0\n\n# rateprofile 0\nset thr_expo = 80\nset thr_hover = 30\n"
    )


def test_read_diff_accepts_a_full_diff(tmp_path):
    path = tmp_path / "d.txt"
    path.write_text(full_diff())
    info = ac.read_diff(path)
    assert info.problems == () and info.settings == NEW
    assert info.debug_mode == "AUTOPILOT_ALTITUDE"
    path.write_text(full_diff().replace("set debug_mode = AUTOPILOT_ALTITUDE\n", ""))
    info = ac.read_diff(path)
    assert info.debug_mode == "NONE"
    assert info.problems == (
        "debug_mode = NONE, not AUTOPILOT_ALTITUDE: without the FC target "
        "(debug[2]) nothing checks the settings before lift-off",
    )


def test_read_diff_lists_every_problem(tmp_path):
    # R1/E9: cut files, missing settings and what else changes the stick
    path = tmp_path / "d.txt"
    path.write_text(
        "set ap_hover_throttle = 1230\nfeature 3D\nset vbat_cutoff_percent = 85\n"
    )
    problems = " / ".join(ac.read_diff(path).problems)
    assert "# version" in problems and "rateprofile" in problems
    assert (
        "does not set alt_hold_climb_rate, alt_hold_deadband, thr_hover, thr_expo"
        in problems
    )
    assert "3D" in problems and "vbat_cutoff_percent = 85" in problems
    path.write_text(full_diff("set vbat_cutoff_percent = 100"))
    assert ac.read_diff(path).problems == ()


def test_read_diff_of_the_committed_file():
    repo = pathlib.Path(__file__).resolve().parents[3]
    path = repo / "drone/config/betaflight/2026.6.2/diff_all_2026-12-14_184001.txt"
    info = ac.read_diff(path)
    # mask 8 (the team's default) and no debug_mode: not the PC take-off set-up
    assert len(info.problems) == 2
    assert "msp_override_channels_mask = 8" in info.problems[0]
    assert "debug_mode = NONE" in info.problems[1]
    assert info.settings == OLD and info.debug_mode == "NONE"


def test_read_diff_needs_serial_update_rate_500(tmp_path):
    # Round 6 I5: at the default 100 Hz the ESP's polls do not fit
    path = tmp_path / "d.txt"
    path.write_text(full_diff().replace("set serial_update_rate_hz = 500\n", ""))
    assert any("serial_update_rate_hz" in p for p in ac.read_diff(path).problems)
    path.write_text(full_diff().replace("rate_hz = 500", "rate_hz = 100"))
    problems = ac.read_diff(path).problems
    assert problems == (
        "serial_update_rate_hz = 100: below 500, the ESP's telemetry polls do not "
        "fit (fc_link.hpp L40-L50)",
    )
