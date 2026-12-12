# PRacing MR

**Your real wheel and hands, inside the game.** Mixed reality for sim racing on Quest 3, built especially for sim
racers.

PRacing MR shows your real steering wheel and your real hands in VR while the game is all around you. It draws a 3D
model of your wheel in the chroma key colour of Virtual Desktop, so the headset cameras show through exactly where
the wheel is. The model turns with your wheel, so what you see is the real wheel in your real hands, not a virtual
copy.

Download and news: **[pracinglab.com](https://www.pracinglab.com/)**

## What you need

- Meta Quest 3 and [Virtual Desktop](https://www.vrdesktop.net/) with its OpenXR runtime (VDXR)
- Windows PC and a wheel base that Windows sees as a game controller
- An OpenXR game. Tested in **iRacing** and **Assetto Corsa**, lap after lap
- A 3D model of your own wheel (OBJ, GLB, glTF, STL, PLY or OFF), for example from a 3D scan or the maker's CAD file

## Features

- **Your wheel, live:** the model follows the wheel angle from the base and turns with the real wheel.
- **Your hands:** from the headset's hand tracking, either the real hands from the cameras or a Quest-style
  silhouette.
- **Recenter like in the game:** sit, press Recenter, and the wheel comes back to its place, also after the headset
  was taken off. Put it on the same wheel button you use to recenter the game.
- **Image and performance:** crop the game's field of view to save GPU, emulate eye tracking for foveated rendering
  in iRacing, set antialiasing for the wheel and hands.
- **Controls:** every action on a keyboard key or a button on your wheel or button box.

Coming next: button box, shifter, keyboard and mouse that show up when your hand comes near, a window to your legs
and pedals, and a test drive cockpit to set everything up without a game.

## Getting started

1. Install **PRacing MR Studio** from [pracinglab.com](https://www.pracinglab.com/) and open it.
2. Press **Inject PRacingXR**. Windows asks for admin once. Games load the layer the next time they start.
3. **Cockpit view → Wheel → Input:** choose your wheel base and its steering axis, and set lock-to-lock as on the
   base.
4. **Cockpit view → Wheel → Model:** choose your wheel's 3D file, set its outer diameter and check the preview.
   Then press **Save to game**.
5. In **Virtual Desktop**:
   - turn on passthrough with the **chroma key** colour R 128, G 0, B 128;
   - keep the key tolerance low;
   - set FOV Tangent to 100 %;
   - for hands, turn on *Settings → Streaming → Advanced Options → Forward tracking data to PC*.
6. Start the game and sit in your driving position. Press **Ctrl+Alt+C** to place the wheel in front of you, then
   move it onto the real one with the arrow keys or from **Cockpit view → Wheel → Position**.
7. Later, sit the same way and press **Recenter** (**Ctrl+Alt+Space**) whenever the wheel is off.

Studio must be running while you drive: it sends the wheel angle to the game.

## Default keys

| Keys | Action |
|---|---|
| Ctrl+Alt+Space | Recenter: wheel back to your seat |
| Ctrl+Alt+C | Place the wheel in front of you |
| Ctrl+Alt+Arrows, PageUp/PageDown | Move the wheel (with Shift: finer steps) |
| Ctrl+Alt+Home/End, Insert/Delete | Tilt / turn the wheel |
| Ctrl+Alt+M | Show / hide the wheel |
| Ctrl+Alt+H | Show / hide the hands |
| Ctrl+Alt+V | Hands: real / silhouette |
| Ctrl+Alt+B | Black border on / off |
| Ctrl+Alt+P | Pause the whole layer |

All of them can be changed, or put on wheel buttons, in Studio under **Controls**.

## If something is off

The layer writes what it does to `%LOCALAPPDATA%\PRacing-MR\layer.log`. Please attach this file when you
[report a problem](https://github.com/pstefanov89/PRacing-MR/issues).

## For developers

The project has two parts that talk through shared memory:

| Folder | What |
|---|---|
| `layer/` | OpenXR API layer in C++ (D3D11): draws the wheel and hands in the key colour, crops the field of view |
| `studio/` | PRacing MR Studio in Python (PySide6): wheel input, model import, settings, layer install |
| `packaging/` | Nuitka build, Inno Setup installer, portable zip |
| `tests_golden/` | Files shared by the Python and C++ tests |

```
pip install -e "./studio[ui,dev]"
python -m pytest studio
cmake -S layer -B build && cmake --build build --config Release && ctest --test-dir build -C Release
```

On Windows the tests also run both parts together. `layer_harness.exe` is a fake OpenXR runtime that loads the real
layer DLL, while the Python tests drive Studio and check the pixels. If you change the shared memory layout in
`studio/pracing_mr/shm.py`, change `layer/include/pracing/shm_layout.h` too and run
`python studio/tests/test_shm.py --regen`.

Build the Windows app with `packaging\build_studio.ps1` (details in [docs/STUDIO.md](docs/STUDIO.md)). The version
is in `VERSION` and `studio/pracing_mr/__init__.py`: raise both together.

## Code signing policy

Windows builds (the installer, `PRacingStudio.exe` and the layer `XR_APILAYER_PRACINGLAB.dll`) are meant to be
signed. Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
[SignPath Foundation](https://signpath.org/). *(Until the signing is approved, the builds are not signed yet.)*

- Every signed file is built from this repository by GitHub Actions (`.github/workflows/release.yml`); nothing built
  on a private computer is signed.
- Committers and reviewers: [Preslav](https://github.com/pstefanov89) (members of this repository).
- Approvers: [Preslav](https://github.com/pstefanov89). Each release signing is approved by hand.
- Only this project's own files are signed. Third-party files that ship with Studio (Python, Qt and the like) keep
  their own signatures or none.

**Privacy:** this program does not send any information to other networked systems unless the user asks for it,
with one exception: at start, Studio asks GitHub for the latest release number to tell you about an update (a plain
request to `api.github.com`, nothing about you or your PC is sent). The OpenXR layer makes no network connections.

## License

Free and open source under the GNU GPL v3 ([LICENSE](LICENSE)).

Made by Preslav at [PRacing Lab](https://www.pracinglab.com/).
