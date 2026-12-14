#pragma once

// The ESP's side of the FC link (ADR-009): one scheduler owns the UART, so
// polling requests never collide. It sends one MSP request at a time, waits
// for its reply or a timeout, and keeps the latest values with the time they
// arrived. It only polls: it never sends RC (that is the link state machine,
// #102), so it is safe from power-up on (#101).
//
// Host-testable: time is passed in (`now_ms`, wraps every 49 days), bytes go
// in and out through the caller, nothing here touches the hardware.

#include <cstddef>
#include <cstdint>

#include "sd/messages.hpp"
#include "sd/msp.hpp"

namespace sd {

// Poll periods (ADR-009) and the reply timeout. At 115200 baud a request is
// about 0.5 ms and the longest reply (MSP_STATUS) about 3 ms.
constexpr std::uint32_t kAttitudePeriodMs = 40; // 25 Hz
constexpr std::uint32_t kStatusPeriodMs = 200;  // 5 Hz
constexpr std::uint32_t kAnalogPeriodMs = 200;  // 5 Hz
// MSP_API_VERSION: the FC answers, so the link works (BOOT -> NO_SESSION of
// the ESP Link State Machine, #102). Kept at 1 Hz to notice a silent FC.
constexpr std::uint32_t kApiVersionPeriodMs = 1000;
// MSP_BOXIDS (#176): the box list only changes when the FC reboots with a new
// configuration, so 1 Hz is enough; it is also forgotten after kFcLostMs of
// silence (a reboot), so an old list is never matched with a new STATUS.
constexpr std::uint32_t kBoxIdsPeriodMs = 1000;
// FC_TELEMETRY (#236): rangefinder, motors, altitude estimate, the RC the FC
// uses and debug[], 10 Hz each, the rate FC_TELEMETRY is sent at.
constexpr std::uint32_t kRangePeriodMs = 100;
constexpr std::uint32_t kMotorPeriodMs = 100;
constexpr std::uint32_t kAltitudePeriodMs = 100;
constexpr std::uint32_t kRcReadPeriodMs = 100; // MSP_RC, not MSP_SET_RAW_RC
constexpr std::uint32_t kDebugPeriodMs = 100;
// MSP poll budget (#252, #236). The FC's MSP port is served once per SERIAL
// task pass: serial_update_rate_hz = 500 on the drone (diff_all 2026-12-09),
// so an exchange takes about 0.5 ms (request) + up to 2 ms (the next pass) +
// up to 4 ms (the longest reply, MSP_RC with 18 channels, 42 bytes at
// 115200 baud): ~3-6 ms. Per second: RC 50 + attitude 25 + status 5 +
// analog 5 + API version 1 + box list 1 + the five 10 Hz polls 50 = 137
// exchanges, worst case 137 * 6 ms = ~0.82 s of the UART's second, and
// ~4 kB/s each way of its 11.5 kB/s. RC still goes ahead of every poll. At
// the default 100 Hz (an exchange ~19 ms, #252) only ~52 fit: RC takes most
// slots, the urgent status and box list keep override_state() known, and the
// other polls get the slots left in turn (most overdue first).
// override_state() needs an MSP_STATUS younger than this (polled at 5 Hz).
constexpr std::uint32_t kOverrideStatusMaxAgeMs = 500;
// #252: Betaflight answers MSP once per SERIAL task pass (100 Hz by default),
// so each exchange takes ~19 ms on the drone and RC at 50 Hz can take every
// slot.
// A due MSP_STATUS poll goes before the next RC when the last status is this
// old, so override_state() stays known. Worst case: 300 ms, plus one RC in
// flight that times out (kReplyTimeoutMs) and its drain (kDrainMs), plus the
// status reply (kReplyTimeoutMs): 300 + 50 + 50 + 50 = 450 ms, under
// kOverrideStatusMaxAgeMs. It delays that RC by one exchange (~19 ms).
constexpr std::uint32_t kStatusUrgentAgeMs = 300;
// #252: likewise a due MSP_BOXIDS poll when the list is this old, so it is read
// again long before kMaxValueAgeMs forgets it (override_state() needs it).
constexpr std::uint32_t kBoxIdsUrgentAgeMs = 5000;
// #252: a status or box list request that failed (timeout, error reply or a
// reply that does not decode) is retried at once as urgent: one lost reply
// must not leave the status stale. From the second failure in a row it waits
// before it is urgent again, kUrgentBackoffFirstMs and then twice as long per
// failure, up to kUrgentBackoffMs: 2nd 400 ms, 3rd 800 ms, 4th 1.6 s,
// 5th 3.2 s, 6th and later 5 s. A failed urgent request costs RC a gap (a
// timeout and a drain, ~100 ms), which breaks the 1 s of RC acks ARM and
// RESUME need (#188), so an FC that never answers it costs that at most once
// every 5 s. A good reply ends the run of failures.
constexpr std::uint32_t kUrgentBackoffFirstMs = 400;
constexpr std::uint32_t kUrgentBackoffMs = 5000;
constexpr std::uint32_t kReplyTimeoutMs = 50;
// After a timeout, nothing is sent for this long and any reply that arrives is
// dropped, so a late reply that comes within the drain window is never taken as
// the answer to a newer request. Replies are matched by command ID only: one
// more than 100 ms late (the FC answers in ~3 ms) could still be.
constexpr std::uint32_t kDrainMs = kReplyTimeoutMs;
// A value older than this is forgotten (has_* false), so an old "disarmed"
// can never look fresh again when millis() wraps after 49.7 days.
constexpr std::uint32_t kMaxValueAgeMs = 10000;
// The FC counts as lost when no reply to a request came for this long (#179,
// proposal D1). A healthy FC answers ~137 times a second (an RC ack every
// 20 ms plus the polls, #236), so this is over 20 missed replies in a row.
constexpr std::uint32_t kFcLostMs = 250;
// #188 (BrunoBMFT, review of #183): the FC counts as back only after replies
// without a timeout for this long, so a half-answering FC cannot flap
// LOST / RESTORED.
constexpr std::uint32_t kFcRestoredMs = 250;
// #188: ARM and RESUME need MSP_SET_RAW_RC acknowledged ('>', not '!') with no
// RC timeout for this long, the last ack under kFcLostMs old. An ack only shows
// that Betaflight received the frame: the radio still wins.
constexpr std::uint32_t kRcStableMs = 1000;
// #188: RC acks count as continuous only with gaps under this (RC is 50 Hz, an
// ack every ~20 ms); a longer gap starts the 1 s again.
constexpr std::uint32_t kRcMaxGapMs = 100;

// The latest value of each poll and when it arrived (`*_ms`). A value never
// received has `has_*` false. (Named FcValues since #236: FcTelemetry is the
// FC_TELEMETRY message, messages.hpp.)
struct FcValues {
  bool has_attitude;
  std::uint32_t attitude_ms;
  msp::Attitude attitude;
  bool has_status;
  std::uint32_t status_ms;
  msp::Status status;
  bool has_analog;
  std::uint32_t analog_ms;
  msp::Analog analog;
  bool has_api_version; // an MSP_API_VERSION reply arrived
  std::uint32_t api_version_ms;
  std::uint8_t api_major; // 1.46 on 4.5.1
  std::uint8_t api_minor;
  // #236, for FC_TELEMETRY
  bool has_range;
  std::uint32_t range_ms;
  msp::Rangefinder range;
  bool has_altitude;
  std::uint32_t altitude_ms;
  msp::Altitude altitude;
  bool has_rc;
  std::uint32_t rc_ms;
  msp::RcChannels rc;
  bool has_motors;
  std::uint32_t motors_ms;
  msp::Motors motors;
  bool has_debug;
  std::uint32_t debug_ms;
  msp::Debug debug;
};

// STATE.override_active (spec §3.1, #176). Only kOn means the FC takes the
// ESP's RC channels.
enum class OverrideState : std::uint8_t {
  kOff = 0,
  kOn = 1,
  // Not known: box list not read yet, MSP OVERRIDE not in it (Betaflight's
  // msp_override_channels_mask is 0), or no MSP_STATUS for 500 ms.
  kUnknown = 2,
};

struct FcCounters {
  std::uint32_t requests;
  std::uint32_t replies;      // replies to the request in flight
  std::uint32_t timeouts;     // no reply within kReplyTimeoutMs
  std::uint32_t bad_checksum; // frames dropped by the parser
  std::uint32_t too_long;
  std::uint32_t error_replies; // '!' from the FC
  std::uint32_t unexpected;    // a reply nobody asked for, or undecodable
  std::uint32_t rc_sent;       // MSP_SET_RAW_RC frames written
  std::uint32_t rc_replaced;   // RC replaced by a newer one before it was sent
};

class FcLink {
public:
  FcLink();

