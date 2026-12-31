# PRacing MR

**Your real wheel and hands, inside the game.** Mixed reality for sim racing on Quest 3, built especially for sim
racers.

PRacing MR shows your real steering wheel and your real hands in VR while the game is all around you. It draws a 3D
model of your wheel in the chroma key colour of Virtual Desktop, so the headset cameras show through exactly where
the wheel is. The model turns with your wheel, so what you see is the real wheel in your real hands, not a virtual
copy.

Download and news: **[pracinglab.com/en/pracing-mr](https://pracinglab.com/en/pracing-mr/)**

## What you need

- Meta Quest 3 and [Virtual Desktop](https://www.vrdesktop.net/) with its OpenXR runtime (VDXR)
- Windows PC and a wheel base that Windows sees as a game controller
- An OpenXR game. Tested in **iRacing** and **Assetto Corsa**, lap after lap. **Assetto Corsa EVO** (Direct3D 12)
  works since 0.14 and is still being tested
- A 3D model of your own wheel (OBJ, GLB, glTF, STL, PLY or OFF), for example from a 3D scan or the maker's CAD file,
  or a model someone already shared (**Wheel models...** in Studio)

## Features

- **Your wheel, live:** the model follows the wheel angle from the base and turns with the real wheel.
- **Wheel models from other people:** Studio shows the shared models with photos, downloads the ones you choose and
  keeps them, so you can switch between wheels. Your own wheels are in the same list, with your names and notes for them
  (the notes stay on your PC). **Share...** offers the chosen one to everyone.
- **Your hands:** from the headset's hand tracking, either the real hands from the cameras or a Quest-style
  silhouette; margin and finger length can be tuned in the overlay.
- **Gloves (experimental):** the headset often loses a hand in a glove. Turn on **Keep lost hands on the wheel** (Studio →
  Hands, or the overlay's Hands tab): a hand that was holding the wheel stays visible there and turns with it until the
  headset sees it again. Real hands only, and the wheel model must sit on the real wheel. Off by default.
- **Arms (experimental):** see your whole arms up to the shoulders, not only the hands. Turn on **Show my arms** (Studio →
  Hands, or the overlay's Hands tab) and restart the game. It uses the headset's body tracking, which Virtual Desktop sends
  with the hands. Off by default.
- **In-game overlay (Ctrl+F12):** move, tilt, turn and resize the wheel model while you sit in the car and look at
  the real wheel. Save a position and load it again later, or start over in front of you. The panel is
  semi-transparent, can be moved, and closes by itself when you stop pressing keys. Tab **View** sets the cropped
  field of view with a live preview and the resolution the game will render; it is saved for the next game start.
  If the real wheel slides out of the cut-out when you move your head, try **Follow the cameras** (experimental, tab
  Wheel, off by default): the headset's cameras show the wheel a little bigger than it is.
- **Drawn wheel instead of the cameras** (experimental, Studio → Wheel or overlay → Wheel): from 0 % (only the cameras) to all of it. The
  drawn part grows from the rim inwards, so at about 20 % the rim is drawn and the buttons are still your real ones.
  Import a model file that has colours (GLB, or OBJ/PLY with colours) to see them; other models are drawn plain. A hand
  behind the drawn wheel is hidden (**Hide hands behind it**). The preview in Studio shows the same: colours where the
  wheel is drawn, pink where the cameras show the real one.
- **Recenter:** if the wheel is off, sit, press Recenter, and it comes back to where you saved it. You can put
  it on the same wheel button you use to recenter the game. When Virtual Desktop resets the view (holding the Meta
  button, or headset off and on), the wheel stays on the real one in your room. Or let the headset's reset recenter
  the wheel too: one checkbox in Studio (**Cockpit view → Wheel → Position**), off by default.
- **Shifter:** your H-pattern shifter stays in view next to the wheel. Turn it on in **Cockpit view → Shifter** and set
  its size there, or load a 3D model: your own or a shared one. Its place is set in the overlay. It is linked to the
  wheel, and its lever leans with your gear: press **Set up the gears** and put it in each gear once. If the lever of the model leans less than yours, raise its movement in **Position**. In the overlay you choose if moving the wheel moves the whole cockpit.
- **Button box:** in view next to the wheel too, and moves with it. There is a ready model of the PXN CB1; for any other
  one use a simple box and set its sizes, in Studio or in the overlay until it covers the real one, load a 3D file or
  take a model that other people shared. Optionally, things in the game that are closer to you cover it (in games that
  give their depth, for now Direct3D 11 only).
- **Legs and pedals:** look down and you see yourself, not an empty seat. The opening is shaped like the footwell of a
  car: the game's dashboard hides the pedals as in a real one, and more of them shows when you lower your head. Turn it
  on in **Cockpit view → Legs & pedals** and line it up there or in the overlay's **Legs** tab. **Compare** shows stripes of your
  room and of the game, so you can set the seat height in the game to match your real seat.
- **Image and performance:** crop the game's field of view to save GPU (in Studio or in the overlay's View tab); in games with dynamic foveated rendering, move the sharp zone
  a bit down, where you really look while driving (nobody looks dead ahead; the headset has no eye
  tracking, so the game gets a fixed gaze, not a moving one); set antialiasing for the wheel and hands.
- **Performance panel (Ctrl+Alt+F):** a small panel in the game with fps and 1% low, CPU and GPU frame time with
  the headroom, what limits you when fps drops (CPU, GPU or the video encoding), a frame time graph with the limit of your headset (11.1 ms at
  90 Hz), dropped frames, CPU and GPU load, clocks, GPU temperature and power (NVIDIA only for now), video memory,
  resolution and Direct3D version. Every line can be turned on and off. The panel stays in the cockpit, so it is gone
  when you turn away, or turns with your head. Set it in Studio (**Performance panel**, with a live
  preview) or in the overlay's **Stats**
  tab, which can also put it where you look and reset 1% low and dropped frames (for the last 30 s, 5 min or the whole session). When Virtual Desktop or SteamVR generate frames they do not tell the game:
  the panel shows "half rate". The fps number is green when the game holds the headset's rate, orange a little below it,
  red when it is far (at 90 Hz: 90-89, 88-86, 85 and less).
- **Controls:** every action on a keyboard key or a button on your wheel or button box.

Coming next: keyboard and mouse that show up when your hand comes near.

## Getting started

1. Install **PRacing MR Studio** from [pracinglab.com](https://pracinglab.com/en/pracing-mr/) and open it.
2. Press **Inject PRacingXR**. Windows asks for admin once. Games load the layer the next time they start.
3. **Cockpit view → Wheel → Input:** choose your wheel base and its steering axis, and set lock-to-lock as on the
   base.
4. **Cockpit view → Wheel → Model:** choose your wheel's 3D file, check its outer diameter and the preview.
   Then press **Save to game**. No file? Look in **Wheel models...** for your wheel: **Download**, **Load**, **Save to
   game**. Each wheel remembers its settings, on your PC only. When a downloaded
   model has a newer version, the list says **Update available**. Not there either? See
   [below](#no-model-of-your-wheel).
5. In **Virtual Desktop**:
   - turn on passthrough with the **chroma key** colour R 128, G 0, B 128;
   - keep the key tolerance (Similarity) low, about 15–20 %. If a thin line of the key colour shows around the wheel
     and hands, add the line `edge = 1` to `%LOCALAPPDATA%\PRacing-MR\layer.ini`: it draws 1 px of black just outside
     the key, which hides that line;
   - set FOV Tangent to 100 %;
   - for hands, turn on *Settings → Streaming → Advanced Options → Forward tracking data to PC*.
6. Start the game and sit in your driving position. Open the overlay with **Ctrl+F12**. In the **Wheel** tab, use
   **Reset** to put the wheel in front of you, then move it onto the real one: **Ctrl+Up/Down** picks a row,
   **Ctrl+Left/Right** changes it (with Shift: finer steps), **Ctrl+Enter** presses a button. **Save** the position
   when it fits. You can also fine-tune it from **Cockpit view → Wheel → Position** in Studio.
7. You do this once. Later, if the wheel is off, sit the same way, look straight ahead and press **Recenter**
   (**Ctrl+Alt+Space**): the wheel comes back to where you saved it. Best is to give Recenter the same key or wheel
   button that resets VR in your game (Studio, **Controls**), so both move together.

Studio must be running while you drive: it sends the wheel angle to the game.

## Default keys

| Keys | Action |
|---|---|
| Ctrl+Alt+Space | Recenter: wheel back to your seat |
| Ctrl+F12 | Open / close the in-game overlay |
| Ctrl+Up/Down | Overlay: choose a row or tab |
| Ctrl+Left/Right | Overlay: change the value (with Shift: finer steps) |
| Ctrl+Enter | Overlay: press the button (Save, Load, Recenter, Reset) |
| Ctrl+Alt+M | Show / hide the wheel |
| Ctrl+Alt+H | Show / hide the hands |
| Ctrl+Alt+F | Show / hide the performance panel |
| Ctrl+Alt+L | Show / hide your legs and pedals |
| Ctrl+Alt+C | Compare the seat in the game with your real one (on / off) |
| Ctrl+Alt+P | Pause the whole layer (the game exactly as without PRacing MR, to compare) |

The hands' look, margin, finger length and the glove and arm options are in the overlay (tab **Hands**). The keys can be changed, or put on
wheel buttons, in Studio under **Controls** (the overlay's arrows and Ctrl+Enter are fixed).

## Updates

Studio tells you when a new version is out: **New version ...** at the top. Click it to see what is new
([all versions](https://github.com/pstefanov89/PRacing-MR/releases)), then **Update now**: Studio downloads the new version with a progress bar, installs
it (Windows asks for permission) and starts again. Your settings and wheel model stay. **Later** changes nothing.
The portable version has **Download** instead, which opens the download page.

## No model of your wheel?

Write to info@pracinglab.com or open an [issue](https://github.com/pstefanov89/PRacing-MR/issues) (that one is public),
and I'll see if I can help. Tell me the make and model of the wheel.

## Uninstall

- **Installed version:** close the game and Studio, then Windows *Settings → Apps → PRacing MR Studio → Uninstall* (or
  the uninstall shortcut in the Start menu). It unregisters the OpenXR layer, removes the program and asks whether to
  delete your settings and wheel model too.
- **Portable version:** close the game, press **Remove PRacingXR** in Studio (this unregisters the
  layer; Windows asks for admin), close Studio and delete its folder. Your settings and wheel model are in
  `%LOCALAPPDATA%\PRacing-MR`: delete that folder too if you do not need them.

## Beta program

In Studio, **About -> Join the beta program** shows beta versions in the update check as well. They bring new
features before everyone else and may still have problems: please [report them](https://github.com/pstefanov89/PRacing-MR/issues)
with your `layer.log`. Betas download from the release page on GitHub. Leave the program at any time: you stay on
your version until the next regular one comes out.

## If something is off

In Studio, **About -> Report a problem**: describe what happened and send. Studio attaches the layer logs
(`%LOCALAPPDATA%\PRacing-MR\layer.log`), your PRacing MR settings and your PC details, each one only if you leave its
box ticked; **Show what will be sent** shows all of it first. Your Windows user name is removed from the logs. Reports
go to a private place that only the developer sees. You can also open an
[issue on GitHub](https://github.com/pstefanov89/PRacing-MR/issues) (that one is public).

## Support

PRacing MR is free and open source. If it makes your races better, you can
[buy me a coffee on Ko-fi](https://ko-fi.com/pracinglab) (also **About -> Buy me a coffee** in Studio). Thank you!

## For developers

The project has two parts that talk through shared memory:

| Folder | What |
|---|---|
| `layer/` | OpenXR API layer in C++ (D3D11; D3D12 games through D3D11On12): draws the wheel and hands in the key colour, the in-game overlay, crops the field of view |
| `studio/` | PRacing MR Studio in Python (PySide6): wheel input, model import, settings, layer install |
| `packaging/` | Nuitka build, Inno Setup installer, portable zip |
| `tests_golden/` | Files shared by the Python and C++ tests |

```
pip install -e "./studio[ui,dev]"
python -m pytest studio
cmake -S layer -B build && cmake --build build --config Release && ctest --test-dir build -C Release
```

On Windows the tests also run both parts together. `layer_harness.exe` is a fake OpenXR runtime that loads the real
layer DLL, while the Python tests drive Studio and check the pixels. With `HARNESS_D3D12=1` it acts as a Direct3D 12
game. If you change the shared memory layout in
`studio/pracing_mr/shm.py`, change `layer/include/pracing/shm_layout.h` too and run
`python studio/tests/test_shm.py --regen`.

Build the Windows app with `packaging\build_studio.ps1` (details in [docs/STUDIO.md](docs/STUDIO.md)).

**Versions:** a pull request does not carry a version number, so pull requests can be merged in any order. It adds one
small file in [changes/](changes/README.md): `feature` or `fix`, and a few lines for the people who use it. When it is
merged, the release takes the last released version, picks the next one and builds it; Studio shows the lines before it
updates. No file: nothing is released. `VERSION`, `__version__` and [CHANGELOG.md](CHANGELOG.md) in the repository are
not raised by hand: the build fills them in (`packaging/next_version.py`), so Studio run from source shows an older
number.

**Test builds:** every open pull request with a file in `changes/` gets a test build by itself. A new commit
removes it at once and the new one takes its place in about 20 minutes, so the list never has an outdated build; it is
also removed when the pull request is closed. In Studio, with **Join the beta program** on, **About → Test builds**
lists them: **Install** puts one on this PC, and while a test build runs, **Back to official** stays in the menu on the
left. Studio never offers a test build by itself.

Reports and usage data are signed with a key that only the release build has (Actions secret `PRACING_REPORT_KEY`;
the site checks it). Studio built or run from source cannot send them unless you set that variable yourself.

## Code signing policy

Windows builds (the installer, `PRacingStudio.exe` and the layer `XR_APILAYER_PRACINGLAB.dll`) are **not
code signed**: this is a young free project without a signing certificate. What that means for you:

- Windows may show *Windows protected your PC* (SmartScreen) when you start the installer. If you downloaded it from
  this repository or from [pracinglab.com](https://pracinglab.com/en/pracing-mr/), click *More info → Run anyway*.
- *Smart App Control* (some Windows 11 PCs) can block unsigned programs completely, without a *Run anyway* button.
- Every release file is built from this repository by GitHub Actions (`.github/workflows/release.yml`), not on a
  private computer. The code and the build logs are public, and you can also build it yourself.

If the builds are signed in the future, these rules apply:

- Only files built by GitHub Actions from this repository are signed.
- Committers and reviewers: [Preslav](https://github.com/pstefanov89) (members of this repository).
- Approvers: [Preslav](https://github.com/pstefanov89). Each release signing is approved by hand.
- Only this project's own files are signed. Third-party files that ship with Studio (Python, Qt and the like) keep
  their own signatures or none.

**Privacy:** this program does not transfer any information to other networked systems unless the user asks for it
or agrees to it. The full privacy policy is [below](#privacy); the installer shows it too.

## Privacy

PRacing MR sends nothing about you unless you allow it or ask for it. The installer shows this on its **Privacy**
page, with a box for each choice; both can be changed any time in Studio, **About**.

- **Report a problem** sends what the form shows, only when you click Send, to `pracinglab.com` (stored privately),
  with a random installation number (the same as for usage data), so reports from the same PC can be told apart.
- **Wheel models:** opening the list and downloading asks GitHub, nothing about you is sent. **Share...** sends
  what the form shows (model, photo, brand, model name, description; your name and e-mail only if you give them), only
  when you click Share. The e-mail stays private with the developer; the rest is public after a check.
  The models are in the [wheel-models](https://github.com/pstefanov89/PRacing-MR/tree/wheel-models) branch
  here. The place and time a phone saves in a photo are removed; the installation number is not sent.
- **Anonymous usage data**, only if you say yes (in the installer, or Studio asks in a small window until you answer;
  About turns it off at any time): once a day, a random installation number, the Studio version, your PC (Windows,
  CPU, GPU, RAM, OpenXR runtime, headset), the name and model number of your wheel base, the games the layer ran in,
  how much video memory (VRAM) was used in the car (all programs, the game, PRacing MR) and the main PRacing MR
  settings. No name, no paths, no contact; your IP address is not stored. **What is sent** in Studio shows the exact
  data. When something new is added to this list, Studio asks first; until you say yes, only what you agreed to is
  sent.
- **Update check** (on unless you turn it off: installer or About, "Check for updates when Studio starts"): at start,
  Studio asks GitHub for the latest releases and what is new in them (a plain request to `api.github.com`, nothing about you or your PC
  is sent). **Check for updates** in About works either way.
- When you click **Update now**, Studio downloads the installer of that release from this repository's GitHub releases,
  checks its size and SHA-256, runs it and starts again on the new version.
- The OpenXR layer makes no network connections.

## License

Free and open source under the GNU GPL v3 ([LICENSE](LICENSE)). The name and logo are not part of it:
see [TRADEMARKS.md](TRADEMARKS.md).

Made by Preslav at [PRacing Lab](https://www.pracinglab.com/).
