# Какво от стария проект (Python овърлей + OpenKneeboard) се преизползва

Прегледани файлове: README.md, overlay_main.py, control_main.py, IPCManager.py, shared_config.py,
SettingsManager.py, ImageProcessor.py, BaseOverlay.py, RectOverlay.py, ImageOverlay.py,
requirements.txt, settings.ini, Tabs/SteeringTab.py, Tabs/BindingsTab.py, Tabs/MainTab.py (само изброен).
Не са прочетени: ControlPanel.py, CircleOverlay.py, ColorPicker.py, ColorsTab.py.

## Запазваме (като идея или код)

| Старо | Ново място | Бележка |
|---|---|---|
| `IPCManager.py` + `shared_config.py` (UDP JSON, портове 5005/5006, status heartbeat) | `studio/ipc` | Подходящо за команди панел -> процеси. За ъгъл на волана на 90+ Hz ползваме shared memory към C++ слоя, не UDP. |
| `BaseOverlay.check_parent` (watchdog по parent PID) | `studio/` | Подпроцесите се затварят, ако панелът умре. |
| `SettingsManager.py` (QSettings ini) + `DEFAULT_SETTINGS` | `studio/profile` | Остава за настройки на приложението. Профилите на обекти (меш, поза, видимост) са JSON. |
| `Tabs/SteeringTab.py`: избор на устройство, steering lock (градуси) | `studio/ui` | Директно необходимо за калибриране нула и lock-to-lock. |
| `Tabs/BindingsTab.py` + захващане на бутони (pygame) | `studio/ui` | Хоткеи за показване/скриване на обекти и местене. Старите действия moveUp/Down/Left/Right стават нудж по осите на меша. |
| `ImageProcessor.py` (rembg премахване на фон + bbox) | `studio/recon` | Най-полезното: rembg дава маска на волана от кадър. Стъпка към силуети за visual hull. На машината вече има `~/.u2net` модел. |
| Nuitka билд, `environment.yml`, `.gitignore` | корен | Остават. |

## Изоставяме

- `RectOverlay.py`, `CircleOverlay.py`, `ImageOverlay.py`, `BaseOverlay.paintEvent`, `centerOnScreen` и всичко с QPainter: 2D овърлей.
- OpenKneeboard "Window Capture" и магента chroma key като основен път (остава само като резервен вариант на Spike 0).
- `pivotX/Y`, `rectWidth/Height`, `blend`, `opacity` в 2D смисъл.
- `pyopenxr`, `glfw`, `PyOpenGL` в requirements: засега не са нужни. pyopenxr може да се ползва по-късно за малък тест клиент на слоя.

## Предложено почистване (не е направено, чака потвърждение)

1. `git mv` на старите файлове в `legacy/`, за да остане историята и да не пречат.
2. Нова структура по PROJECT.md: `layer/`, `studio/`, `scanner/`, `assets/`, `tests/`.
3. `dist/` и `__pycache__/` са в .gitignore, не се качват. `nuitka-crash-report.xml` може да се изтрие.
