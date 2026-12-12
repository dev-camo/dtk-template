Some Game  
[![Build Status]][actions] [![Code Progress]][progress] [![Data Progress]][progress] [![Discord Badge]][discord]
=============

<!--
Replace with your repository's URL.
-->
[Build Status]: https://github.com/zeldaret/tww/actions/workflows/build.yml/badge.svg
[actions]: https://github.com/zeldaret/tww/actions/workflows/build.yml
<!--
decomp.dev progress badges
See https://decomp.dev/api for an API overview.
-->
[Code Progress]: https://decomp.dev/zeldaret/tww.svg?mode=shield&measure=code&label=Code
[Data Progress]: https://decomp.dev/zeldaret/tww.svg?mode=shield&measure=data&label=Data
[progress]: https://decomp.dev/zeldaret/tww
<!--
Replace with your Discord server's ID and invite URL.
-->
[Discord Badge]: https://img.shields.io/discord/727908905392275526?color=%237289DA&logo=discord&logoColor=%23FFFFFF
[discord]: https://discord.gg/hKx3FJJgrV

A work-in-progress decompilation of Some Game.

This repository does **not** contain any game assets or assembly whatsoever. An existing copy of the game is required.

Supported versions:

- `GAMEID`: Rev 0 (USA)

Dependencies
============

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). It sets up Python, `ninja` and the helper tools for this project in a local `.venv`.

- Windows: `winget install --id=astral-sh.uv -e`
- macOS: `brew install uv`
- Linux: use your package manager, or `curl -LsSf https://astral.sh/uv/install.sh | sh`

On Windows, it's **highly recommended** to use native tooling. WSL or msys2 are **not** required.  
When running under WSL, [objdiff](#diffing) is unable to get filesystem notifications for automatic rebuilds.

On macOS and Linux, [wibo](https://github.com/decompals/wibo), a minimal 32-bit Windows binary wrapper, will be automatically downloaded and used. On x86 Linux, compiler versions with a native build run without it.

Building
========

- Clone the repository:

  ```sh
  git clone https://github.com/my/repo.git
  ```

- Copy your game's disc image to `orig/GAMEID`.
  - Supported formats: ISO (GCM), RVZ, WIA, WBFS, CISO, NFS, GCZ, TGC
  - After the initial build, the disc image can be deleted to save space.

- Install the Python environment:

  ```sh
  uv sync
  ```

- Configure:

  ```sh
  uv run configure.py
  ```

  To use a version other than `GAMEID` (USA), specify it with `--version`.

- Build:

  ```sh
  uv run ninja
  ```

Diffing
=======

Once the initial build succeeds, an `objdiff.json` should exist in the project root.

Download the latest release from [encounter/objdiff](https://github.com/encounter/objdiff). Under project settings, set `Project directory`. The configuration should be loaded automatically.

Select an object from the left sidebar to begin diffing. Changes to the project will rebuild automatically: changes to source files, headers, `configure.py`, `splits.txt` or `symbols.txt`.

![](docs/images/objdiff.png)

Decompilation helpers
=====================

Run the build once before using these scripts. Both print their options with `--help`.

`tools/decomp.py` runs [m2c](https://github.com/matt-kempster/m2c) on a function and prints a first C draft:

```sh
uv run tools/decomp.py fn_80001234
```

`tools/ghidra_dtk.py` loads the DOL and `symbols.txt` into a Ghidra project in `ghidra_project/`. It needs [Ghidra](https://github.com/NationalSecurityAgency/ghidra/releases) 12.0 or newer, with `GHIDRA_INSTALL_DIR` pointing at the install.

```sh
uv run tools/ghidra_dtk.py import
uv run tools/ghidra_dtk.py decompile fn_80001234
uv run tools/ghidra_dtk.py xrefs fn_80001234
uv run tools/ghidra_dtk.py strings 'error'
```

With more than one game version, add `-v GAMEID` to either script or set `DTK_VERSION`. Each version gets its own Ghidra project. The commands that only read from Ghidra can run in parallel, so several people or agents can share one checkout.

After `symbols.txt` changes, `uv run tools/ghidra_dtk.py sync` updates the names in Ghidra. `renames --apply` goes the other way and writes names changed in the Ghidra GUI back to `symbols.txt`.
