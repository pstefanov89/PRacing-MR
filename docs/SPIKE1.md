# Spike 1: chroma key меш на волана от OpenXR слоя (ръчна проверка)

Цел: истинският волан да се вижда в играта през 3D меш в цвета на ключа, който Virtual Desktop пробива до пасстру.

## Резултати досега (AC, VDXR, 2026-11-23)
- Слоят се зарежда в AC (CSP, D3D11), закотвя се в STAGE, VDXR приема допълнителния projection слой.
- VD пробива цвета (128, 0, 128) до камерите. По ръба остава **тънка розова линия** (компресията на VD смесва цвета
  на ключа със съседните пиксели). Пробвано без ефект: антиалиасинг MSAA 4x, рамка (тъмна или в допълващ цвят),
  quad слой вместо projection. Отворено: в стария Python овърлей през OpenKneeboard линия нямаше.
- Swapchain-ът трябва да е **sRGB**: с UNORM VDXR чете стойностите като линейни и ключът излиза розов, без пасстру.

## Меш на волана
Силуетът е от снимката в стария проект (`studio/pracing_mr/assets/wheel_mclaren_gt3.png`). Генериране:
```
conda activate pracing-mr
pracing-mesh --width-mm 300 --depth-mm 40 --margin-mm 3
```
Записва `%LOCALAPPDATA%\PRacing-MR\wheel.obj`. `--width-mm` е реалната ширина на волана (външен ръб на грип до
външен ръб на грип), `--margin-mm` е запасът около силуета. Без `wheel.obj` слоят рисува тестов квадрат и пръстен.

## Клавиши (Shift = по-фина стъпка)
| Клавиш | Действие |
|---|---|
| Ctrl+Alt+M | показва/скрива волана |
| Ctrl+Alt+C | слага волана 60 см пред главата, 25 см надолу |
| Ctrl+Alt+стрелки | ляво/дясно/горе/долу, 5 мм (1 мм) |
| Ctrl+Alt+PgUp/PgDn | към пилота / от пилота, 5 мм (1 мм) |
| Ctrl+Alt+Home/End | наклон, 1° (0.2°) |
| Ctrl+Alt+Insert/Delete | завъртане около вертикалата, 1° (0.2°) |
| Ctrl+Alt+R | презарежда `wheel.obj` (след нов `pracing-mesh`, без рестарт на играта) |
| Ctrl+Alt+A | антиалиасинг вкл./изкл. |

Ctrl+Shift+F9/F10 са заети от nextlevelfps. Позата се пази в `%LOCALAPPDATA%\PRacing-MR\wheel_pose.txt` и се зарежда
при следващо пускане. Лог: `%LOCALAPPDATA%\PRacing-MR\layer.log` (нов при всяко пускане на игра).

## Билд (нужен е C++ workload във VS Build Tools)
```
cmake -S layer -B build
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```
Резултат: `build\Release\XR_APILAYER_PRACINGLAB.dll` + `.json`. Докато играта работи, DLL-ът е заключен.

## Инсталация (PowerShell като администратор)
```
.\layer\tools\install_layer.ps1          # регистрира build\Release\...json
.\layer\tools\install_layer.ps1 -Uninstall
```
Временно изключване без деинсталация: `DISABLE_XR_APILAYER_PRACINGLAB=1` в средата на играта.

## Проверка
1. Virtual Desktop: Streaming -> VR Passthrough: chroma key, цвят (128, 0, 128).
2. Играта в OpenXR режим, в кокпита. Ctrl+Alt+C, после стрелки/PgUp/PgDn/Home/End, докато мешът легне върху волана.
3. Какво да се запише:
   - Колко точно силуетът покрива волана (ширина, височина, отворите за ръцете).
   - Стабилност: стои ли мешът на място при движение на главата (няма плуване спрямо пасстру).
   - Рецентриране в играта и в Quest: мести ли се мешът спрямо стаята.
   - OpenKneeboard: над или под нашия слой е.
4. Изпрати `layer.log` и снимка/видео от хедсета.

## Ако играта не тръгне или мешът липсва
- Виж `layer.log`: има ли `negotiated`, `instance for ...`, `wheel mesh: ...`, `ready`, `first frame with our layer`.
- Ред `xrEndFrame rejected our layer` = runtime-ът отказва слоя; останалото работи без него.
- Деинсталирай с `-Uninstall`; играта трябва да е както преди.