  // Writes the next due request into `out` when none is in flight. Returns
  // its size, or 0 when nothing is due (or out_cap is too small). Call it
  // every loop and write the bytes to the UART.
  std::size_t poll(std::uint32_t now_ms, std::uint8_t *out,
                   std::size_t out_cap);

  // The RC channels (AETR) to send as MSP_SET_RAW_RC, ahead of every poll
  // except an urgent status or box list poll (#252).
  // Only the latest set is kept: one not sent yet is replaced (rc_replaced).
  // The firmware calls it at 50 Hz with what sd::Link::fc_output() returns.
  void set_rc(const std::uint16_t channels[msp::kRcChannels]);
  // Nothing to send (sd::Link::fc_output() returned false).
  void stop_rc();

  // The FC answered MSP_API_VERSION within kMaxValueAgeMs.
  bool fc_ready() const { return telemetry_.has_api_version; }

  // A reply to one of our requests came less than kFcLostMs ago. An error
  // reply ('!') counts: the FC is there and answering. A reply nobody asked
  // for does not.
  bool fc_alive(std::uint32_t now_ms) const {
    return any_reply_ && now_ms - last_reply_ms_ < kFcLostMs;
  }
  // When the last reply to one of our requests came; has_reply() is false
  // before the first one and after kMaxValueAgeMs of silence (FC_HEALTH).
  bool has_reply() const { return any_reply_; }
  // #188 rule 3: alive with hysteresis. Once up, the FC stays up until
  // fc_alive() turns false (kFcLostMs of silence); once down, it comes back
  // only after kFcRestoredMs of replies with no timeout in between. Pass the
  // previous answer as `was_up`.
  bool fc_up(bool was_up, std::uint32_t now_ms) const;
  // #188 rules 1 and 2: the FC has acknowledged RC continuously (no RC timeout
  // or '!' reply, no gap of kRcMaxGapMs) for at least kRcStableMs, the last
  // ack under kRcMaxGapMs old.
  bool rc_accepted(std::uint32_t now_ms) const;
  std::uint32_t last_reply_ms() const { return last_reply_ms_; }

