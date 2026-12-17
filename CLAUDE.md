# PRacing MR: контекст за Claude Code

Прочети първо `PROJECT.md` (раздел 0 = актуален статус и решения), после `docs/SPIKE0_RESULT.md`.

## Накратко
3D mixed reality за симрейсинг на Quest 3 (Virtual Desktop, runtime VDXR): истинският волан се вижда в играта чрез 3D меш в цвят на
chroma key (магента), който Virtual Desktop пробива до пасстру. VDXR няма XR_FB_passthrough (проверено).
Две части: `layer/` (C++ OpenXR API layer, D3D11; D3D12 игри през D3D11On12 от 16.12), `studio/` (Python пакет `pracing_mr`). Приложението за очилата
(`scanner/`, Unity) е спряно на 03.12 и на 09.12 е преместено в `..\PRacing-MR-archive-2026-12-09\` (заедно със
`studio/tools/scan_proto` и старите сканове от кеша). Снимките за скана: `photos/` (в .gitignore).

## Правила
- Всичко, което може да е unit тест, е unit тест. Тест, който се променя, за да мине, се обяснява в коментар (какво е измерено).
- Форматът на shared memory е в `studio/pracing_mr/shm.py` и `layer/include/pracing/shm_layout.h`; при промяна се регенерира
  `tests_golden/shm_v2.bin` (`python studio/tests/test_shm.py --regen`).
- Версията е в `VERSION` и `studio/pracing_mr/__init__.py` (има тест за съвпадение).
- Файлове за Windows PowerShell да са ASCII или UTF-8 с BOM (Windows PowerShell 5.1 чупи кирилицата без BOM).
- MSVC: `/utf-8` е включен в CMake (в коментарите има кирилица).
- CI и релийзът са в `.github/workflows/` (от 11.12; до тогава стояха в `github-workflows/`). Релийз: при мърджнат PR в main
  с нова версия във `VERSION` (или Actions -> Release -> Run workflow).

## Среда на потребителя
Windows, Miniconda (препоръчана conda среда), Git Bash и PowerShell. C++ workload във VS Build Tools трябва да се инсталира преди Spike 1.
Игри: iRacing, Assetto Corsa (CSP OpenXR), AMS2 (OpenComposite). База Fanatec, волан с корпус McLaren GT3.

## Текущо състояние
**Най-новото (27.11): PROJECT.md, раздел 0, „ПРОДЪЛЖИ ОТТУК“** (съветник за скан на волана, 3D от снимки, меню и
водач в очилата, лиценз, профили за полето; какво не е пробвано и какво следва). Отговорите на потребителя: на български.

### По-старо (v0.9.0)
Слоят (`layer/src`) рисува 3D меша на волана в цвета на ключа и го върти по ъгъла от Studio (споделена памет).
Рисува и ръцете от XR_EXT_hand_tracking (`hand_mesh.h`; слоят сам включва разширението): в цвета на ключа
(истинските от камерата) или силует като на Quest (`mode silhouette`).
Черна рамка, където играта не рисува (`fov_border.h`); alpha флагът на слоя на играта се маха.
Намалено поле на играта от слоя (`fov_crop.h`, `fov.ini`) вместо FOV Tangent във VD (пести GPU, рамката е черна);
картината на играта се композира в нашия слой (VDXR не спазва полето в слоя на играта). Качество: `layer.ini`.
Действия: клавиши `bindings.ini` (слоят) + бутони от уредите (Studio -> ShmBlock.actions, памет v2).
Каска (`helmet.h`, `helmet.rgba`) най-отгоре; отворът ѝ може да е полето на играта (`fov.ini window`).
17.12: файловете с настройки са `.ini` (`[секция]`, `ключ = стойност`; `ini.h`/`ini.py`); старите `.txt` ги пренасят
и Studio (`migrate.py`), и слоят (`legacy_files.h`) при старт. Golden файловете са `tests_golden/*.ini`.
Studio е на английски (10.12); вид „Pit Wall“ (тъмно, меню отляво, оранжев акцент, като сайта на потребителя): `studio/pracing_mr/theme.py`.
11.12: страници Cockpit view (карта на рига + панел на обекта, `cockpit.py`), Image & performance, Controls, Test drive (`docs/STUDIO.md`).
PRacingXR (v0.11.2, слой `XR_APILAYER_PRACINGLAB`): Studio инжектира слоя (копие в `%LOCALAPPDATA%\PRacing-MR\PRacingXR` + HKLM, `layer_install.py`);
от 12.12 Studio сам обновява старото копие (`layer_install.refresh_copy`, при затворена игра); преди трябваше „Re-inject“.
Докато играта държи DLL-а: билд в `build_check` и `PRACING_BUILD_DIR=build_check/Release` за тестовете на стенда. Работят с очилата при включено
Forward tracking data to PC във VD.
Studio (`studio/pracing_mr/gui.py`, `pracing-studio`) чете оста, калибрира, внася готов 3D модел (`model_import.py`:
мащаб, изглаждане, ореол), мести позата. 10.12: правенето на модел (съветник, скан, силует), лицензът, каската в Studio,
„Обратна посока“ и „Центрирай“ са махнати; кодът е в `..\PRacing-MR-archive-2026-12-10\`. Слоят още рисува каска, ако има `helmet.rgba`.
Как се ползва и проверява: `docs/STUDIO.md`. Отворено: розов ръб; проверка с истинския волан; виртуалните ръце с очилата.
Python тестовете се пускат в conda среда `pracing-mr`; CMake е в `C:\Program Files\CMake\bin`.
Компилирано Studio (Nuitka) + инсталация + портабъл: `packaging/build_studio.ps1`, `packaging/studio.iss` (`docs/STUDIO.md`, края).
Studio вече е без OpenCV (10.12).
Unity: `C:\Program Files\Unity\Hub\Editor\6000.6.10f1\Editor\Unity.exe` (batchmode; C# тестове: `-runTests -testPlatform EditMode`).
Тестове: едно пускане плюс проверка по друг начин (стенд, картинка, гранични случаи), не едно и също 3 пъти.
Докато играта работи, DLL-ът на слоя е заключен (билдът пада на link).
Тестовете на стенда ползват собствено име на споделената памет (`PRACING_SHM_NAME`): пуснато Studio не им пречи.
Без живо Studio (данни до 3 s) слоят не рисува волан, ръце и каска (само рязането на полето): стендът пуска `FakeStudio`
по подразбиране (`Harness(studio=False)` = без Studio). Какво чака проба от потребителя: `docs/PROBA.md`.
