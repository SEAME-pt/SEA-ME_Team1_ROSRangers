"""Unit tests of drone/firmware/esp8266/secrets.py: which secrets the
PlatformIO pre-build script refuses and what it hands the compiler. A fake
SCons env stands in for PlatformIO. No ESP, no PlatformIO."""

import json
import pathlib
import runpy
import sys

import pytest

FW_DIR = pathlib.Path(__file__).resolve().parents[3] / "drone" / "firmware" / "esp8266"
SCRIPT = str(FW_DIR / "secrets.py")
PSK = "ab" * 32


class Refused(Exception):
    pass


class FakeEnv:
    def __init__(self, options):
        self.options = options
        self.defines = []
        self.upload_flags = []

    def subst(self, text):
        assert text == "$PROJECT_DIR"
        return str(FW_DIR)

    def Exit(self, message):  # noqa: N802 (SCons name)
        raise Refused(message)

    def StringifyMacro(self, value):  # noqa: N802
        return f'"{value}"'

    def Append(self, CPPDEFINES=(), UPLOAD_FLAGS=()):  # noqa: N803
        self.defines.extend(CPPDEFINES)
        self.upload_flags.extend(UPLOAD_FLAGS)

    def GetProjectOption(self, name, default):  # noqa: N802
        return self.options.get(name, default)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run secrets.py with a config folder in tmp_path and no SEAME_* env."""
    monkeypatch.setenv("HOME", str(tmp_path))
    # secrets.py puts the firmware folder first on sys.path, where its own
    # secrets.py would shadow the stdlib module: undo that after each test.
    monkeypatch.setattr(sys, "path", list(sys.path))
    for name in (
        "SEAME_AP_SSID",
        "SEAME_AP_PASS",
        "SEAME_OTA_PASS",
        "SEAME_PSK",
        "SEAME_AP_CHANNEL",
    ):
        monkeypatch.delenv(name, raising=False)
    config = tmp_path / ".config" / "seame-drone"
    config.mkdir(parents=True)

    def _run(bridge=None, secrets=None, options=None):
        if bridge is not None:
            (config / "bridge.json").write_text(json.dumps(bridge))
        if secrets is not None:
            (config / "secrets.json").write_text(json.dumps(secrets))
        env = FakeEnv(options or {})
        runpy.run_path(SCRIPT, init_globals={"Import": lambda name: None, "env": env})
        return env

    return _run


PROFILE = {"scenario": "production", "ssid": "drone-ap", "channel": 6}
SECRETS = {"wifi:drone-ap": "wifi-pass-1", "ota": "ota-pass-22"}


def test_good_secrets_become_defines(run):
    env = run(PROFILE, dict(SECRETS, psk=PSK.upper()))
    defines = dict(env.defines)
    assert defines["AP_SSID"] == '"drone-ap"'
    assert defines["AP_PASS"] == '"wifi-pass-1"'
    assert defines["OTA_PASS"] == '"ota-pass-22"'
    assert defines["SD_PSK_HEX"] == f'"{PSK}"'  # lower-cased
    assert defines["AP_CHANNEL"] == 6
    assert env.upload_flags == []  # USB env: no OTA password on the command line


def test_the_test_scenario_is_refused(run):
    with pytest.raises(Refused, match="TEST scenario"):
        run(dict(PROFILE, scenario="test"), SECRETS)


def test_no_ssid_is_refused(run):
    with pytest.raises(Refused, match="AP_SSID missing"):
        run(None, SECRETS)


def test_a_short_password_is_refused(run, monkeypatch):
    monkeypatch.setenv("SEAME_OTA_PASS", "short")
    with pytest.raises(Refused, match="OTA_PASS missing or shorter"):
        run(PROFILE, SECRETS)


def test_the_same_wifi_and_ota_password_is_refused(run):
    # ADR-024 D3: the Wi-Fi password alone must not be enough to flash.
    with pytest.raises(Refused, match="must differ"):
        run(PROFILE, dict(SECRETS, ota="wifi-pass-1"))


@pytest.mark.parametrize("psk", ["ab" * 31, "zz" * 32])
def test_a_bad_psk_is_refused(run, psk):
    with pytest.raises(Refused, match="64 hex"):
        run(PROFILE, dict(SECRETS, psk=psk))


@pytest.mark.parametrize("channel", ["0", "12", "13"])
def test_a_channel_outside_1_to_11_is_refused(run, monkeypatch, channel):
    # #194: the 80 MHz flash harmonic at 2480 MHz sits inside channel 13.
    monkeypatch.setenv("SEAME_AP_CHANNEL", channel)
    with pytest.raises(Refused, match="outside 1-11"):
        run(PROFILE, SECRETS)


def test_an_ota_env_gets_the_ota_password_and_runs_the_guard(run):
    good = {
        "upload_protocol": "espota",
        "board_build.f_flash": "80000000L",
        "platform": "espressif8266@4.2.1",
        "board": "esp12e",
    }
    env = run(PROFILE, SECRETS, good)
    assert env.upload_flags == ["--auth=ota-pass-22"]

    with pytest.raises(Refused, match="bootloader sector"):
        run(PROFILE, SECRETS, dict(good, **{"board_build.f_flash": "40000000L"}))