  // Feed every byte read from the UART.
  void on_byte(std::uint8_t byte, std::uint32_t now_ms);

  const FcValues &telemetry() const { return telemetry_; }
  const FcCounters &counters() const { return counters_; }

  // True if an MSP_STATUS arrived less than `max_age_ms` ago. The OTA gate of
  // ADR-024 needs a fresh "disarmed" (500 ms).
  bool status_fresh(std::uint32_t now_ms, std::uint32_t max_age_ms) const;

  // Is Betaflight's MSP OVERRIDE mode on (#176, REQ-SAF-007)?
  OverrideState override_state(std::uint32_t now_ms) const;
  // The box list was read: override_box() is the position of MSP OVERRIDE in
  // it, or -1 if the FC does not have that box.
  bool has_boxes() const { return has_boxes_; }
  int override_box() const { return box_pos_[kOverrideSlot]; }

  // FC_TELEMETRY.modes (#236): kModeArmed from MSP_STATUS bit 0, the other
  // kMode* bits from the MSP_STATUS flight mode flags at the positions the
  // box list gives (like override_state()). A bit is 0 when its box is not in
  // the list, the list is not read, or the status comes from before it. No
  // freshness check: FC_TELEMETRY.max_age_ms tells how old the status is.
  std::uint8_t modes() const;
  // The FC_TELEMETRY payload (spec v1.7, #236) from the latest values.
  FcTelemetry fc_telemetry(std::uint32_t now_ms) const;

private:
  struct Poll {
    std::uint8_t cmd;
    std::uint32_t period_ms;
    std::uint32_t last_sent_ms;
    bool sent_once;
    // #252: failed requests of this kind in a row (timeout, error reply or
    // a reply that does not decode) and when the last one failed. A good
    // reply sets failures back to 0. See kUrgentBackoffMs.
    std::uint8_t failures;
    std::uint32_t failed_ms;
  };

