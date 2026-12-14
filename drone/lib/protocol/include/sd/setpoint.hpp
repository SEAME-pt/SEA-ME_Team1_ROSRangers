#pragma once

#include <cstddef>
#include <cstdint>

namespace sd {

// SETPOINT (0x60) payload, spec §3.
struct Setpoint {
  std::uint8_t mode;     // 0 neutral, 1 attitude
  std::int16_t roll;     // -1000..1000
  std::int16_t pitch;    // -1000..1000
  std::int16_t yaw_rate; // -1000..1000
  std::int16_t throttle; // 0..1000
  std::uint8_t flags;    // kSetpointFlag* bits (spec v1.7); others reserved
};

// SETPOINT.flags bit 0 (spec v1.7, #236): Betaflight ALTHOLD + POS HOLD on.
// The other bits are reserved: sent as 0, ignored.
constexpr std::uint8_t kSetpointFlagHold = 1U << 0;

constexpr std::size_t kSetpointSize = 10;
constexpr std::size_t kRcChannels = 8;
constexpr std::uint16_t kRcMin = 1000;
constexpr std::uint16_t kRcMid = 1500;
constexpr std::uint16_t kRcMax = 2000;
// AUX3 (SC on the radio) holds ALTHOLD (box 3) and POS HOLD (box 11), range
// 1700-2100 on the FC: kRcMax turns both on, kRcMid leaves them off (#236).
constexpr std::size_t kRcHoldChannel = 6;
constexpr std::uint16_t kRcHoldOn = kRcMax;
constexpr std::uint16_t kRcHoldOff = kRcMid;

// Writes kSetpointSize bytes. Returns kSetpointSize, or 0 if `out` is null or
// out_cap is too small.
std::size_t encode_setpoint(const Setpoint &sp, std::uint8_t *out,
                            std::size_t out_cap);

// Reads a payload of exactly kSetpointSize bytes. Values are not range-checked
// here.
bool decode_setpoint(const std::uint8_t *payload, std::size_t len,
                     Setpoint &out);

// Spec §4 rule 4 and §5: clamps and maps to MSP_SET_RAW_RC channels in AETR
// order [roll, pitch, throttle, yaw, aux1..aux4]. -1000..1000 -> 1000..2000 us,
// throttle 0..1000 -> 1000..2000 us. AUX3 (kRcHoldChannel) is kRcHoldOn when
// flags has kSetpointFlagHold, else kRcHoldOff; the other aux channels are
// always 1500 (AUX1 arm and AUX4 takeover are outside the override mask, the
// FC ignores them). `mode` is not used here: deciding what a neutral or stale
// setpoint sends is the link state machine's job (#102).
void setpoint_to_rc(const Setpoint &sp, std::uint16_t channels[kRcChannels]);

} // namespace sd
