// Огледало на studio/pracing_mr/shm.py. Little-endian, 48 байта (версия 2: + actions).
#pragma once
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <string>

namespace pracing {

constexpr uint32_t kMagic = 0x314D5250;  // 'PRM1'
constexpr uint32_t kVersion = 2;
constexpr uint32_t kFlagInCar = 1u << 0;      // играчът е в колата (Studio чете телеметрията на играта)
constexpr uint32_t kFlagGameKnown = 1u << 1;  // 10.12: позната игра; без kFlagInCar воланът, ръцете и каската не се рисуват
// Име на споделената памет (Windows named file mapping, сесията на потребителя). Огледало на shm.SHM_NAME.
constexpr const wchar_t* kShmName = L"PRacingMR.Shared.v1";
// PRACING_SHM_NAME (ако е зададена) замества името: тестовете ползват собствено, за да не им пречи пуснато Studio.
inline std::wstring ShmName() {
  wchar_t* v = nullptr;
  size_t len = 0;
  std::wstring name = kShmName;
  if (_wdupenv_s(&v, &len, L"PRACING_SHM_NAME") == 0 && v && v[0]) name = v;
  std::free(v);
  return name;
}
// Индекси на обекти във visible_mask. Огледало на shm.OBJ_*.
constexpr unsigned kObjWheel = 0;
constexpr unsigned kObjHands = 1;
constexpr unsigned kObjShifter = 2;  // 26.12
constexpr unsigned kObjButtonBox = 3;  // 27.12
constexpr unsigned kObjLegs = 4;  // 27.12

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
  uint32_t actions;  // битове на действията (actions.h), чиито бутони са натиснати (Studio чете уредите)
  uint32_t gear;     // 26.12 (беше резерв, 0): включената предавка: 0 = никоя, 1..6, 7 = задна, 8 = няма избран лост (shifter.h)
};
#pragma pack(pop)
static_assert(sizeof(ShmBlock) == 48, "ShmBlock layout must match Python (48 bytes)");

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

// Стабилно копие от споделена памет, в която друг процес пише (seqlock): seq е четно и същото преди и след копирането.
inline bool ReadShmStable(const void* view, ShmBlock* out, int attempts = 8) {
  for (int i = 0; i < attempts; ++i) {
    ShmBlock b;
    if (!ParseShm(view, sizeof(ShmBlock), &b)) continue;
    std::atomic_thread_fence(std::memory_order_acquire);
    uint32_t seq = *reinterpret_cast<const volatile uint32_t*>(static_cast<const char*>(view) + 8);
    if (seq == b.seq) {
      *out = b;
      return true;
    }
  }
  return false;
}

inline bool IsVisible(const ShmBlock& b, unsigned index) {
  return index < 64 && ((b.visible_mask >> index) & 1u);
}

}  // namespace pracing
