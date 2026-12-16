// Gateway firmware (#101, #102), envs esp and esp_ota: the default build since
// #106. It replaced the transparent bridge (src/main.cpp, env esp_bridge),
// which stays as the base of the diag envs.
//
// What it does:
// - FC link (ADR-009): one scheduler (sd::FcLink) owns UART0 = FC UART4. It
//   polls MSP_ATTITUDE (25 Hz), MSP_STATUS / MSP_ANALOG (5 Hz),
//   MSP_API_VERSION / MSP_BOXIDS (1 Hz) and, for FC_TELEMETRY (#236),
//   MSP_SONAR_ALTITUDE, MSP_ALTITUDE, MSP_RC, MSP_MOTOR and MSP_DEBUG
//   (10 Hz each), and sends MSP_SET_RAW_RC ahead of the polls,
//   except an urgent status or box list poll on a slow FC (#252). Every
//   MSP frame goes through the allow-list in sd::msp; nothing from the network
//   is ever written to the UART.
// - Ground link (Protocol Spec v0): the ESP Link State Machine (sd::Link) on
//   TCP and UDP port 5759. Every 20 ms sd::Link::fc_output() decides what goes
//   to the FC: nothing, neutral sticks, or the ground's setpoint (ADR-004
//   failsafe, ADR-005 sessions). Hold failsafe (#236): if the last setpoint
//   had HOLD, the failsafe sends sticks centred, throttle 1500 us and AUX3
//   2000 us (ALTHOLD + POS HOLD) for as long as it lasts, never a cut or an
//   RC stop, until the pilot takes over with SD (EVENT 0x0105 HOLD_FAILSAFE
//   tells the ground). A stale HOLD setpoint before T_loss holds too. After
//   ARM OK / RESUME the hold goes on until the first mode 1 setpoint. It ends
//   when the FC reports disarmed (fresh MSP_STATUS): then the ADR-004 output.
//   STATE goes to the ground at telemetry_rate_hz.
//
// - OTA (ADR-024): ArduinoOTA.handle() runs only while sd::ota_gate_open()
//   (no session, FC disarmed per an MSP_STATUS under 500 ms old). The start
//   callback takes the upload lock (MSP_SET_ARMING_DISABLED 1 after a fresh
//   "disarmed"), or restarts the ESP. Value 0 is sent at every boot and after
//   a failed upload, from loop() only, retried until the FC confirms. The OTA
//   port (UDP 8266) is open only while the gate is.
//
// - FC link health (#179): EVENT FC_LINK_LOST / FC_LINK_RESTORED when the FC
//   stops / starts answering (250 ms), ARM refused while it is silent, and
//   FC_HEALTH (spec v1.4) at 5 Hz: alive, armed, arming flags, value ages,
//   the FcLink counters and rc_sent / rc_replaced.
//
// - STATE.override_active (#176): 1 while Betaflight's MSP OVERRIDE mode is
//   on, 0 when off, 2 when not known (box list from MSP_BOXIDS not read, no
//   MSP OVERRIDE box, or MSP_STATUS older than 500 ms).
//
// - FC_TELEMETRY (spec v1.7, #236) at 10 Hz while a session is open:
//   rangefinder height, altitude estimate and vario, the RC the FC uses,
//   motors, debug[0..3], current and mAh, the mode bits (armed, ANGLE,
//   ALTHOLD, POS HOLD, MSP OVERRIDE, FAILSAFE) and the oldest value's age.
//   SETPOINT.flags bit 0 (HOLD) puts AUX3 at 2000 us (sd::setpoint_to_rc).
//
// Not yet: reading the override mask from the FC (fixed kOverrideMask below).

#include <ArduinoOTA.h>
#include <ESP8266WiFi.h>
#include <WiFiUdp.h>

#include "sd/fc_link.hpp"
#include "sd/frame.hpp"
#include "sd/link.hpp"
#include "sd/ota_lock.hpp"

// AP_SSID, AP_PASS, OTA_PASS, AP_CHANNEL and SD_PSK_HEX come from secrets.py
// (~/.config/seame-drone/ or SEAME_* variables), never from the repo.
#if !defined(AP_SSID) || !defined(AP_PASS) || !defined(OTA_PASS) ||            \
    !defined(AP_CHANNEL)
#error "Secrets missing: secrets.py did not run (see platformio.ini)"
#endif
#ifndef SD_PSK_HEX
#error "PSK missing: set SEAME_PSK or \"psk\" in secrets.json (64 hex chars)"
#endif

#ifndef WITH_LOOP_TIMING // env esp_loop_timing: loop() periods on UDP 5770
#define WITH_LOOP_TIMING 0
#endif
#ifndef WITH_LATE_LOG // env esp_late_log: per-SETPOINT log on UDP 5770 (#219)
#define WITH_LATE_LOG 0
#endif
#if WITH_LOOP_TIMING && WITH_LATE_LOG
#error "WITH_LOOP_TIMING and WITH_LATE_LOG both send on UDP 5770: pick one"
#endif

