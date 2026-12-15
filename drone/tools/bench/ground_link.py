#!/usr/bin/env python3
"""Bench ground for the gateway firmware (#102): one Protocol Spec v0 session.

Opens a session over TCP (HELLO / HELLO_ACK), streams SETPOINT at 50 Hz over
UDP, and shows STATE, EVENTs and replies as they arrive. Every frame from the
ESP is checked with the same Receiver rules as the ESP's own (sd_protocol).

It is the Sprint 2 fault-injection demo tool: each key below is one fault, and
each must end in the defined safe state (ESP Link State Machine).

    a        ARM_CONTROL_REQUEST with --mask (operator action only, REQ-SAF-023);
             result 4 if the FC has not acked RC for 1 s: stream first
    r        RESUME_REQUEST (500 ms of neutral and 1 s of FC RC acks: n, u, wait 1.5 s)
    n        neutral sticks (SETPOINT mode 0, the default)
    m R      move: mode 1 with roll R (-1000..1000), the rest at 0
    p        play the sim-to-real sequence in mode 1 (#244, run 3): only while
             the ESP is STREAMING (the operator ARMs first with a; p never
             does), logging each send to a new sends_<date>_<time>.csv next to
             --sends-log; n, m, s or a new session stop it
    s        stop UDP: simulated link loss; shows the failsafe time
    u        UDP on again
    g        garbage: bad tag, replayed seq, old seq, bad mode, random bytes
    h        replay the recorded HELLO on a second TCP connection
    c KEY    CONFIG_GET of KEY (hex, e.g. c 40)
    t        drop TCP only (no BYE): the session keeps flying on UDP (ADR-005)
    R        reconnect: new TCP + HELLO, then ARM as the first frame under the
             new keys (operator action), while UDP keeps flowing
    k        kill: close everything without BYE, as a crashed ground node
    b / q    BYE, then quit

PSK (ADR-002): SEAME_PSK, or "psk" in ~/.config/seame-drone/secrets.json, the
same one the gateway is built with. `--gen-psk` creates it there.

Safety: props off on the bench (Safety Rules #1, #13). The radio always wins:
keep a finger on SA. This tool never sends ARM by itself.
"""

from __future__ import annotations

import argparse
import csv
import errno
import json
import os
import pathlib
import secrets
import select
import socket
import struct
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "drone" / "ground" / "src" / "sd_protocol_py"))

from sd_protocol import ground  # noqa: E402
from sd_protocol.frame import (  # noqa: E402
    MsgType,
)
from sd_protocol.messages import (  # noqa: E402
    AGE_MAX,
    AGE_UNKNOWN,
    ARMED_UNKNOWN,
    AckResult,
    ByeReason,
    ConfigKv,
    EspState,
    EventCode,
    FcHealth,
    OverrideActive,
    State,
    decode_config_ack,
    decode_event,
    decode_fc_health,
    decode_state,
    decode_u8_payload,
    encode_config_kv,
    encode_u8_payload,
)
from sd_protocol.receiver import (  # noqa: E402
    is_accepted,
)
from sd_protocol.setpoint import Setpoint, encode_setpoint  # noqa: E402

CONFIG_DIR = pathlib.Path.home() / ".config" / "seame-drone"
SECRETS = CONFIG_DIR / "secrets.json"

# The ground protocol (handshake, the 100 ms HELLO_ACK bound of REQ-SAF-024,
# frames stamped from CLOCK_MONOTONIC_RAW, receive checks) is
# sd_protocol.ground, shared with flight_interface (ADR-025 D4, #229). This
# tool keeps only what is bench-only.
now_us = ground.raw_now_us  # t_send_us clock (Protocol Spec §1)
HELLO_ACK_MAX_US = ground.HELLO_ACK_MAX_US
HELLO_TRIES = 3
TcpReader = ground.TcpReader


def read_secrets(path: pathlib.Path) -> dict:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} is not valid JSON: {e}") from None


def load_psk(path: pathlib.Path = SECRETS) -> bytes:
    """SEAME_PSK, else "psk" in secrets.json (sd_protocol.ground.load_psk),
    or exit with a hint. A secrets.json that isn't valid JSON is named as such
    (sd_protocol.ground ignores it, and "--gen-psk" would fail on it too)."""
    if not os.environ.get("SEAME_PSK"):
        read_secrets(path)  # exits with "<path> is not valid JSON: ..."
    try:
        return ground.load_psk(path=path)
    except ValueError:
        raise SystemExit(
            "No valid PSK: set SEAME_PSK or run `ground_link.py --gen-psk` (64 hex characters)."
        ) from None


