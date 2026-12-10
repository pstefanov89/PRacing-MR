# PRacing MR

3D mixed-reality passthrough cutout на реалния волан за симрейсинг на Quest 3
(Virtual Desktop + OpenXR). Цел, архитектура и план: [PROJECT.md](PROJECT.md).
Старият 2D овърлей е в клона `legacy` (идеи за повторна употреба: docs/LEGACY_REUSE.md).

## Структура
| Папка | Какво | Тест |
|---|---|---|
| `studio/` | PC приложение Studio (Python, PySide6): волан, модел, позиция; реконструкция, лог приемник, деплой | `pytest studio` |
| `layer/` | C++ OpenXR API layer: 3D меш на волана в цвета на chroma key, върти се по ъгъла от Studio | `cmake` + `ctest` |
| `scanner/` | Unity проект за Quest (сега само LogForwarder.cs) | ръчно на хедсета |
| `tests_golden/` | Бинарни файлове, общи за Python и C++ тестове | |

## Стартиране
`run_studio.bat` или `pracing-studio`. Подробно: [docs/STUDIO.md](docs/STUDIO.md).

## Тестове
```
pip install -e "./studio[dev,mesh,ui]"
python -m pytest studio
cmake -S layer -B build && cmake --build build && ctest --test-dir build
```
На Windows след билда на `layer/` тестовете пускат и двете приложения заедно: `layer_harness.exe` е фалшив
OpenXR runtime, който зарежда истинския DLL на слоя, а Python тестът кара Studio (ъгъл, модел, поза) и проверява
пикселите (`studio/tests/test_layer_harness.py`). `shm_probe.exe` проверява споделената памет и часовника.

Ако промениш оформлението в `studio/pracing_mr/shm.py`, обнови и `layer/include/pracing/shm_layout.h`
и регенерирай: `python studio/tests/test_shm.py --regen`.

## CI/CD
- `ci.yml`: тестове на всеки push и PR (Python 3.10/3.12, C++ на Linux и Windows).
- `release.yml`: при мърджнат PR в `main` се чете `VERSION`; ако тагът `v<VERSION>` не съществува,
  се билдва (Windows: layer + wheel; Quest APK само ако `UNITY_BUILD=true` и има `UNITY_LICENSE`)
  и се създава GitHub Release. **Вдигай `VERSION` и `studio/pracing_mr/__init__.py` заедно** (има тест за съвпадение).

## Quest: деплой и логове
```
pracing-logsink
pracing-deploy scanner.apk --quest-ip 192.168.1.50
```
