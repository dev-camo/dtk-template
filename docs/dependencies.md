Dependencies
============

The only tool to install by hand is [uv](https://docs.astral.sh/uv/). It creates the virtual environment in `.venv`, installs the Python packages listed in `pyproject.toml`, and downloads a Python interpreter if the system has no suitable one. `ninja` is one of those packages, so it needs no separate install.

Windows
--------

On Windows, it's **highly recommended** to use native tooling. WSL or msys2 are **not** required.  
When running under WSL, [objdiff](https://github.com/encounter/objdiff) is unable to get filesystem notifications for automatic rebuilds.

- Install [uv](https://docs.astral.sh/uv/getting-started/installation/):

  ```sh
  winget install --id=astral-sh.uv -e
  ```

macOS
------

- Install [uv](https://docs.astral.sh/uv/getting-started/installation/):

  ```sh
  brew install uv
  ```

[wibo](https://github.com/decompals/wibo), a minimal 32-bit Windows binary wrapper, will be automatically downloaded and used.

Linux
------

- Install [uv](https://docs.astral.sh/uv/getting-started/installation/) from your package manager, or with the standalone installer:

  ```sh
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

The compilers are downloaded automatically. On x86 Linux, the versions that have a native or in-process build run that way, and the rest run through [wibo](https://github.com/decompals/wibo), a minimal 32-bit Windows binary wrapper. See [Native compilers and mwcc-tools](mwcc_tools.md).

Setting up the environment
--------------------------

From the project root:

```sh
uv sync
```

This installs the versions pinned in `uv.lock`. Run it again after pulling changes to `pyproject.toml` or `uv.lock`.

Prefix commands with `uv run` to use the environment, as in `uv run configure.py` and `uv run ninja`. To skip the prefix, activate the environment once per shell with `source .venv/bin/activate` (`.venv\Scripts\activate` on Windows).

`pyproject.toml` splits the packages into groups:

| Group | Packages | Used for |
| --- | --- | --- |
| (default) | `ninja` | Configuring and building |
| `dev` | `black`, `flake8`, `clang-format`, `cppcheck` | Formatting and linting the Python scripts and the [C/C++ sources](formatting.md) |
| `decomp` | `m2c`, `pyghidra` | [`tools/decomp.py`](m2c.md) and [`tools/ghidra_dtk.py`](ghidra.md) |

`uv sync` installs all three. `uv sync --no-default-groups` installs only what the build needs, which is what the [build workflow](github_actions.md) does. The lint workflow installs only `dev`.

Ghidra (optional)
-----------------

The [Ghidra helpers](ghidra.md) need a local Ghidra install, version 12.0 or newer, and the JDK that release asks for. Nothing else in the project uses Ghidra.
