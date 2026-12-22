# 🏭 Gearworks: Industrial Age

**Build a factory, automate production and defend it from the locals.**
Gearworks is a work-in-progress, top-down factory game written in Python with
[Pygame Community Edition](https://pyga.me/), inspired by Factorio.

🌍 **English** · [Русский](README.ru.md)

![A factory layout in the Gearworks game world](docs/screenshots/gameplay.png)

## ✨ What's in the game?

- ⛏️ A generated world with resources, water, forests and mycelid colonies.
- 🏗️ Buildings, conveyors, inserters, furnaces and assemblers for production.
- ⚡ Power networks and fluid systems, including boilers, pipes and oil buildings.
- 🧪 Research, science packs and rocket-related recipes: the **Research** button in the inventory opens the technology list, laboratories do the rest.
- 🚗 A drivable car and tank with fuel, ammo and their own gauges.
- 🧬 Mycelids: physical organic cores, settlement levels, distinct defenders, and pink biomass that claims terrain cells.
- 🎒 An inventory, hand-crafting queue, equipment and world saves.
- ⚙️ A tabbed settings screen: graphics quality and particle presets, display and audio options, interface scale, silent auto-saving, per-tab reset — and fully rebindable controls shown with key caps.
- 🎞️ A menu-background picker: 22 animated industrial scenes, random rotation that never repeats a scene before all the others (with a selectable set, one fixed scene, or a plain black background) and a switch interval from 2 to 60 seconds.
- ⏱️ A world-generation screen with a live timer (one decimal, e.g. `11.5 s`), the progress bar and the list of finished generation stages. A flat gruvbox yellow sheen (`#fabd2f`) runs along the bar, following its rounded ends and never poking outside them.
- 🧱 Buildings can no longer be placed on top of a player or vehicle: the ghost
  turns red and names the blocker. If you do get walled in, two seconds of
  being unable to move teleport you to the nearest safe tile — never further
  than 6 tiles, so the rescue cannot be abused as a long-range teleport.
- 🤝 Cooperative building dismantling: every player holding RMB adds speed, and a disconnect never leaves a ghost worker behind.
- 🖥️ An in-game console overlay (`~` or F10) with 70+ commands in Russian and English (with aliases like `disconnect=leave=quit=q`). Many commands work without cheats (settings, UI, saves), while cheats are enabled by the dedicated `cheats`/`читы` command — showing a 5-second banner above the inventory for every player, a persistent pause-menu indicator, and binding to a specific world/save.
- ⚡ Faster world generation: water and forest noise are evaluated with numpy arrays, tile colours are computed on first use, tiles are created in batches, shore depth is searched over a coordinate set and ore patches read chunk rows directly. The map stays bit-for-bit identical — only the time changes (about 4x faster than v0.2).
- 🚀 Faster drawing without touching the art: bevels, metal plates, gears and conveyor bodies are cached as ready sprites, water glints redraw only their own rect, and a chunk keeps a per-tile plan for its gravel, cracks and grass. Every pixel matches the previous builders exactly.
- 🔁 The world-generation screen now runs on the same animated background as the main menu (including the rotation and interval from the settings, or the plain dark screen when the menu background is set to black).
- 🖥️ Startup diagnostics: the log prints the game version, the OS and distribution (`/etc/os-release` on Linux), the CPU model, core count, memory size and GPU. The same data plus the version is in the **F3** overlay; the version also appears on the loading screen, in the menu and in the `version` and `sysinfo` console commands.

> 🚧 **Work in progress:** mechanics and balance are still being developed; a
> complete playthrough has not yet been verified. Multiplayer has a basic lobby
> (host/join), LAN host discovery, and auto-reconnect, but it is still
> experimental. Some interface text remains Russian even when English is
> selected. No sound or music files are currently shipped.

## 📸 Screenshots

| Main menu | Inventory and hand crafting |
|:---:|:---:|
| ![Main menu in Russian](docs/screenshots/menu.png) | ![Inventory and recipe list in Russian](docs/screenshots/inventory.png) |
| **Settings** | **Assembler recipes** |
| ![Settings screen](docs/screenshots/settings.png) | ![Assembler recipe selection](docs/screenshots/assembler.png) |
| **Crafting queue** | **Language selection** |
| ![Crafting queue in progress](docs/screenshots/crafting-queue.png) | ![Language selection screen](docs/screenshots/language-select.png) |
| **Menu backgrounds** | **World generation** |
| ![Menu background picker with scene previews](docs/screenshots/menu-background-picker.png) | ![World generation screen with a timer](docs/screenshots/loading.png) |

These are captures from the game in Russian. The factory layout in the first
image was arranged for illustration; it is not a claim that the displayed
production line is running.

## 🚀 Getting started

### Download a build

Visit [GitHub Releases](https://github.com/dimasbotyara/gearworks-industrial-age/releases)
for Windows and Linux x86-64 archives. Extract the **whole archive** and run
`Gearworks.exe` on Windows or `Gearworks` on Linux. Releases may lag behind the
latest changes on `main`.

### Run from source

Python **3.11** is used in CI. You also need a graphical desktop and an audio
output device supported by Pygame.

```bash
git clone https://github.com/dimasbotyara/gearworks-industrial-age.git
cd gearworks-industrial-age
python -m venv .venv
```

Activate the environment:

```bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

Then install the dependencies and launch:

```bash
python -m pip install -r requirements.txt
python main.py
```

`requirements.txt` includes `numpy`, which makes world generation several times
faster. Without NumPy the game still runs — it just generates the world slower
(the generated map is identical). On older Linux x86-64 processors without
SSE4.2 (such as Core 2 Duo), the game automatically skips NumPy and uses the
compatible scalar path. To force that fallback for troubleshooting, run:

```bash
GEARWORKS_DISABLE_NUMPY=1 python main.py
```

On first launch, select a language, then choose **Singleplayer**. The game starts
in fullscreen by default; use **F11** to toggle it. Terminal logs are in English
and use ANSI colors when attached to a terminal; no extra logging dependency is
required. The first log lines report the game version, the OS, the CPU and the
GPU, which makes hardware-specific bug reports much easier. Set `NO_COLOR=1` to disable colors, `FORCE_COLOR=1` to force them, or
`GEARWORKS_LOG_LEVEL=DEBUG` for extra diagnostics.

## 🕹️ Controls

| Control | Action |
| --- | --- |
| **W A S D** | Move |
| **I** | Open / close inventory |
| **E** | Interact with a building or nearby vehicle; otherwise open inventory |
| **Left click** | Place the selected building; select an inventory item or craft a recipe |
| **Hold right click** | Mine / dismantle: axe for trees, stumps and parasite colony cores, pickaxe for ore and buildings; multiplayer workers combine speed |
| **Z** (tap / hold) | Drop one item from the selected hotbar slot; keep it held for 0.3 s to dump the whole stack at once |
| **R** / **Q** | Rotate the selected building / pick a building under the cursor |
| **Mouse wheel** | Zoom in the world; scroll the recipe list in inventory |
| **Space** | Shoot; machine gun in a car or tank |
| **F5** / **F9** | Quick save / quick load |
| **F11** / **Esc** | Toggle fullscreen / pause or close a panel |

Most keyboard controls can be reassigned in **Settings → Controls**; Esc, Enter
and the number row stay reserved for menus and the hotbar.

🏗️ Build mode sticks to the selected item: the ghost stays as long as the
slot holds a building. Esc only pauses, and right click dismantles
instead of leaving build mode — you leave it by picking another item or
slot. Pick a building up into the selected slot and the ghost arms
itself, with no slot switching needed.

🚗 A car or tank is placed from the hotbar like a building. **E** gets in and
out, **WASD** drives, the **left button** fires the main weapon (tank: cannon,
car: machine gun). It burns coal and uses ammo from your inventory, so carry
both. Hold the right button over an empty vehicle to pick it up again.

🧱 Turrets fire over your walls, so defences can stand behind them.

⛏️ Mining progress is remembered Factorio-style: let go of a tree
or an ore tile and come back to it later to keep the damage you already
dealt. Hitting a different tree or ore tile in between resets the earlier one.

🏗️ A building cannot be placed on a player or a vehicle: the ghost turns red
and explains why. If you still get walled in, two seconds without being able
to move put you on the nearest free tile — no water, buildings or trees.

🎒 In the inventory, hover over a recipe to see ingredients and crafting time.
Click the filter to show craftable recipes; click a recipe to add it to the
queue. The current craft can be cancelled if there is room to return its
ingredients. Finished items wait in the queue if the inventory is full. Gears,
copper wire and green circuits can be made by hand to help build an assembler.
Assembler recipes can be scrolled; changing a recipe returns its buffered items
to your inventory when there is enough space.

## 💾 Saves, settings and assets

Settings and saves live in OS user directories, not in the project folder:

| OS | Settings | Saves |
| --- | --- | --- |
| Linux | `${XDG_CONFIG_HOME:-~/.config}/GearworksIndustrialAge/settings.json` | `${XDG_DATA_HOME:-~/.local/share}/GearworksIndustrialAge/saves/` |
| Windows | `%LOCALAPPDATA%\GearworksIndustrialAge\settings.json` | `%LOCALAPPDATA%\GearworksIndustrialAge\saves\` |
| macOS | `~/Library/Application Support/GearworksIndustrialAge/settings.json` | `~/Library/Application Support/GearworksIndustrialAge/saves/` |

Older versions wrote `settings.json` and `saves/` in the working directory. To
keep them, **copy them manually** to the locations above; the game does not
move or overwrite old files automatically. The bundled Fira Code fonts are
included in builds. Sounds are optional and currently absent.

### 📷 Refresh the screenshots

Install the [source dependencies](#run-from-source), then run:

```bash
python tools/capture_screenshots.py
```

This uses the actual game renderer with a dummy video and audio driver, without
opening a window or reading/writing your user settings or saves. It generates a
seeded world and a staged layout and renders nine scenes at 1280×720: `menu`,
`menu-background-picker`, `settings`, `language-select`, `loading`, `gameplay`,
`inventory`, `crafting-queue` and `assembler`. Existing files with those names
in `docs/screenshots/` are **overwritten**. World scenes may take a little time
to generate; the `loading` scene is a staged stand-in with a fixed progress and
timer, rendered by the real loading screen. To choose scenes, language, seed or a
separate output folder:

```bash
python tools/capture_screenshots.py --scenes menu settings --language en --output-dir screenshots-en
python tools/capture_screenshots.py --scenes gameplay assembler --seed 436857 --output-dir screenshots-demo
python tools/capture_screenshots.py --help
```

The default seed is `436857`; another seed can make the staged layout impossible
to place, in which case the script reports an error. English is partial in the
game. To add a new situation, extend `SCENES` and `capture_scene` in the script.

## 🛠️ Development & releases

```bash
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests -v
pyinstaller --clean gearworks.spec
```

The `dist/Gearworks/` directory is the complete build and must be distributed
intact. GitHub Actions tests and builds Windows and Linux x86-64 on pull requests.
Pushing a version tag such as `v0.2.0` triggers builds and a GitHub Release with
both archives, provided the workflow has permission to create releases. A tag
should point to the intended commit on `main`:

```bash
git tag v0.2.0
git push origin v0.2.0
```

## 📄 License

Distributed under the [MIT License](LICENSE).
