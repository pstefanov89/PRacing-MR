#pragma once

namespace pracing {
// Пише в %LOCALAPPDATA%\PRacing-MR\layer.log и в OutputDebugString. Безопасно от няколко нишки.
void Log(const char* fmt, ...);
// Затваря файла (при затваряне на инстанцията): ако loader-ът извади DLL-а от паметта и го зареди пак (iRacing:
// пробна инстанция, после истинската), иначе старият отворен файл пречи на новото копие да пише.
void CloseLog();
}  // namespace pracing
