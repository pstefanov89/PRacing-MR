# WheelXR

3D mixed-reality passthrough cutout на реалния волан за симрейсинг на Quest 3
(Virtual Desktop + OpenXR). Цел, архитектура и план: [PROJECT.md](PROJECT.md).
Старият 2D овърлей е в клона `legacy` (идеи за повторна употреба: docs/LEGACY_REUSE.md).

## Структура
| Папка | Какво | Тест |
|---|---|---|
| `studio/` | PC приложение (Python): профил, ъгъл на волана, реконструкция, лог приемник, деплой на Quest | `pytest studio` |
| `layer/` | C++ OpenXR API layer (сега: общ формат на shared memory + забавяне на ъгъла) | `cmake` + `ctest` |
| `scanner/` | Unity проект за Quest (сега само LogForwarder.cs) | ръчно на хедсета |
| `tests_golden/` | Бинарни файлове, общи за Python и C++ тестове | |

## Тестове
```
pip install -e "./studio[dev]" opencv-python-headless
python -m pytest studio
cmake -S layer -B build && cmake --build build && ctest --test-dir build
```
Ако промениш оформлението в `studio/wheelxr/shm.py`, обнови и `layer/include/wheelxr/shm_layout.h`
и регенерирай: `python studio/tests/test_shm.py --regen`.

## CI/CD
- `ci.yml`: тестове на всеки push и PR (Python 3.10/3.12, C++ на Linux и Windows).
- `release.yml`: при мърджнат PR в `main` се чете `VERSION`; ако тагът `v<VERSION>` не съществува,
  се билдва (Windows: layer + wheel; Quest APK само ако `UNITY_BUILD=true` и има `UNITY_LICENSE`)
  и се създава GitHub Release. **Вдигай `VERSION` и `studio/wheelxr/__init__.py` заедно** (има тест за съвпадение).

## Quest: деплой и логове
```
wheelxr-logsink
wheelxr-deploy scanner.apk --quest-ip 192.168.1.50
```
