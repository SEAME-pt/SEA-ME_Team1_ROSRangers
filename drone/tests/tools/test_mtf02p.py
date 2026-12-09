"""Unit tests of drone/tools/mtf02p/mtf02p_analyze.py (#200): the MTF-02P bench tables.
No drone, no FC."""

import pathlib
import sys

import pytest

sys.path.insert(
    0,
    str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "mtf02p"),
)

import mtf02p_analyze as analyze  # noqa: E402


def _height_row(real, t, rangefinder, altitude):
    return {
        "real_cm": str(real),
        "t_s": str(t),
        "rangefinder_cm": str(rangefinder),
        "fc_altitude_cm": str(altitude),
    }


def test_height_table_groups_by_height_and_skips_missing_readings():
    rows = [
        _height_row(50, 0.0, 48, -20),
        _height_row(50, 0.1, 49, -24),
        _height_row(50, 0.2, -1, -22),  # no reading: counted, not averaged
        _height_row(20, 0.0, 14, -56),
    ]
    table = analyze.height_table(rows)
    assert [r.real_cm for r in table] == [20, 50]
    row = table[1]
    assert (row.samples, row.valid) == (3, 2)
    assert row.mean_cm == pytest.approx(48.5)
    assert row.error_cm == pytest.approx(-1.5)
    assert (row.min_cm, row.max_cm) == (48, 49)
    assert row.fc_altitude_cm == pytest.approx(-22)


def test_baro_summary_reports_drift_from_first_to_last():
    rows = [
        {"t_s": "0.0", "fc_altitude_cm": "6", "rangefinder_cm": "1"},
        {"t_s": "150.0", "fc_altitude_cm": "80", "rangefinder_cm": "1"},
        {"t_s": "300.0", "fc_altitude_cm": "126", "rangefinder_cm": "1"},
    ]
    summary = analyze.baro_summary(rows)
    assert summary.samples == 3
    assert summary.seconds == pytest.approx(300.0)
    assert summary.drift_cm == 120
    assert (summary.min_cm, summary.max_cm) == (6, 126)
    assert (summary.rangefinder_min_cm, summary.rangefinder_max_cm) == (1, 1)


def _flow(step, x, y, quality=110):
    return {
        "t_s": "0",
        "step": step,
        "msg": "of",
        "quality": str(quality),
        "a": str(x),
        "b": str(y),
    }


def _range(step, mm):
    return {
        "t_s": "0",
        "step": step,
        "msg": "rf",
        "quality": "255",
        "a": str(mm),
        "b": "0",
    }


def test_flow_scale_is_sum_times_height_over_line_length():
    # 1000 mm at 350 mm: sum x = −600 → scale 600 × 350 ÷ 1000 = 210
    rows = [
        _range("", 20),  # before the pass: ignored
        _flow("", 999, 999),
        _range("30cm_pass1", 340),
        _range("30cm_pass1", 350),
        _range("30cm_pass1", 360),
        _flow("30cm_pass1", -300, 20, quality=101),
        _flow("30cm_pass1", -300, -20, quality=120),
    ]
    (p,) = analyze.flow_passes(rows)
    assert p.step == "30cm_pass1"
    assert (p.sum_x, p.sum_y) == (-600, 0)
    assert p.height_mm == 350
    assert p.scale == pytest.approx(210)
    assert p.cross_axis == pytest.approx(0)
    assert (p.quality_min, p.quality_max) == (101, 120)


def test_flow_same_motion_at_double_height_gives_the_same_scale():
    rows = [
        _range("low", 300),
        _flow("low", -700, 70),
        _range("high", 600),
        _flow("high", -350, 35),
    ]
    low, high = analyze.flow_passes(rows)
    assert low.scale == pytest.approx(high.scale) == pytest.approx(210)
    assert low.cross_axis == pytest.approx(0.1)


def test_flow_main_axis_can_be_y():
    rows = [_range("side", 500), _flow("side", 10, 400)]
    (p,) = analyze.flow_passes(rows, line_mm=500)
    assert p.scale == pytest.approx(400)
    assert p.cross_axis == pytest.approx(0.025)


def test_plot_writes_the_three_pngs(tmp_path):
    pytest.importorskip("matplotlib")
    height = analyze.height_table(
        [_height_row(50, 0, 48, -20), _height_row(100, 0, 100, 30)]
    )
    baro_rows = [
        {"t_s": "0", "fc_altitude_cm": "6", "rangefinder_cm": "1"},
        {"t_s": "1", "fc_altitude_cm": "8", "rangefinder_cm": "1"},
    ]
    passes = analyze.flow_passes([_range("p", 350), _flow("p", -600, 0)])
    written = analyze.plot(tmp_path, height, baro_rows, passes)
    assert sorted(p.name for p in written) == [
        "baro_rest.png",
        "flow.png",
        "height.png",
    ]
    for path in written:
        assert path.stat().st_size > 0
