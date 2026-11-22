// Огледало на studio/wheelxr/shm.py. Little-endian, 40 байта.
#pragma once
#include <cstdint>
#include <cstring>

namespace wheelxr {

constexpr uint32_t kMagic = 0x31525857;  // 'WXR1'
constexpr uint32_t kVersion = 1;
constexpr uint32_t kFlagInCar = 1u << 0;

#pragma pack(push, 1)
struct ShmBlock {
  uint32_t magic;
  uint32_t version;
  uint32_t seq;  // seqlock: нечетно = записът е в ход
  uint32_t flags;
  uint64_t timestamp_us;
  float angle_deg;
  float delay_ms;
  uint64_t visible_mask;
};
#pragma pack(pop)
static_assert(sizeof(ShmBlock) == 40, "ShmBlock layout must match Python (40 bytes)");

// Безопасно копиране + проверка. Връща false при грешен magic/version/размер или нестабилен seq.
inline bool ParseShm(const void* data, size_t size, ShmBlock* out) {
  if (size < sizeof(ShmBlock)) return false;
  ShmBlock b;
  std::memcpy(&b, data, sizeof(b));
  if (b.magic != kMagic || b.version != kVersion) return false;
  if (b.seq & 1u) return false;
  *out = b;
  return true;
}

inline bool IsVisible(const ShmBlock& b, unsigned index) {
  return index < 64 && ((b.visible_mask >> index) & 1u);
}

}  // namespace wheelxr