namespace {

constexpr uint16_t kPort = 5759;        // TCP session + UDP control (§7.1)
constexpr uint32_t kRcPeriodMs = 20;    // 50 Hz to the FC
constexpr uint32_t kHelloOnlyMs = 2000; // ADR-005: HELLO-only connection
// msp_override_channels_mask: roll, pitch, throttle, yaw, AUX2 and AUX3 (bits
// 0-3, 5, 6); everything except SA AUX1 (arm) and SD AUX4 (takeover), owner
// decision 2026-12-10 (#236). Must match the FC's value: ARM_CONTROL_REQUEST
// carries it and sd::Link refuses another one (kMaskMismatch).
constexpr uint8_t kOverrideMask = 111;
constexpr uint8_t kFlowNoData = 4; // ThoneFlow §8.1 order: NO_DATA
constexpr int kKeepAliveIdleS = 5; // ADR-005 entry 2026-11-06
constexpr int kKeepAliveIntervalS = 1;
constexpr int kKeepAliveCount = 3;
constexpr int kMaxUdpPerLoop = 8;     // never starve the UART and timers
constexpr uint8_t kStateRetries = 3;  // Wi-Fi send queue full (#30)
constexpr uint32_t kStateRetryMs = 3; // let the queue drain between tries
// The loop must never wait on the network (it would stop RC and the timers):
// the core's WiFiClient waits up to 5 s for a full send queue and stop()
// up to 300 ms for ACKs by default (firmware review of #102 PR 2).
constexpr unsigned long kTcpWriteTimeoutMs = 1;
constexpr unsigned int kTcpStopWaitMs = 1;
#if WITH_LOOP_TIMING // "T": ground_link.py shows which build is on the ESP
constexpr char kFwVersion[sd::kFwVersionSize + 1] = "sd-gw 0.3.1T";
#elif WITH_LATE_LOG // "L": the late-check log build (#219)
constexpr char kFwVersion[sd::kFwVersionSize + 1] = "sd-gw 0.3.1L";
#else
constexpr char kFwVersion[sd::kFwVersionSize + 1] = "sd-gw 0.3.1 ";
#endif

sd::FcLink fc;

// --- TCP: one session connection plus one HELLO-only connection (ADR-005).
constexpr sd::ConnId kSlots = 2;
struct Slot {
  WiFiClient client;
  bool used = false;
  bool report_closed = false; // tell sd::Link next loop, never from LinkIo
  uint32_t opened_ms = 0;
  uint8_t buf[sd::kMaxFrame];
  size_t len = 0;
};
Slot slots[kSlots];

// --- UDP: SETPOINT in, STATE out to whoever sent the last accepted frame.
WiFiUDP udp;
bool have_peer = false;
IPAddress peer_ip;
uint16_t peer_port = 0;
uint8_t retry_buf[sd::kMaxFrame];
size_t retry_len = 0;
uint8_t retry_left = 0;
uint32_t retry_at_ms = 0;
uint32_t state_dropped = 0;

bool udp_send(const uint8_t *buf, size_t len) {
  if (!udp.beginPacket(peer_ip, peer_port)) {
    return false;
  }
  udp.write(buf, len);
  return udp.endPacket() == 1; // 0 when the Wi-Fi send queue is full
}

void close_slot(sd::ConnId i) {
  Slot &s = slots[i];
  if (s.used) {
    s.client.stop(kTcpStopWaitMs);
    s.used = false;
    s.len = 0;
    s.report_closed = true;
  }
}

// sd::Link's way out. These must not call back into sd::Link (link.hpp).
class Io : public sd::LinkIo {
public:
  void send_tcp(sd::ConnId conn, const uint8_t *buf, size_t len) override {
    if (conn >= kSlots || !slots[conn].used) {
      return;
    }
    WiFiClient &c = slots[conn].client;
    // Never block the loop: a connection that cannot take the frame now is
    // closed (its session keeps running on UDP, ADR-005).
    if (static_cast<size_t>(c.availableForWrite()) < len ||
        c.write(buf, len) != len) {
      close_slot(conn);
    }
  }
  void send_udp(const uint8_t *buf, size_t len) override {
    if (!have_peer || len > sizeof retry_buf) {
      return;
    }
    // Only STATE is retried (it carries the link state). FC_HEALTH (5 Hz) and
    // FC_TELEMETRY (10 Hz) are sent once: they must never cancel or replace a
    // pending STATE retry.
    if (len > 3 && buf[3] != static_cast<uint8_t>(sd::MsgType::kState)) {
      udp_send(buf, len);
      return;
    }
    if (!udp_send(buf, len)) { // keep the newest STATE and retry it
      if (retry_len > 0) {
        ++state_dropped;
      }
      memcpy(retry_buf, buf, len);
      retry_len = len;
      retry_left = kStateRetries;
      retry_at_ms = millis() + kStateRetryMs;
    } else {
      retry_len = 0;
    }
  }
  void close_tcp(sd::ConnId conn) override {
    if (conn < kSlots) {
      close_slot(conn);
    }
  }
};

Io io;

void hardware_random(uint8_t *out, size_t n) {
  // ESP8266 hardware RNG (spec §1: esp_nonce and session_id).
  while (n > 0) {
    const uint32_t r = ESP.random();
    for (int i = 0; i < 4 && n > 0; ++i, --n) {
      *out++ = static_cast<uint8_t>(r >> (8 * i));
    }
  }
}

// secrets.py checks the PSK (64 lowercase hex). These catch a value that
// reached the build another way (for example build_flags).
static_assert(sizeof(SD_PSK_HEX) == 2 * sd::kKeySize + 1,
              "SD_PSK_HEX must be 64 hex characters");
constexpr bool is_hex(const char *p, size_t n) {
  return n == 0 || ((('0' <= *p && *p <= '9') || ('a' <= *p && *p <= 'f')) &&
                    is_hex(p + 1, n - 1));
}
static_assert(is_hex(SD_PSK_HEX, 2 * sd::kKeySize),
              "SD_PSK_HEX must be lowercase hex");

uint8_t hex_nibble(char c) {
  return static_cast<uint8_t>(c <= '9' ? c - '0' : c - 'a' + 10);
}

sd::LinkConfig make_config() {
  sd::LinkConfig c{};
  const char *hex = SD_PSK_HEX; // checked by secrets.py: 64 lowercase hex
  for (size_t i = 0; i < sd::kKeySize; ++i) {
    c.psk.bytes[i] = static_cast<uint8_t>(hex_nibble(hex[2 * i]) << 4 |
                                          hex_nibble(hex[2 * i + 1]));
  }
  c.override_mask = kOverrideMask;
  c.failsafe_output = sd::FailsafeOutput::kNeutralThenStop; // 2026.6.2
  memcpy(c.fw_version, kFwVersion, sd::kFwVersionSize);
  c.random = hardware_random;
  c.late_bound_ms = sd::kLateBoundMs; // 200 ms, confirmed on #219
  return c;
}

sd::Link *link_ptr = nullptr; // set in setup(); sd::Link has no default ctor

void accept_tcp(WiFiServer &server, uint32_t now) {
  WiFiClient incoming = server.accept();
  if (!incoming) {
    return;
  }
  for (sd::ConnId i = 0; i < kSlots; ++i) {
    Slot &s = slots[i];
    if (!s.used && !s.report_closed) {
      s.client = incoming;
      s.client.setNoDelay(true);
      s.client.setTimeout(kTcpWriteTimeoutMs); // never block in write()
      s.client.keepAlive(kKeepAliveIdleS, kKeepAliveIntervalS, kKeepAliveCount);
      s.used = true;
      s.opened_ms = now;
      s.len = 0;
      return;
    }
  }
  incoming.stop(kTcpStopWaitMs); // both slots taken
}

void service_tcp(sd::Link &link, uint32_t now) {
  for (sd::ConnId i = 0; i < kSlots; ++i) {
    Slot &s = slots[i];
    if (s.report_closed) { // closed earlier, from inside sd::Link
      s.report_closed = false;
      link.on_tcp_closed(i, now);
      continue;
    }
    if (!s.used) {
      continue;
    }
    if (!s.client.connected()) {
      close_slot(i);
      s.report_closed = false;
      link.on_tcp_closed(i, now);
      continue;
    }
    // A connection that carries no session after 2 s was HELLO-only.
    if (i != link.session_conn() && i != link.pending_conn() &&
        now - s.opened_ms >= kHelloOnlyMs) {
      close_slot(i);
      s.report_closed = false;
      link.on_tcp_closed(i, now);
      continue;
    }
    // TCP framing (OD-03): the header first, then the size it announces.
    while (s.used && s.client.available() > 0) {
      const size_t want = s.len < sd::kHeaderSize
                              ? sd::kHeaderSize
                              : sd::frame_size(s.buf, s.len);
      if (want == 0) { // bad length: the framing is lost (spec §4 rule 5)
        close_slot(i);
        s.report_closed = false;
        link.on_tcp_closed(i, now);
        break;
      }
      const int got = s.client.read(s.buf + s.len, want - s.len);
      if (got <= 0) {
        break;
      }
      s.len += static_cast<size_t>(got);
      if (s.len < want || s.len < sd::kHeaderSize) {
        continue; // wait for the rest
      }
      const size_t size = sd::frame_size(s.buf, s.len);
      if (size == 0) {
        close_slot(i);
        s.report_closed = false;
        link.on_tcp_closed(i, now);
        break;
      }
      if (s.len == size) { // one whole frame
        const sd::TcpVerdict v = link.on_tcp_frame(i, s.buf, s.len, now);
        s.len = 0;
        if (v == sd::TcpVerdict::kClose && s.used) {
          close_slot(i); // reported to sd::Link next loop
        }
      }
    }
  }
}

#if WITH_LATE_LOG
// #219 (ESP-S1-09 re-run): one record per SETPOINT that reaches the gateway,
// accepted or not, sent to the UDP peer on port 5770 and read by
// drone/tools/bench/late_log.py. Lines:
//   B,<batch>                                                  first line of
//                                                               every R packet
//   R,<session>,<seq>,<t_send_us>,<rx_us>,<micros>,<result>   one SETPOINT
//   F,<chip_id>,<vendor>,<real_size>,<bus_hz>,<dropped>,<next_batch>
//     once when the peer is known, every 10 s, within 1 s of a new drop, and
//     once 1 s after the stream stops; next_batch lets the ground see a lost
//     last R packet. It shares the R packets' backoff.
// rx_us is the receive time the late check uses (millis() * 1000, sd::Link);
// micros() is the finer clock, for the analysis only. result is sd::RxResult
// (0 accepted, 1 accepted with a gap, 17 late, ...). session is the header's
// session_id, so the analysis restarts at a reconnect.
//
// Records wait in a buffer of three batches. A full batch is sent at once,
// a partial one after 500 ms; a batch whose send failed (Wi-Fi send queue
// full during a stall) stays and is sent again after kLateLogBackoffMs, so
// the late frames after a stall are kept without hammering the stalled link.
// Only a full buffer drops records, and they are counted (#225 review). The
// batch number counts the packets that left the ESP, so late_log.py sees a
// packet lost in the air as a gap (#219, #225 follow-up).
//
// The F line names the flash chip (#218: 0016405e, Zbit ZB25VQ32, rated
// 104 MHz). bus_hz (getFlashChipSpeed()) is only the bus clock this build
// set (80 MHz, platformio.ini), not what the chip is rated for. It is sent
// rarely: the log itself adds ~2.5 packets/s on the link it measures, which the
// flight build doesn't have.
constexpr uint16_t kLateLogPort = 5770;
constexpr size_t kLateLogBatch = 20;              // ~1.1 kB of text: one frame
constexpr size_t kLateLogCap = 3 * kLateLogBatch; // the burst after a stall
constexpr uint32_t kLateLogFlushMs = 500;
constexpr uint32_t kLateLogInfoMs = 10000;
constexpr uint32_t kLateLogBackoffMs = 30; // after a failed send
// A new drop is reported within this, not on every loop: while a stall keeps
// the buffer full, every frame is a drop.
constexpr uint32_t kLateLogDropInfoMs = 1000;
// The stream has stopped (no record waiting, none sent for this long): the
// F line tells the ground the last batch number once (#228 review).
constexpr uint32_t kLateLogIdleMs = 1000;
struct LateRecord {
  uint32_t session;
  uint32_t seq;
  uint32_t t_send_us;
  uint32_t rx_us;
  uint32_t micros_us;
  uint8_t result;
};
LateRecord late_log[kLateLogCap];
size_t late_log_count = 0;
uint32_t late_log_dropped = 0; // records lost: the buffer was full
uint32_t late_log_flush_ms = 0;
uint32_t late_log_info_ms = 0;
bool late_log_info_sent = false;
uint32_t late_log_dropped_sent = 0;   // the dropped count in the last F line
uint32_t late_log_batch = 0;          // number of the next R packet
uint32_t late_log_batch_reported = 0; // next_batch in the last F line
bool late_log_backing_off = false;
uint32_t late_log_retry_ms = 0;

// A u32 from 4 little-endian bytes (the frame header, Protocol Spec §1).
uint32_t le_u32(const uint8_t *p) {
  uint32_t value = 0;
  for (int i = 3; i >= 0; --i) {
    value = value * 256U + p[i];
  }
  return value;
}

void late_log_frame(const uint8_t *buf, size_t len, sd::RxResult r,
                    uint32_t now_ms) {
  // Header: magic(2) version type flags reserved len(2) session seq t_send
  constexpr size_t kTypeAt = 3;
  constexpr size_t kSessionAt = 8;
  constexpr size_t kSeqAt = 12;
  constexpr size_t kTSendAt = 16;
  if (len < sd::kHeaderSize ||
      buf[kTypeAt] != static_cast<uint8_t>(sd::MsgType::kSetpoint)) {
    return;
  }
  if (late_log_count == kLateLogCap) {
    ++late_log_dropped;
    return;
  }
  LateRecord &rec = late_log[late_log_count];
  rec.session = le_u32(buf + kSessionAt);
  rec.seq = le_u32(buf + kSeqAt);
  rec.t_send_us = le_u32(buf + kTSendAt);
  rec.rx_us = now_ms * 1000U;
  rec.micros_us = micros();
  rec.result = static_cast<uint8_t>(r);
  ++late_log_count;
}

// Sends the oldest n records in one packet. True if it went out; then they
// leave the buffer. False keeps them for the next try.
bool late_log_send_batch(size_t n, uint32_t now_ms) {
  if (!have_peer) {
    return false;
  }
  udp.beginPacket(peer_ip, kLateLogPort);
  char line[80];
  const int head = snprintf(line, sizeof line, "B,%u\n", late_log_batch);
  udp.write(line, head);
  for (size_t i = 0; i < n; ++i) {
    const LateRecord &rec = late_log[i];
    const int len =
        snprintf(line, sizeof line, "R,%u,%u,%u,%u,%u,%u\n", rec.session,
                 rec.seq, rec.t_send_us, rec.rx_us, rec.micros_us, rec.result);
    udp.write(line, len);
  }
  if (udp.endPacket() != 1) { // Wi-Fi send queue full: keep them, try later
    late_log_backing_off = true;
    late_log_retry_ms = now_ms + kLateLogBackoffMs;
    return false;
  }
  late_log_backing_off = false;
  ++late_log_batch; // only a packet that left the ESP gets a number
  memmove(late_log, late_log + n, (late_log_count - n) * sizeof late_log[0]);
  late_log_count -= n;
  late_log_flush_ms = now_ms;
  return true;
}

// Called at the start of loop() and right after the UDP reads, so a batch
// filled by a burst goes out in the same pass.
void late_log_send(uint32_t now_ms) {
  // After a failed send, wait kLateLogBackoffMs before the next try. Written
  // as a difference so it also works across the millis() wrap: with
  // retry 0x00000010 and now 0xFFFFFFF0, now - retry is 0xFFFFFFE0, which is
  // -32 as a signed int, so it's not time yet.
  const bool waiting = late_log_backing_off &&
                       static_cast<int32_t>(now_ms - late_log_retry_ms) < 0;
  bool sent = !waiting;
  while (sent && late_log_count >= kLateLogBatch) {
    sent = late_log_send_batch(kLateLogBatch, now_ms);
  }
  const bool due = now_ms - late_log_flush_ms >= kLateLogFlushMs;
  if (sent && due && late_log_count > 0) {
    late_log_send_batch(late_log_count, now_ms);
  }
  // The F line shares the backoff: never sent while a failed send waits
  // (#228 review), and a failed F line starts the backoff too.
  const bool waiting_now = late_log_backing_off &&
                           static_cast<int32_t>(now_ms - late_log_retry_ms) < 0;
  const uint32_t since_info = now_ms - late_log_info_ms;
  const bool first_due = !late_log_info_sent;
  const bool info_due = since_info >= kLateLogInfoMs;
  const bool dropped_changed = late_log_dropped != late_log_dropped_sent;
  const bool drop_info_due =
      dropped_changed && since_info >= kLateLogDropInfoMs;
  const bool idle =
      late_log_count == 0 && now_ms - late_log_flush_ms >= kLateLogIdleMs;
  const bool end_info_due = idle && late_log_batch != late_log_batch_reported &&
                            since_info >= kLateLogDropInfoMs;
  const bool any_due = first_due || info_due || drop_info_due || end_info_due;
  if (have_peer && !waiting_now && any_due) {
    late_log_info_ms = now_ms; // also on a failed try: it waits its next turn
    char line[112];
    const int n = snprintf(line, sizeof line, "F,%08x,%u,%u,%u,%u,%u\n",
                           ESP.getFlashChipId(), ESP.getFlashChipVendorId(),
                           ESP.getFlashChipRealSize(), ESP.getFlashChipSpeed(),
                           late_log_dropped, late_log_batch);
    udp.beginPacket(peer_ip, kLateLogPort);
    udp.write(line, n);
    if (udp.endPacket() == 1) {
      late_log_info_sent = true;
      late_log_dropped_sent = late_log_dropped;
      late_log_batch_reported = late_log_batch;
    } else {
      late_log_backing_off = true;
      late_log_retry_ms = now_ms + kLateLogBackoffMs;
    }
  }
}
#endif

void service_udp(sd::Link &link, uint32_t now) {
  uint8_t buf[sd::kMaxFrame + 1]; // one byte more: an oversized frame is seen
  for (int k = 0; k < kMaxUdpPerLoop; ++k) {
    const int size = udp.parsePacket();
    if (size <= 0) {
      return;
    }
    // A datagram longer than a frame fills buf: the Receiver sees one byte
    // too many and refuses it (bad length).
    const int n = udp.read(buf, sizeof buf);
    if (n <= 0) {
      continue;
    }
    const sd::RxResult r = link.on_udp(buf, static_cast<size_t>(n), now);
#if WITH_LATE_LOG
    late_log_frame(buf, static_cast<size_t>(n), r, now);
#endif
    if (sd::is_accepted(r)) { // STATE goes back to this sender
      peer_ip = udp.remoteIP();
      peer_port = udp.remotePort();
      have_peer = true;
    }
  }
}

sd::FcView fc_view(uint32_t now) {
  const sd::FcValues &t = fc.telemetry();
  const sd::FcCounters &c = fc.counters();
  sd::FcView v{};
  v.override_active = static_cast<uint8_t>(fc.override_state(now));
  if (t.has_attitude) {
    v.roll = t.attitude.roll;
    v.pitch = t.attitude.pitch;
    v.heading = t.attitude.heading;
  }
  if (t.has_analog) {
    v.vbat = t.analog.vbat;
  }
  v.flow_status = kFlowNoData; // no flow sensor yet: never zero motion
  const uint32_t errors =
      c.timeouts + c.bad_checksum + c.too_long + c.error_replies + c.unexpected;
  v.msp_errors = errors > 0xFFFF ? 0xFFFF : static_cast<uint16_t>(errors);
  return v;
}

// --- OTA (ADR-024). Blocking MSP exchanges on the FC UART, only around an
// upload (the loop is stopped then) and at boot / after a failed upload.
class Uart : public sd::FcUart {
public:
  void write(const uint8_t *buf, size_t len) override {
    Serial.write(buf, len);
  }
  int read() override {
    if (Serial.available() > 0) {
      return Serial.read();
    }
    yield(); // let Wi-Fi run while the FC answers
    return -1;
  }
  uint32_t now_ms() override { return millis(); }
  void discard_input() override {
    while (Serial.available() > 0) {
      Serial.read();
    }
  }
};
Uart fc_uart;
bool ota_locked = false; // the upload lock is set (start callback)
// Set by the error callback (also from the UDP receive callback), read by
// loop().
volatile bool release_due = false;
// Value 0 still to confirm: at every boot, and after a failed upload.
bool release_wanted = true;
uint32_t next_release_ms = 0;
constexpr uint32_t kReleaseRetryMs = 500;
bool ota_open = false; // the OTA port is open (only while the gate is)

void on_ota_start() {
  // ADR-024 upload lock, before any byte is written. Anything but "locked"
  // aborts: the image is not written, and the boot release runs again.
  if (sd::ota_lock(fc_uart) != sd::OtaLockResult::kLocked) {
    ESP.restart();
    return; // restart() does not return on core 3.1.2; never mark a lock
  }
  ota_locked = true;
}

void on_ota_error(ota_error_t) {
  // Also runs for a wrong password (before any lock) and can run twice for
  // one failure: only mark the release as due (ADR-024).
  release_due = true;
}

// FC_HEALTH (spec v1.4, #179 D3): ages in ms, saturated; unknown = 0xFFFF.
uint16_t age_ms(bool has, uint32_t at, uint32_t now) {
  if (!has) {
    return sd::kAgeUnknown;
  }
  const uint32_t age = now - at;
  return age > sd::kAgeMax ? sd::kAgeMax : static_cast<uint16_t>(age);
}

uint16_t sat16(uint32_t v) {
  return v > 0xFFFF ? 0xFFFF : static_cast<uint16_t>(v);
}

sd::FcHealth fc_health(uint32_t now) {
  const sd::FcValues &t = fc.telemetry();
  const sd::FcCounters &c = fc.counters();
  sd::FcHealth h{};
  h.fc_alive = fc.fc_alive(now) ? 1 : 0;
  // Armed only from a fresh status (500 ms, the ADR-024 freshness); else
  // unknown
  const bool fresh = fc.status_fresh(now, sd::kOtaStatusMaxAgeMs);
  h.armed = fresh ? (t.status.armed ? 1 : 0) : sd::kArmedUnknown;
  // The flags follow the same freshness as armed: never old ones (0 = unknown)
  h.arming_disable_flags = fresh ? t.status.arming_disable_flags : 0;
  h.status_age_ms = age_ms(t.has_status, t.status_ms, now);
  h.attitude_age_ms = age_ms(t.has_attitude, t.attitude_ms, now);
  h.analog_age_ms = age_ms(t.has_analog, t.analog_ms, now);
  h.reply_age_ms = age_ms(fc.has_reply(), fc.last_reply_ms(), now);
  h.requests = c.requests;
  h.replies = c.replies;
  h.timeouts = c.timeouts;
  h.bad_checksum = sat16(c.bad_checksum);
  h.too_long = sat16(c.too_long);
  h.error_replies = sat16(c.error_replies);
  h.unexpected = sat16(c.unexpected);
  h.rc_sent = c.rc_sent;
  h.rc_replaced = c.rc_replaced;
  return h;
}

constexpr uint32_t kFcHealthPeriodMs = 200;    // 5 Hz (#179 D3)
constexpr uint32_t kFcTelemetryPeriodMs = 100; // 10 Hz (#236)

#if WITH_LOOP_TIMING
// REQ-SW-005 (#146): the period of every loop() in a histogram, sent once a
// second to the UDP peer on port 5770 (read by
// drone/tools/bench/rt_profile.py). The window max is exact. Lines:
// L,<window>,<now_us>,<loops>,<max_us> then B,<lo_us>,<count> per non-empty
// bucket; the L line starts every packet.
//
// Buckets: 0..15 us get one bucket each (1 us wide). Above that, each octave
// (16-31 us, 32-63 us, 64-127 us, ...) is cut into 16 equal buckets, so a
// bucket is never wider than 1/16 (6.25 %) of the periods in it:
//   octave 0: 16-31 us, 1 us wide   -> buckets 16..31
//   octave 1: 32-63 us, 2 us wide   -> buckets 32..47
//   octave 2: 64-127 us, 4 us wide  -> buckets 48..63, and so on.
constexpr uint16_t kLoopTimingPort = 5770;
constexpr uint32_t kLoopReportMs = 1000;
constexpr uint32_t kLoopOctaves = 17;                // up to 2^21 us (2 s)
constexpr size_t kLoopBins = 16 + 16 * kLoopOctaves; // longer: last bucket
constexpr size_t kBinsPerPacket = 60; // about 1 kB, below one Wi-Fi frame
uint32_t loop_bins[kLoopBins];
uint32_t loop_last_us = 0;
uint32_t loop_max_us = 0;
uint32_t loop_count = 0;
uint32_t loop_window = 0;
uint32_t loop_report_ms = 0;

// Bucket index of a period.
size_t loop_bin(uint32_t us) {
  if (us < 16) {
    return us;
  }
  uint32_t octave = 0; // us is in [16 << octave, 32 << octave)
  while ((us >> octave) >= 32) {
    ++octave;
  }
  const uint32_t octave_start = 16u << octave;
  const uint32_t width = 1u << octave;               // bucket width, us
  const uint32_t slot = (us - octave_start) / width; // 0..15
  const size_t bin = 16 + 16 * octave + slot;
  if (bin >= kLoopBins) {
    return kLoopBins - 1;
  }
  return bin;
}

// Lowest period (us) that falls in a bucket: what the B line reports.
uint32_t loop_bin_lo(size_t bin) {
  if (bin < 16) {
    return bin;
  }
  const uint32_t octave = (bin - 16) / 16;
  const uint32_t slot = (bin - 16) % 16;
  const uint32_t octave_start = 16u << octave;
  const uint32_t width = 1u << octave;
  return octave_start + slot * width;
}

void loop_timing(uint32_t now_ms) {
  const uint32_t now_us = micros();
  if (loop_last_us != 0) {
    const uint32_t period = now_us - loop_last_us;
    ++loop_bins[loop_bin(period)];
    ++loop_count;
    if (period > loop_max_us) {
      loop_max_us = period;
    }
  }
  loop_last_us = now_us;
  if (now_ms - loop_report_ms < kLoopReportMs) {
    return;
  }
  loop_report_ms = now_ms;
  if (have_peer) {
    size_t i = 0;
    do {
      char line[48];
      udp.beginPacket(peer_ip, kLoopTimingPort);
      int len = snprintf(line, sizeof line, "L,%u,%u,%u,%u\n", loop_window,
                         now_us, loop_count, loop_max_us);
      udp.write(line, len);
      for (size_t n = 0; n < kBinsPerPacket && i < kLoopBins; ++i) {
        if (loop_bins[i] != 0) {
          len = snprintf(line, sizeof line, "B,%u,%u\n", loop_bin_lo(i),
                         loop_bins[i]);
          udp.write(line, len);
          ++n;
        }
      }
      udp.endPacket();
    } while (i < kLoopBins);
  }
  ++loop_window; // a gap in the windows = no peer or a lost packet
  memset(loop_bins, 0, sizeof loop_bins);
  loop_count = 0;
  loop_max_us = 0;
  loop_last_us = micros(); // the report itself is not a loop period
}
#endif

WiFiServer server(kPort);
uint32_t last_rc_ms = 0;
uint32_t last_health_ms = 0;
uint32_t last_fc_telemetry_ms = 0;
uint32_t last_state_ms = 0;

} // namespace

