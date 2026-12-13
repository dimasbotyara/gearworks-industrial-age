# 🏭 Gearworks: Industrial Age

A factory automation game on Pygame in the spirit of Factorio — build factories, automate production chains, research technology and defend against biters. Pure Python, zero engine bloat.

## Features

- **Buildings & crafting** — production chains and entity systems
- **Power grid** and **fluid system**
- **Research tree** with 6 research packages and rocket components
- **Biters & combat** — the locals are not thrilled about your factory
- Saves, fullscreen with auto-detected resolution, resolution-aware UI scaling, 60 FPS target

## Run

```bash
pip install -r requirements.txt
python main.py
```

## User files and resources

Settings and saves are stored per user, not beside the game. On Linux these are
`$XDG_CONFIG_HOME/GearworksIndustrialAge/settings.json` (default `~/.config`)
and `$XDG_DATA_HOME/GearworksIndustrialAge/saves` (default `~/.local/share`).
On Windows they are under `%LOCALAPPDATA%/GearworksIndustrialAge`; on macOS,
under `~/Library/Application Support/GearworksIndustrialAge`. Settings and
saves use separate config and data directories where the OS distinguishes them.
To keep old data, manually copy the previous `settings.json` and `saves` folder
from the old working directory to these locations; existing files are not overwritten
or moved automatically.

The bundled Fira Code fonts are included in builds. Sound paths are optional:
no sound files are currently shipped, so missing sounds and music are silent.
Resources are resolved relative to the installed application, not the working directory.

## Builds and releases

Install build dependencies with `pip install -r requirements-build.txt`, run
`python -m unittest discover -s tests -v`, then `pyinstaller --clean gearworks.spec`.
The resulting `dist/Gearworks` directory must be distributed intact. The CI builds
and smoke-tests Linux x86_64 and Windows x86_64 archives on pull requests and
publishes both to a GitHub Release when a `v*` version tag is pushed. Create tags
on the desired commit on main, for example `git tag v0.1.0` and
`git push origin v0.1.0`. CI must have permission to create releases.

## Inventory and crafting

Press **I** (or E when not interacting with a building) to open the inventory;
I or Esc closes it. Left-click a building in the inventory to select it for
placement, or right-click a weapon or armor to equip it. The hand-crafting
panel shows recipes, ingredient counts and time on hover. Use the mouse wheel
to scroll, click the filter to show only currently craftable recipes, and click
a recipe to queue it. The queue shows progress and can cancel the current job.
If the inventory is full, completed crafts wait for space; cancellation also
requires enough room to return the ingredients. The queue is saved with the world.

Assembler recipe lists can be scrolled with the mouse wheel. Changing recipes
returns buffered ingredients, completed output and ingredients from an unfinished
cycle to the player; make room in the inventory first. Basic gears, copper wire
and green circuits can also be crafted by hand to bootstrap the first assembler.