  void on_reply(const msp::Reply &reply, std::uint32_t now_ms);
  void on_box_ids(const msp::Reply &reply, std::uint32_t now_ms);
  // A box's position in the list read last, from the same boot as the latest
  // MSP_STATUS, is on.
  bool box_on(std::size_t slot) const;
  void forget_boxes();
  void expire(std::uint32_t now_ms);
  bool any_poll_due(std::uint32_t now_ms) const;
  // #252: the due poll that goes before RC (status, then the box list), or
  // nullptr.
  Poll *urgent_poll(std::uint32_t now_ms);
  // The most overdue due poll (a poll never sent first), or nullptr.
  Poll *most_overdue_poll(std::uint32_t now_ms);
  // The poll of command `cmd`, or nullptr (RC is not a poll).
  Poll *find_poll(std::uint8_t cmd);
  // #252: count a failed request of command `cmd` / end its run of failures.
  void note_failure(std::uint8_t cmd, std::uint32_t now_ms);
  void note_success(std::uint8_t cmd);
  // #252: how long a poll with `failures` failures in a row waits before it
  // can be urgent again (0: at once).
  static std::uint32_t urgent_backoff_ms(std::uint8_t failures);

  Poll polls_[10];
  bool rc_pending_ = false;
  bool poll_first_ = false; // an RC timed out: let one due poll go next
  std::uint16_t rc_[msp::kRcChannels] = {};
  msp::Parser parser_;

  bool in_flight_ = false;
  bool any_reply_ = false; // expired with the values (kMaxValueAgeMs)
  std::uint32_t last_reply_ms_ = 0;
  // #188: replies with no timeout since alive_since_ms_; RC acks with no RC
  // timeout or error since rc_since_ms_.
  bool alive_run_ = false;
  std::uint32_t alive_since_ms_ = 0;
  bool rc_run_ = false;
  std::uint32_t rc_since_ms_ = 0;
  std::uint32_t last_rc_ack_ms_ = 0;
  bool draining_ = false;
  std::uint32_t drain_ms_ = 0;
  std::uint8_t in_flight_cmd_ = 0;
  std::uint32_t in_flight_ms_ = 0;
  // #176: the box list, read page by page (32 boxes each).
  bool has_boxes_ = false;
  std::uint32_t boxes_ms_ = 0;
  // When the current list was first read: a STATUS older than this may come
  // from before an FC reboot and is never matched with it.
  std::uint32_t boxes_since_ms_ = 0;
  // #236: the boxes looked up in the list (permanent IDs in fc_link.cpp, in
  // slot order) and their positions (-1: not in the list). pending_pos_
  // collects the pages of the list being read; box_pos_ is the last list read
  // to its end.
  static constexpr std::size_t kTrackedBoxes = 5;
  static constexpr std::size_t kOverrideSlot = 0;
  static constexpr std::size_t kAngleSlot = 1;
  static constexpr std::size_t kAltHoldSlot = 2;
  static constexpr std::size_t kPosHoldSlot = 3;
  static constexpr std::size_t kFailsafeSlot = 4;
  int box_pos_[kTrackedBoxes] = {-1, -1, -1, -1, -1};
  int pending_pos_[kTrackedBoxes] = {-1, -1, -1, -1, -1};
  std::uint8_t box_page_ = 0; // the page the next MSP_BOXIDS asks for
  FcValues telemetry_ = {};
  FcCounters counters_ = {};
};

} // namespace sd