void setup() {
  Serial.begin(115200);   // UART0 = GPIO1/3 = FC UART4
  WiFi.persistent(false); // do not rewrite the Wi-Fi settings in flash at boot
  WiFi.mode(WIFI_AP);
  WiFi.setSleepMode(WIFI_NONE_SLEEP);
  WiFi.softAP(AP_SSID, AP_PASS, AP_CHANNEL, false, 1); // max 1 client
  // OTA (ADR-024 D3): password from secrets.py. The OTA port is opened only
  // while the gate is open (loop()), so no request can wait while it is
  // closed. No mDNS: espota uses the IP.
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.onStart(on_ota_start);
  ArduinoOTA.onError(on_ota_error);
  static sd::Link link(make_config(), io);
  link_ptr = &link;
  server.begin();
  server.setNoDelay(true);
  udp.begin(kPort);
}

void loop() {
  sd::Link &link = *link_ptr;
  const uint32_t now = millis();
#if WITH_LOOP_TIMING
  loop_timing(now);
#endif
#if WITH_LATE_LOG
  late_log_send(now);
#endif

  while (Serial.available() > 0) { // FC -> ESP: replies
    fc.on_byte(static_cast<uint8_t>(Serial.read()), now);
  }
  // Value 0 at every boot (ADR-024: an image that rebooted mid-upload, or
  // after an abort, does not know a lock was taken) and after a failed upload
  // (only if the lock was taken). Retried every 500 ms until the FC confirms:
  // value 0 is harmless, and a missed one would leave arming locked. Only in
  // BOOT or NO_SESSION: each try blocks the loop up to 100 ms and drops
  // FcLink's pending replies, so never during a session (Dot99, review of
  // #177). In BOOT nothing goes to the FC yet, so the boot release still goes
  // out before the link leaves BOOT. A lock left on is the safe side: the
  // FC refuses to arm, and the radio shows it.
  if (release_due) {
    release_due = false;
    if (ota_locked) {
      ota_locked = false;
      release_wanted = true;
    }
  }
  const bool no_session = link.state() == sd::EspState::kBoot ||
                          link.state() == sd::EspState::kNoSession;
  if (release_wanted && no_session && fc.fc_ready() &&
      static_cast<int32_t>(now - next_release_ms) >= 0) {
    release_wanted = !sd::ota_release(fc_uart);
    next_release_ms = now + kReleaseRetryMs;
  }
  // BOOT -> NO_SESSION once the FC answers (REQ-SAF-016).
  if (link.state() == sd::EspState::kBoot && fc.fc_ready()) {
    link.boot_done(now);
  }
  // The FC link's health (#179): a change is told to the session (EVENT),
  // and ARM is refused while the FC is silent. #188: RESTORED only after
  // 250 ms of replies, and ARM / RESUME also need 1 s of good RC acks.
  link.set_fc_alive(fc.fc_up(link.fc_alive(), now), now);
  link.set_rc_accepted(fc.rc_accepted(now));
  // #236: a disarmed FC (fresh MSP_STATUS, 500 ms) ends the hold output;
  // without a fresh status it is unknown and a hold goes on.
  uint8_t fc_armed = sd::kArmedUnknown;
  if (fc.status_fresh(now, sd::kOtaStatusMaxAgeMs)) {
    if (fc.telemetry().status.armed) {
      fc_armed = 1;
    } else {
      fc_armed = 0;
    }
  }
  link.set_fc_armed(fc_armed, now);

  accept_tcp(server, now);
  service_tcp(link, now);
  service_udp(link, now);
#if WITH_LATE_LOG
  late_log_send(now); // a batch filled by this burst goes out now
#endif
  link.tick(now);
  // ADR-024 D2: the OTA port is open only while the gate is. end() also
  // drops a request in progress, so none waits for the gate to reopen.
  const bool gate = sd::ota_gate_open(link, fc, now);
  if (gate && !ota_open) {
    ArduinoOTA.begin(false); // false: no mDNS
    ota_open = true;
  } else if (!gate && ota_open) {
    ArduinoOTA.end();
    ota_open = false;
  }
  if (ota_open) {
    ArduinoOTA.handle();
  }

  // 50 Hz: what goes to the FC. Nothing in BOOT or once the ADR-004 output
  // has stopped.
  if (now - last_rc_ms >= kRcPeriodMs) {
    // Fixed 20 ms grid; after a long stall (OTA) start again from now.
    last_rc_ms =
        now - last_rc_ms >= 2 * kRcPeriodMs ? now : last_rc_ms + kRcPeriodMs;
    uint16_t channels[sd::kRcChannels];
    if (link.fc_output(now, channels)) {
      fc.set_rc(channels);
    } else {
      fc.stop_rc();
    }
  }
  uint8_t request[sd::msp::kMaxFrame];
  const size_t n = fc.poll(now, request, sizeof request);
  if (n > 0) { // ESP -> FC: only allow-listed frames
    Serial.write(request, n);
  }

  // FC_HEALTH at 5 Hz (spec v1.4, #179). Not while a STATE retry is pending:
  // both share the UDP seq, so a higher-seq FC_HEALTH sent first would make the
  // ground drop the retried STATE as old (BrunoBMFT, review of #183). The
  // retry ends within kStateRetries * kStateRetryMs, then FC_HEALTH goes.
  if (retry_len == 0 && now - last_health_ms >= kFcHealthPeriodMs) {
    last_health_ms = now;
    link.send_fc_health(now, fc_health(now));
  }
  // FC_TELEMETRY at 10 Hz (#236), same rule as FC_HEALTH: never while a STATE
  // retry is pending; sd::Link sends nothing without a session.
  if (retry_len == 0 && now - last_fc_telemetry_ms >= kFcTelemetryPeriodMs) {
    last_fc_telemetry_ms = now;
    link.send_fc_telemetry(now, fc.fc_telemetry(now));
  }

  // STATE at telemetry_rate_hz (CONFIG key 0x80, 1-50 Hz).
  if (now - last_state_ms >= 1000U / link.telemetry_rate_hz()) {
    last_state_ms = now;
    link.send_state(now, fc_view(now));
  } else if (retry_len > 0 && have_peer &&
             static_cast<int32_t>(now - retry_at_ms) >= 0) {
    retry_at_ms = now + kStateRetryMs;
    if (udp_send(retry_buf, retry_len)) {
      retry_len = 0;
    } else if (--retry_left == 0) {
      retry_len = 0;
      ++state_dropped;
    }
  }
}