def gen_psk(path: pathlib.Path = SECRETS) -> str:
    """Adds a new PSK to secrets.json, never replacing one. The file keeps the
    Wi-Fi and OTA secrets too, so it is rewritten atomically, mode 600."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    data = read_secrets(path)
    if data.get("psk"):
        raise SystemExit(f"{path} already has a PSK; delete it first to replace it.")
    data["psk"] = secrets.token_hex(32)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)
    return data["psk"]


def describe_event(code: int) -> str:
    try:
        return EventCode(code).name
    except ValueError:
        return f"0x{code:04x}"


class GroundLink(ground.GroundSession):
    """One ground session for the bench, without sockets (testable). The
    protocol is sd_protocol.ground.GroundSession (ADR-025 D4, #229); this adds
    the bench-only parts: the methods without `now`, a new nonce for a retry,
    the garbage and replay frames, and readable descriptions."""

    def __init__(self, psk: bytes, nonce: bytes | None = None) -> None:
        # The clock is looked up on every call, so a test can replace now_us.
        super().__init__(psk, nonce, clock_us=lambda: now_us())
        self.last_setpoint: bytes = b""
        self.last_header = None  # header of the last accepted UDP frame

    # GroundSession takes the caller's `now` (seconds) for its own logs; the
    # stamp comes from the clock above, so the bench passes 0.
    def hello(self) -> bytes:
        return super().hello(0.0)

    def new_nonce(self) -> None:
        """For a new handshake: a nonce never repeats (spec §1)."""
        self.nonce = secrets.token_bytes(len(self.nonce))

    # Overrides keep GroundSession's own calls working: arm(), resume_request()
    # and bye() call self.tcp(type, payload, now), neutral() calls setpoint().
    def tcp(self, msg_type: int, payload: bytes = b"", now: float = 0.0) -> bytes:
        return super().tcp(msg_type, payload, now)

    def neutral(self, now: float = 0.0) -> bytes:
        return self.setpoint(0)

    def arm(self, mask: int) -> bytes:
        return super().arm(mask, 0.0)

    def setpoint(
        self, mode: int, roll: int = 0, pitch: int = 0, yaw: int = 0, throttle: int = 0
    ) -> bytes:
        self.last_setpoint = super().setpoint(
            0.0, mode=mode, roll=roll, pitch=pitch, yaw_rate=yaw, throttle=throttle
        )
        return self.last_setpoint

    def garbage(self) -> list[tuple[str, bytes]]:
        """Frames the ESP must drop and count, none of which may reset T_loss."""
        out = []
        neutral = encode_setpoint(Setpoint(0, 0, 0, 0, 0))
        # A new seq with a broken tag. Never stored as last_setpoint: the
        # replay below must only ever repeat a frame that was really sent
        # (BrunoBMFT, review of #174: a second `g` sent a valid frame).
        self.seq_udp += 1
        good = self.seal(MsgType.SETPOINT, neutral, self.seq_udp, 0.0)
        out.append(("bad tag", good[:-1] + bytes([good[-1] ^ 1])))
        if self.last_setpoint:  # sent by the stream, already accepted
            out.append(("replay (duplicate seq)", self.last_setpoint))
        old = self.seal(MsgType.SETPOINT, neutral, 1, 0.0)
        out.append(("old seq", old))
        bad_mode = bytearray(encode_setpoint(Setpoint(0, 0, 0, 0, 0)))
        bad_mode[0] = 7
        self.seq_udp += 1
        out.append(
            (
                "bad mode",
                self.seal(MsgType.SETPOINT, bytes(bad_mode), self.seq_udp, 0.0),
            )
        )
        out.append(("random bytes", secrets.token_bytes(38)))
        return out

    def describe_tcp(self, frame: bytes) -> str:
        result, f = self.rx_tcp.receive(frame)
        if not is_accepted(result) or f is None:
            return f"rejected TCP frame: {result.name}"
        t = f.header.type
        if t == MsgType.EVENT:
            e = decode_event(f.payload)
            return f"EVENT {describe_event(e.code)}" if e else "EVENT (bad payload)"
        if t in (MsgType.ARM_CONTROL_ACK, MsgType.RESUME_ACK, MsgType.BYE):
            v = decode_u8_payload(f.payload)
            codes = ByeReason if t == MsgType.BYE else AckResult
            try:
                return f"{MsgType(t).name} {v} {codes(v).name}"
            except ValueError:
                return f"{MsgType(t).name} {v}"
        if t == MsgType.CONFIG_ACK:
            a = decode_config_ack(f.payload)
            return (
                f"CONFIG_ACK key 0x{a.key:02x} result {a.result} value {a.value}"
                if a
                else "CONFIG_ACK (bad payload)"
            )
        return f"{MsgType(t).name}"

    def telemetry(self, frame: bytes):
        """A UDP frame from the ESP: a State, an FcHealth (spec v1.4), or None."""
        result, f = self.rx_udp.receive(frame)
        if not is_accepted(result) or f is None:
            return None
        self.last_header = f.header  # seq and the ESP's t_send_us, for --state-csv
        if f.header.type == MsgType.STATE:
            return decode_state(f.payload)
        if f.header.type == MsgType.FC_HEALTH:
            return decode_fc_health(f.payload)
        return None

    def state(self, frame: bytes):
        st = self.telemetry(frame)
        return st if isinstance(st, State) else None


def health_line(h) -> str:
    """FC_HEALTH (spec v1.4, #179) in one line."""

    def age(ms: int) -> str:
        return "?" if ms == AGE_UNKNOWN else (">65s" if ms >= AGE_MAX else f"{ms}ms")

    armed = "?" if h.armed == ARMED_UNKNOWN else str(h.armed)
    # Flags come from the same fresh status as `armed`: unknown together, and
    # never shown as 0 ("nothing blocks arming") when unknown (#183 review).
    flags = "?" if h.armed == ARMED_UNKNOWN else f"0x{h.arming_disable_flags:08x}"
    errors = (
        h.bad_checksum + h.too_long + h.error_replies + h.unexpected
    )  # not timeouts
    return (
        f"fc={'alive' if h.fc_alive else 'LOST'} armed={armed} "
        f"flags={flags} age status={age(h.status_age_ms)} "
        f"attitude={age(h.attitude_age_ms)} analog={age(h.analog_age_ms)} "
        f"reply={age(h.reply_age_ms)} "
        f"req={h.requests} rep={h.replies} timeouts={h.timeouts} errors={errors} "
        f"rc_sent={h.rc_sent} rc_replaced={h.rc_replaced}"
    )


def override_name(value: int) -> str:
    """STATE.override_active (spec §3.1, #176): ON only for 1."""
    try:
        return OverrideActive(value).name
    except ValueError:
        return f"?{value}"


def state_line(st) -> str:
    try:
        name = EspState(st.esp_state).name
    except ValueError:
        name = str(st.esp_state)
    return (
        f"state={name} override={override_name(st.override_active)} "
        f"last_ctrl_seq={st.last_ctrl_seq} rx_rejected={st.rx_rejected} "
        f"msp_errors={st.msp_errors} roll={st.roll / 10:.1f} pitch={st.pitch / 10:.1f} "
        f"vbat={st.vbat / 100:.2f}V"
    )


def log(t0: float, text: str) -> None:
    print(f"[{time.monotonic() - t0:8.3f}] {text}", flush=True)


def take_ack(link: GroundLink, frames: list[bytes]) -> list[bytes] | None:
    """Finds the HELLO_ACK among `frames`. Returns the frames after it (they
    came in the same TCP read, e.g. an EVENT), or None if there is none."""
    for i, frame in enumerate(frames):
        if link.take_ack(frame):
            return frames[i + 1 :]
    return None


STATE_STALE_S = 1.0  # no STATE for this long: say so, never reprint old values
RECONNECT_AFTER_S = 3.0  # no STATE for this long: the session is gone, open a new one
RECONNECT_EVERY_S = 2.0


def needs_new_session(stale_s: float, tcp_open: bool, esp_state: int | None) -> bool:
    """When the tool must open a new session (bench test ESP-S2-08):
    - no STATE for RECONNECT_AFTER_S: the session is gone or unreachable;
    - no TCP while the drone is not STREAMING: ARM and RESUME need TCP, so
      nothing could leave LINK_FAILSAFE or SESSION_IDLE (State Machine §1.1).
    In STREAMING without TCP the session keeps flying on UDP (ADR-005)."""
    if stale_s > RECONNECT_AFTER_S:
        return True
    return not tcp_open and esp_state is not None and esp_state != EspState.STREAMING


def _connect_nonblocking(addr: tuple[str, int]) -> socket.socket:
    """A TCP socket whose connect is under way (it never waits for it)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setblocking(False)
    err = sock.connect_ex(addr)
    if err not in (0, errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY):
        sock.close()
        raise OSError(err, os.strerror(err))
    return sock


class Handshake:
    """Opens a session without blocking its caller (#205 review): poll() it
    from the main loop, so SETPOINTs keep going out on the current session
    while a new one opens (a blocked loop puts the gap past T_loss).

    One attempt: non-blocking TCP connect, HELLO, then the HELLO_ACK within
    `timeout`. A HELLO_ACK more than HELLO_ACK_MAX_US after the HELLO
    (REQ-SAF-024) is dropped, and a new attempt with a new nonce starts 0.5 s
    later (the ESP takes one HELLO per 500 ms), at most HELLO_TRIES attempts.
    When `done`: `result` is (tcp, reader, frames after the HELLO_ACK), or
    None with the reason in `why`.
    """

    def __init__(
        self, addr, link: GroundLink, timeout: float, t0: float, open_socket=None
    ):
        self.addr = addr
        self.link = link
        self.timeout = timeout
        self.t0 = t0
        self._open_socket = open_socket or _connect_nonblocking
        self.tries = 0
        self.next_try = 0.0
        self.tcp = None
        self.connected = False
        self.reader = None
        self.hello = None
        self.deadline = 0.0
        self.late_before = 0
        self.done = False
        self.result = None
        self.why = ""

    def poll(self, now: float) -> None:
        if self.done:
            return
        if self.tcp is None:
            if now >= self.next_try:
                self._start(now)
            return
        if not self.connected:
            self._check_connected()
        if self.connected and not self.done:
            self._read_ack(now)
        if not self.done and self.tcp is not None and now > self.deadline:
            # Reported as a missing HELLO_ACK even after late ones, so a dead
            # drone never reads as a REQ-SAF-024 problem (#205 review).
            self._fail("no HELLO_ACK: wrong PSK, or not the gateway firmware?")

    def _fail(self, why: str) -> None:
        if self.tcp is not None:
            self.tcp.close()
            self.tcp = None
        self.done = True
        self.why = why

    def _start(self, now: float) -> None:
        self.tries += 1
        if self.tries > 1:
            self.link.new_nonce()  # a nonce never repeats (spec §1)
        try:
            self.tcp = self._open_socket(self.addr)
        except OSError as e:
            self._fail(f"cannot open a session with {self.addr[0]}:{self.addr[1]}: {e}")
            return
        self.connected = False
        self.deadline = now + self.timeout

    def _check_connected(self) -> None:
        _, writable, _ = select.select([], [self.tcp], [], 0)
        if not writable:
            return
        err = self.tcp.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if err:
            self._fail(
                f"cannot open a session with {self.addr[0]}:{self.addr[1]}: {os.strerror(err)}"
            )
            return
        self.tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.hello = self.link.hello()
        self.late_before = self.link.late_acks
        try:
            self.tcp.sendall(self.hello)
        except OSError as e:
            self._fail(f"HELLO not sent: {e}")
            return
        self.reader = TcpReader()
        self.connected = True

    def _read_ack(self, now: float) -> None:
        try:
            data = self.tcp.recv(512)
        except BlockingIOError:
            return
        except OSError as e:
            self._fail(f"TCP error before HELLO_ACK: {e}")
            return
        if not data:
            self._fail("the ESP closed the connection before HELLO_ACK")
            return
        try:
            rest = take_ack(self.link, self.reader.feed(data))
        except ValueError as e:
            self._fail(f"bad frame before HELLO_ACK: {e}")
            return
        if rest is not None:
            self.link.recorded_hello = self.hello
            log(
                self.t0,
                f"session 0x{self.link.session_id:08x} open, firmware '{self.link.fw_version}'",
            )
            self.done = True
            self.result = (self.tcp, self.reader, rest)
            return
        if self.link.late_acks > self.late_before:
            self.tcp.close()
            self.tcp = None
            why = f"HELLO_ACK came more than {HELLO_ACK_MAX_US // 1000} ms after HELLO (REQ-SAF-024)"
            if self.tries >= HELLO_TRIES:
                self._fail(f"{why}, {self.tries} times")
                return
            log(self.t0, why + ": new handshake in 0.5 s")
            self.next_try = now + 0.5


def connect(args, link: GroundLink, t0: float, fatal: bool = True, timeout: float = 3):
    """Opens a session and waits for it: only at start-up, when no SETPOINT is
    going out yet. Returns (tcp, reader, frames that came after HELLO_ACK); on
    failure it exits, or returns None when `fatal` is False. While streaming,
    use a Handshake polled from the loop instead."""
    hs = Handshake((args.host, args.port), link, timeout, t0)
    while not hs.done:
        hs.poll(time.monotonic())
        time.sleep(0.005)
    if hs.result is None:
        if fatal:
            raise SystemExit(hs.why)
        return None
    return hs.result


def parse_roll(words: list[str]) -> int:
    """`m R`: roll -1000..1000, 300 when R is left out."""
    roll = int(words[1]) if len(words) > 1 else 300
    if not -1000 <= roll <= 1000:
        raise ValueError("roll must be -1000..1000")
    return roll


def parse_key(words: list[str]) -> int:
    """`c KEY`: one configuration key in hex, 00..ff."""
    if len(words) < 2:
        raise ValueError("c needs a key in hex, e.g. c 40")
    key = int(words[1], 16)
    if not 0 <= key <= 0xFF:
        raise ValueError("the key is one byte, 00..ff")
    return key


class Stdin:
    """Lines from stdin without blocking; works for a terminal and a pipe."""

    def __init__(self) -> None:
        self.fd = sys.stdin.fileno()
        self.buf = b""
        self.open = True

    def lines(self) -> list[str]:
        data = os.read(self.fd, 4096)
        if not data:
            self.open = False  # the pipe ended: stop watching it
        self.buf += data
        *done, self.buf = self.buf.split(b"\n")
        return [line.decode(errors="replace") for line in done]


def open_sequence(path):
    """The sim-to-real player and its sends log (#244). Imported here, so the
    tool runs without drone/tools/sim2real when `p` is never used."""
    sys.path.insert(0, str(REPO / "drone" / "tools" / "sim2real"))
    import player as sim2real_player

    return sim2real_player.SequencePlayer(), sim2real_player.SendsLog(path)


def sends_log_path(base, when: float) -> pathlib.Path:
    """A new sends log for each `p`, next to --sends-log, so a run never
    overwrites the last one, also on another day (#265 review). Example:
    sends.csv on 2026-12-04 at 14:30:02 -> sends_2026-12-04_143002.csv."""
    base = pathlib.Path(base)
    stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(when))
    return base.with_name(f"{base.stem}_{stamp}{base.suffix}")


def streaming_now(state, age_s: float) -> bool:
    """`p` may start: the last STATE says STREAMING and is fresh (younger
    than STATE_STALE_S), not an old one from before a silence (#265 review)."""
    if state is None or age_s >= STATE_STALE_S:
        return False
    return state.esp_state == EspState.STREAMING


class Sticks:
    """What the SETPOINT stream sends: neutral (`n`), `m R` (mode 1, roll R),
    or the sim-to-real sequence (`p`). Every way back to neutral, and `m`,
    also stops the sequence, so nothing of it is sent after a log line that
    says the sticks are neutral (#265 review)."""

    def __init__(self, opener=open_sequence):
        self.mode = 0
        self.roll = 0
        self.player = None
        self.sends_log = None
        self.sends_path = None
        self._opener = opener

    @property
    def playing(self) -> bool:
        return self.player is not None and self.player.playing

    def stop_sequence(self) -> None:
        if self.player is not None:
            self.player.stop()
        if self.sends_log is not None:
            self.sends_log.close()
            self.sends_log = None

    def neutral(self) -> None:
        self.stop_sequence()
        self.mode = 0
        self.roll = 0

    def move(self, roll: int) -> None:
        self.stop_sequence()
        self.mode = 1
        self.roll = roll

    def play(self, now: float, streaming: bool, base_path) -> str:
        """Starts the sequence, or says why not. Refused unless the ESP is
        STREAMING (sends it would not forward show up as "never reached the
        FC"), and while it already plays."""
        if not streaming:
            return "p refused: the ESP is not STREAMING (ARM first with a)"
        if self.playing:
            return "p refused: the sequence is already playing (n stops it)"
        # Start from neutral: an `m` move from before must never come back
        # when the sequence is stopped (e.g. `R` during it, #265 review)
        self.neutral()
        self.sends_path = sends_log_path(base_path, time.time())
        self.player, self.sends_log = self._opener(self.sends_path)
        self.player.start(now)
        return (
            f"playing the sim-to-real sequence ({len(self.player.steps)} steps), "
            f"sends logged to {self.sends_path}"
        )

    def on_new_session(self, arm_it: bool) -> str | None:
        """A new session never carries on with the sequence. Without `R`
        (the operator's ARM on the new session) the sticks go neutral too;
        with `R` an `m` move is kept, as before #244. Returns the line to log."""
        self.stop_sequence()
        if arm_it:
            return None
        self.neutral()
        return "new session: sticks neutral; type a to ARM again"

    def on_state(self, esp_state) -> str | None:
        """A STATE arrived. Leaving STREAMING (link failsafe, E-stop, a new
        session) stops the sequence: the ESP would drop its frames anyway
        (#265 review). Returns the line to log."""
        if self.playing and esp_state != EspState.STREAMING:
            self.neutral()
            return "sequence stopped: the ESP left STREAMING; sticks neutral"
        return None

    def next_frame(self, now: float):
        """(mode, roll, pitch, yaw, step, message) to send now. `step` is the
        sequence step being sent (to log), or None; `message` says when the
        sequence just ended."""
        if self.playing:
            step = self.player.current(now)
            if step is not None:
                return 1, step.roll, step.pitch, step.yaw_rate, step, None
            path = self.sends_path
            self.neutral()
            return 0, 0, 0, 0, None, f"sequence done, sticks neutral; sends in {path}"
        return self.mode, self.roll, 0, 0, None, None

    def log_send(self, now: float, step) -> None:
        if step is not None and self.sends_log is not None:
            self.sends_log.write(now, step)


STATE_CSV_FIELDS = (
    "ground_time_s",
    "type",
    "esp_seq",
    "esp_t_send_us",
    "esp_state",
    "roll_deg",
    "pitch_deg",
    "heading_deg",
    "vbat_v",
)


def state_row(ground_time_s: float, header, msg) -> dict:
    """One --state-csv row (#305): when the frame was read on this PC
    (monotonic s), the ESP's seq and send time, and for a STATE the attitude
    it carried. FC_HEALTH rows leave the STATE columns empty: they are logged
    only because STATE and FC_HEALTH share the ESP's UDP seq counter, so a
    lost frame shows as a gap in seq across all rows."""
    row = {
        "ground_time_s": f"{ground_time_s:.6f}",
        "type": "STATE",
        "esp_seq": header.seq,
        "esp_t_send_us": header.t_send_us,
    }
    if isinstance(msg, State):
        row["esp_state"] = int(msg.esp_state)
        row["roll_deg"] = msg.roll / 10
        row["pitch_deg"] = msg.pitch / 10
        row["heading_deg"] = msg.heading
        row["vbat_v"] = msg.vbat / 100
    else:
        row["type"] = "FC_HEALTH"
    return row


class StateLog:
    """--state-csv: every accepted STATE and FC_HEALTH, one row each (#305,
    vault: FC Data Bench Read step B). An existing file is overwritten. The file is line-buffered, so a quit or a crash keeps
    every row written so far. A bare file name goes into results/."""

    def __init__(self, path) -> None:
        out = pathlib.Path(path)
        if not out.is_absolute() and out.parent == pathlib.Path("."):
            out = REPO / "results" / out
        out.parent.mkdir(parents=True, exist_ok=True)
        self.path = out
        self._fh = out.open("w", newline="", buffering=1)
        self._writer = csv.DictWriter(self._fh, fieldnames=STATE_CSV_FIELDS)
        self._writer.writeheader()

    def write(self, ground_time_s: float, header, msg) -> None:
        self._writer.writerow(state_row(ground_time_s, header, msg))

    def close(self) -> None:
        self._fh.close()


def run(args) -> None:
    link = GroundLink(load_psk())
    t0 = time.monotonic()
    tcp, reader, early = connect(args, link, t0)
    for frame in early:  # sent right after HELLO_ACK, e.g. EVENT 0x0104
        log(t0, link.describe_tcp(frame))
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setblocking(False)
    dest = (args.host, args.port)
    stdin = Stdin()
    sticks = Sticks()
    state_log = None
    if args.state_csv:
        state_log = StateLog(args.state_csv)
        log(t0, f"logging every STATE to {state_log.path}")
    udp_on = True
    last_sent = None  # time of the last SETPOINT sent
    stopped_at = None  # the last SETPOINT before `s`
    next_sp = time.monotonic()
    next_print = 0.0
    last_state = None
    last_health, last_health_t = None, 0.0  # FC_HEALTH (spec v1.4, #179)
    last_state_t = time.monotonic()  # grace period right after the handshake
    udp_error = ""  # logged once per change, not 50 times a second
    next_reconnect = 0.0
    unreachable_logged = False
    # A new session being opened while the loop keeps streaming (#205 review),
    # and whether the operator's `R` asked for ARM on it.
    pending, pending_arm = None, False
    replay, replay_reader = None, TcpReader()
    # The demo sentence and the key list (paragraphs 2 and 3 of the docstring)
    print("\n\n".join(__doc__.split("\n\n")[2:4]), flush=True)

    def send_tcp(frame: bytes, what: str) -> None:
        if tcp is None:
            log(
                t0, f"not sent ({what}): no TCP; the session runs on UDP only (ADR-005)"
            )
            return
        try:
            tcp.sendall(frame)
            log(t0, f"sent {what}")
        except OSError as e:
            log(t0, f"TCP send failed ({what}): {e}")

    while True:
        now = time.monotonic()
        if udp_on and now >= next_sp:
            mode, roll, pitch, yaw, step, done = sticks.next_frame(now)
            if done:
                log(t0, done)
            try:
                frame = link.setpoint(mode, roll=roll, pitch=pitch, yaw=yaw)
                udp.sendto(frame, dest)
                last_sent = now
                sticks.log_send(now, step)
                if udp_error:
                    log(t0, "UDP sending again")
                    udp_error = ""
            except OSError as e:
                if str(e) != udp_error:
                    log(t0, f"UDP send failed: {e} (the drone sees a link loss)")
                    udp_error = str(e)
            next_sp += 1 / args.rate
            if next_sp < now:
                next_sp = now + 1 / args.rate
        socks = [udp] + [x for x in (tcp, replay) if x is not None]
        if stdin.open:
            socks.append(stdin.fd)
        wait = 0.02 if not udp_on else max(0.0, min(next_sp - time.monotonic(), 0.02))
        ready, _, _ = select.select(socks, [], [], wait)
        if udp in ready:
            try:
                while True:
                    st = link.telemetry(udp.recv(512))
                    if state_log is not None and st is not None:
                        state_log.write(time.monotonic(), link.last_header, st)
                    if isinstance(st, FcHealth):
                        last_health, last_health_t = st, time.monotonic()
                        continue
                    if st is not None:
                        if time.monotonic() - last_state_t > STATE_STALE_S and tcp:
                            # Back after an outage: is TCP still alive? A dead
                            # connection answers this with a reset.
                            send_tcp(
                                link.tcp(
                                    MsgType.CONFIG_GET, encode_config_kv(ConfigKv(1, 0))
                                ),
                                "CONFIG_GET 0x01 (checking TCP after the outage)",
                            )
                        last_state = st
                        last_state_t = time.monotonic()
                        stopped = sticks.on_state(st.esp_state)
                        if stopped:
                            log(t0, stopped)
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
                log(t0, f"TCP error: {e}")
            if data == b"":
                # ADR-005: a TCP drop does not end the session; UDP goes on.
                log(t0, "TCP closed: the session continues on UDP only (ADR-005)")
                tcp.close()
                tcp = None
            for frame in frames:
                text = link.describe_tcp(frame)
                if stopped_at is not None and "LINK_FAILSAFE_ENTERED" in text:
                    ms = (time.monotonic() - stopped_at) * 1000
                    text += f"  ({ms:.0f} ms after the last SETPOINT)"
                    stopped_at = None
                log(t0, text)
        if replay is not None and replay in ready:
            try:
                data = replay.recv(512)
            except OSError:
                data = b""
            if data:
                for frame in replay_reader.feed(data):
                    if frame[3] == MsgType.HELLO_ACK:
                        log(
                            t0,
                            "replay got a HELLO_ACK: a pending session nobody can confirm (expected)",
                        )
            else:
                log(t0, "replay connection closed by the ESP")
                replay.close()
                replay = None
        if now >= next_print:
            age = now - last_state_t
            if last_state is not None and age < STATE_STALE_S:
                log(t0, state_line(last_state))
                if last_health is not None:
                    if now - last_health_t < STATE_STALE_S:
                        log(t0, "  " + health_line(last_health))
                    else:  # never show an old fc=alive as current
                        log(t0, f"  no FC_HEALTH for {now - last_health_t:.1f} s")
            elif udp_on and age >= STATE_STALE_S:  # not before the first STATE
                log(t0, f"no STATE for {age:.1f} s: link down or session ended")
            next_print = now + args.print_every
        # The session is gone (for example the Wi-Fi dropped and the ESP ended
        # it): open a new one. Sticks go back to neutral, and ARM stays the
        # operator's action (REQ-SAF-023). Not during `s`, which is on purpose.
        esp_state = last_state.esp_state if last_state is not None else None
        if (
            pending is None
            and udp_on
            and needs_new_session(now - last_state_t, tcp is not None, esp_state)
            and now >= next_reconnect
        ):
            next_reconnect = now + RECONNECT_EVERY_S
            pending = Handshake(dest, GroundLink(link.psk), 1.0, t0)
            pending_arm = False
        if pending is not None:
            pending.poll(time.monotonic())
        if pending is not None and pending.done:
            fresh, opened = pending.link, pending.result
            arm_it = pending_arm
            why = pending.why
            pending = None
            if opened is None and arm_it:
                log(t0, f"reconnect failed: {why}")
            elif opened is None and not unreachable_logged:
                log(
                    t0,
                    f"opening a new session: {why}; retrying every 2 s",
                )
                unreachable_logged = True
            elif opened is not None:
                unreachable_logged = False
                new_tcp, new_reader, early = opened
                for frame in early:
                    log(t0, fresh.describe_tcp(frame))
                if arm_it:
                    # `R`: the first frame under the new keys confirms the
                    # switch (ADR-005 entry); the operator asked for ARM.
                    new_tcp.sendall(fresh.arm(args.mask))
                    log(
                        t0,
                        f"sent ARM_CONTROL_REQUEST mask {args.mask} on the new session",
                    )
                if tcp is not None:
                    tcp.close()
                link, tcp, reader = fresh, new_tcp, new_reader
                last_state = None  # never show the old session's STATE
                last_health = None
                last_state_t = time.monotonic()
                said = sticks.on_new_session(arm_it)
                if said:
                    stopped_at = None
                    log(t0, said)
        if stdin.open and stdin.fd in ready:
            for line in stdin.lines():
                try:
                    words = line.split()
                    if not words:
                        continue
                    cmd = words[0]
                    if cmd == "a":
                        send_tcp(
                            link.arm(args.mask), f"ARM_CONTROL_REQUEST mask {args.mask}"
                        )
                    elif cmd == "r":
                        send_tcp(link.tcp(MsgType.RESUME_REQUEST), "RESUME_REQUEST")
                    elif cmd == "n":
                        sticks.neutral()
                        log(t0, "neutral sticks")
                    elif cmd == "m":
                        roll = parse_roll(words)
                        sticks.move(roll)
                        log(t0, f"mode 1, roll {roll}")
                    elif cmd == "p":
                        streaming = streaming_now(
                            last_state, time.monotonic() - last_state_t
                        )
                        log(
                            t0, sticks.play(time.monotonic(), streaming, args.sends_log)
                        )
                    elif cmd == "s":
                        # The link loss also ends the sequence: after `u` the
                        # sticks are neutral, as RESUME needs (#265 review)
                        sticks.neutral()
                        udp_on = False
                        stopped_at = last_sent
                        log(t0, "UDP stopped (link loss)")
                    elif cmd == "u":
                        udp_on = True
                        stopped_at = None
                        next_sp = time.monotonic()
                        log(t0, "UDP on")
                    elif cmd == "g":
                        for name, frame in link.garbage():
                            try:
                                udp.sendto(frame, dest)
                                log(t0, f"sent garbage: {name}")
                            except OSError as e:  # Wi-Fi down: never end the tool
                                log(t0, f"garbage not sent ({name}): {e}")
                    elif cmd == "h":
                        if replay is not None:
                            replay.close()
                        try:
                            replay = socket.create_connection(
                                (args.host, args.port), timeout=3
                            )
                            replay.sendall(link.recorded_hello)
                            replay.setblocking(False)
                            replay_reader = TcpReader()
                            log(
                                t0, "replayed the recorded HELLO on a second connection"
                            )
                        except OSError as e:
                            replay = None
                            log(t0, f"replay connection refused: {e}")
                    elif cmd == "c":
                        key = parse_key(words)
                        frame = link.tcp(
                            MsgType.CONFIG_GET, encode_config_kv(ConfigKv(key, 0))
                        )
                        send_tcp(frame, f"CONFIG_GET 0x{key:02x}")
                    elif cmd == "t":
                        if tcp is not None:
                            tcp.close()
                            tcp = None
                        log(
                            t0,
                            "TCP dropped (no BYE): the session keeps going on UDP (ADR-005)",
                        )
                    elif cmd == "R":
                        # Opened by the loop (pending), so SETPOINTs keep going
                        # out on this session meanwhile (#205 review).
                        if pending is not None:
                            log(t0, "a new session is already being opened")
                        else:
                            pending = Handshake(dest, GroundLink(link.psk), 1.0, t0)
                            pending_arm = True
                    elif cmd == "k":
                        log(t0, "killed: sockets closed without BYE")
                        os._exit(0)
                    elif cmd in ("b", "q"):
                        send_tcp(link.tcp(MsgType.BYE, encode_u8_payload(0)), "BYE")
                        return
                    else:
                        log(t0, f"unknown command {cmd!r}")
                except (ValueError, struct.error) as e:
                    # A typo must never end the tool: the ESP would see a link loss.
                    log(t0, f"bad command {line.strip()!r}: {e}")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--host", default="192.168.4.1")
    p.add_argument("--port", type=int, default=5759)
    p.add_argument(
        "--rate", type=float, default=50.0, help="SETPOINT rate in Hz (spec: 50)"
    )
    p.add_argument(
        "--mask", type=int, default=8, help="override mask sent with ARM (ADR-010)"
    )
    p.add_argument(
        "--print-every", type=float, default=0.5, help="STATE print period in s"
    )
    p.add_argument(
        "--sends-log",
        default="sends.csv",
        help="base name of `p`'s sends logs: each `p` writes a new sends_<time>.csv (#244)",
    )
    p.add_argument(
        "--state-csv",
        help="log every STATE and FC_HEALTH (read time, ESP seq and t_send_us, "
        "attitude) to this CSV; a bare name goes into results/ (#305)",
    )
    p.add_argument(
        "--gen-psk", action="store_true", help="create a PSK in secrets.json and exit"
    )
    args = p.parse_args()
    if args.gen_psk:
        gen_psk()
        print(
            f"PSK stored in {SECRETS}. Rebuild and flash the gateway (env esp_ota) with it."
        )
        return
    run(args)


if __name__ == "__main__":
    main()
