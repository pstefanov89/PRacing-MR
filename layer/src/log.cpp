#include "log.h"

#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <share.h>
#include <string>
#include <vector>
#include <algorithm>

#include "xr_common.h"

namespace pracing {

namespace {
std::mutex g_mutex;
FILE* g_file = nullptr;
bool g_tried = false;

int g_attempts = 0;
ULONGLONG g_next_try = 0;

constexpr int kKeepLogs = 10;

void KeepOldLog(const std::string& dir, const std::string& path) {
  WIN32_FILE_ATTRIBUTE_DATA fa;
  if (!GetFileAttributesExA(path.c_str(), GetFileExInfoStandard, &fa)) return;
  FILETIME local;
  SYSTEMTIME t;
  FileTimeToLocalFileTime(&fa.ftLastWriteTime, &local);
  FileTimeToSystemTime(&local, &t);
  std::string logs = dir + "\\logs";
  CreateDirectoryA(logs.c_str(), nullptr);
  char name[64];
  snprintf(name, sizeof(name), "\\layer-%04d%02d%02d-%02d%02d%02d.log", t.wYear, t.wMonth, t.wDay, t.wHour,
           t.wMinute, t.wSecond);
  CopyFileA(path.c_str(), (logs + name).c_str(), FALSE);
  // най-старите над kKeepLogs (имената се подреждат по време)
  std::vector<std::string> all;
  WIN32_FIND_DATAA fd;
  HANDLE h = FindFirstFileA((logs + "\\layer-*.log").c_str(), &fd);
  if (h == INVALID_HANDLE_VALUE) return;
  do all.push_back(fd.cFileName);
  while (FindNextFileA(h, &fd));
  FindClose(h);
  std::sort(all.begin(), all.end());
  for (size_t i = 0; i + kKeepLogs < all.size(); ++i) DeleteFileA((logs + "\\" + all[i]).c_str());
}

FILE* OpenLog() {
  if (g_file) return g_file;
  // Ако файлът е бил зает (напр. Studio точно го проверява), пак след малко; иначе цялата сесия остава без лог
  // (така стана с iRacing: втората инстанция не записа нито ред).
  if (g_tried && (g_attempts >= 20 || GetTickCount64() < g_next_try)) return nullptr;
  g_tried = true;
  ++g_attempts;
  g_next_try = GetTickCount64() + 250;
  char* base = nullptr;
  size_t len = 0;
  if (_dupenv_s(&base, &len, "LOCALAPPDATA") != 0 || !base) return nullptr;
  std::string dir = std::string(base) + "\\PRacing-MR";
  std::free(base);
  CreateDirectoryA(dir.c_str(), nullptr);
  std::string path = dir + "\\layer.log";
  // Нов файл при първото отваряне в процеса (една игра = един лог); повторно зареждане на слоя в същия процес
  // (iRacing: проба, после истинската инстанция) допълва. Другите могат да го четат, но не и да пишат: по това
  // Studio познава, че играта е пусната.
  // 09.12: предишният лог остава в layer.prev.log (иначе при срив и ново пускане логът на сринатата сесия се
  // губи). „Вече отворен в този процес“ е в променлива на средата: тя оцелява, ако loader-ът извади DLL-а и го
  // зареди пак (статичната променлива не оцелява и пробата на iRacing щеше да избута истинския лог).
  char mark[16] = {};
  bool opened = GetEnvironmentVariableA("PRACING_LAYER_LOG_OPEN", mark, sizeof(mark)) > 0;
  if (!opened) {
    // 09.12: и в logs\layer-ДАТА-ЧАС.log (по часа на последния запис), последните kKeepLogs: срив в iRacing,
    // после две пускания на AC, и логът на срива вече го нямаше
    KeepOldLog(dir, path);
    MoveFileExA(path.c_str(), (dir + "\\layer.prev.log").c_str(), MOVEFILE_REPLACE_EXISTING);
  }
  g_file = _fsopen(path.c_str(), opened ? "a" : "w", _SH_DENYWR);
  if (g_file) SetEnvironmentVariableA("PRACING_LAYER_LOG_OPEN", "1");
  return g_file;
}
}  // namespace

void CloseLog() {
  std::lock_guard<std::mutex> lock(g_mutex);
  if (g_file) fclose(g_file);
  g_file = nullptr;
  g_tried = false;  // следващ Log отваря пак (в същото копие на DLL-а: допълва)
  g_attempts = 0;
}

void Log(const char* fmt, ...) {
  char msg[1024];
  va_list args;
  va_start(args, fmt);
  vsnprintf(msg, sizeof(msg), fmt, args);
  va_end(args);

  SYSTEMTIME t;
  GetLocalTime(&t);
  char line[1100];
  snprintf(line, sizeof(line), "%02d:%02d:%02d.%03d [pracing] %s\n", t.wHour, t.wMinute, t.wSecond,
           t.wMilliseconds, msg);

  std::lock_guard<std::mutex> lock(g_mutex);
  OutputDebugStringA(line);
  if (FILE* f = OpenLog()) {
    fputs(line, f);
    fflush(f);
  }
}

}  // namespace pracing
