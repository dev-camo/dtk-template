# Ghidra Headless Analysis and Scripting Reference

Use this reference when running `analyzeHeadless`, loading raw binaries or firmware blobs, writing headless Java or PyGhidra scripts, or diagnosing headless failures.

## `analyzeHeadless` CLI Reference

Location: `$GHIDRA_INSTALL_DIR/support/analyzeHeadless` (or `analyzeHeadless.bat` on Windows).

### Syntax

```bash
analyzeHeadless <project_dir> <project_name>[/<folder_path>] [options]
```

### Core Flags

| Flag | Purpose | Notes |
| --- | --- | --- |
| `-import <file\|dir>` | Import one or more files or directories | Skips existing project files unless `-overwrite` is passed; ignores dotfiles in bulk directory imports |
| `-process [<file>]` | Run scripts/analysis on existing project files | Omit `<file>` to process all files in `<folder_path>` |
| `-preScript <Script> [args...]` | Run script before auto-analysis | Useful for configuring analyzer options or fixing memory maps before analysis |
| `-postScript <Script> [args...]` | Run script after auto-analysis | Primary hook for exporting decompilation, symbols, or xrefs |
| `-scriptPath "<dir1>;<dir2>"` | Additional script search directories | Always semicolon-separated (`;`), even on Linux and macOS |
| `-noanalysis` | Disable auto-analysis | Essential with `-process` when the binary is already analyzed |
| `-overwrite` | Overwrite existing project program on conflict | Only applies to `-import` |
| `-readOnly` | Discard all database modifications on exit | Safe default for read-only agent queries |
| `-deleteProject` | Delete newly created project when done | Useful for one-shot ephemeral runs; will not delete a pre-existing project |
| `-recursive` | Recurse into subdirectories | Applies to both `-import` and `-process` |
| `-analysisTimeoutPerFile <sec>` | Abort auto-analysis if a file exceeds `<sec>` | Prevents runaway analysis on large or obfuscated binaries |
| `-max-cpu <N>` | Cap CPU cores used by Ghidra | Prevents OOM and thrashing on high-core machines |
| `-log <file>` | Write Ghidra application log to `<file>` | Separate from stdout |
| `-scriptlog <file>` | Write script `println`/`printerr` output to `<file>` | Cleaner than scraping mixed JVM stdout |

## Loading Raw Binaries, Firmware, and Console ROMs

Standard formats (ELF, PE, Mach-O) auto-detect loader and architecture. Raw dumps, firmware images, and custom console binaries require explicit loader, processor, compiler spec, and base address flags:

```bash
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
  /path/to/projects FirmwareProj \
  -import /path/to/firmware.bin \
  -loader BinaryLoader \
  -loader-baseAddr 0x80000000 \
  -processor "PowerPC:BE:32:Gekko_Broadway" \
  -cspec "default" \
  -postScript DumpFunctions.java
```

Common language ID examples (verify exact IDs in `$GHIDRA_INSTALL_DIR/Ghidra/Processors/*/data/languages/*.ldefs`):

- `x86:LE:64:default` (x86-64)
- `x86:LE:32:default` (x86 32-bit)
- `AARCH64:LE:64:v8A` (ARM64)
- `ARM:LE:32:v7` (ARMv7)
- `MIPS:BE:32:default` / `MIPS:LE:32:default`
- `RISCV:LE:64:RV64GC`
- `PowerPC:BE:32:default` (or `Gekko_Broadway` with GameCube/Wii loader extensions)

## PyGhidra (Python 3 Headless Scripting)

PyGhidra embeds the JVM via JPype and gives full Python 3 access to Ghidra's Java API without Jython 2.7 limitations.

### Setup

```bash
export GHIDRA_INSTALL_DIR="$HOME/tools/ghidra_12.2_PUBLIC"
python3 -m pip install pyghidra
```

### Decompiling Functions in PyGhidra

Always call `pyghidra.start()` before importing any `ghidra.*` package, and always dispose `DecompInterface` in a `finally` block so native decompiler processes do not leak.

```python
import os
import pyghidra

pyghidra.start()

from ghidra.app.decompiler import DecompInterface
from ghidra.util.task import ConsoleTaskMonitor

binary_path = "/path/to/target.bin"
project_dir = "/path/to/projects"

with pyghidra.open_program(binary_path, project_location=project_dir, analyze=True) as flat_api:
    program = flat_api.getCurrentProgram()
    monitor = ConsoleTaskMonitor()
    decomp = DecompInterface()
    decomp.openProgram(program)
    try:
        for fn in program.getFunctionManager().getFunctions(True):
            res = decomp.decompileFunction(fn, 30, monitor)
            if res and res.decompileCompleted():
                print(f"// {fn.getName()} @ {fn.getEntryPoint()}")
                print(res.getDecompiledFunction().getC())
    finally:
        decomp.dispose()
```

### PyGhidra Gotchas

- **Import order:** Importing `ghidra.*` before `pyghidra.start()` raises `ModuleNotFoundError`.
- **Nested project path behavior:** Older PyGhidra versions append `project_name` inside `project_location`; keep `project_location` pointing to a dedicated parent directory and verify the created `.gpr` path before chaining commands.
- **Passing arguments to existing scripts:** Use `pyghidra.run_script(binary_path=..., script_path=..., script_args=[...])` when reusing an existing Ghidra script.

## Writing Headless Java Scripts

When running via `analyzeHeadless -postScript`, Java scripts execute natively without Jython 2.7 issues and compile automatically on first run:

- Extend `HeadlessScript` (not just `GhidraScript`) if you need programmatic control over saving (`setHeadlessContinuationOption`) or checking headless state.
- Read CLI arguments via `String[] args = getScriptArgs();`.
- Never call `askFile`, `askString`, `askInt`, or `popup`; they throw `java.awt.HeadlessException`.
- Write structured output (JSON/CSV) to a file path passed in `args` rather than relying on stdout, which mixes JVM and Ghidra log lines.

## Troubleshooting Headless Runs

- **`Unable to lock project`**: Another Ghidra GUI or headless process holds `.lock` on the project. Close the GUI or copy the project directory. Only remove stale `.lock` / `.lock~` files after confirming no `java` process is using the project.
- **`OutOfMemoryError: Java heap space`**: Increase `MAXMEM` in `$GHIDRA_INSTALL_DIR/support/launch.properties` or set `VMARGS_LINUX=-Xmx8G` (or `VMARGS_MACOS` / `VMARGS_WINDOWS`).
- **Decompiler hangs or times out**: Pass `-analysisTimeoutPerFile 300` on the CLI, and pass an explicit per-function timeout (for example `30` seconds) to `decomp.decompileFunction(fn, 30, monitor)`.
- **Jython `SyntaxError` on `.py` scripts**: `analyzeHeadless` uses Jython 2.7 for `.py` scripts by default. Switch to PyGhidra (Python 3) or Java.
- **Ghidra Server TLS/Auth (12.2+)**: Ghidra 12.2 enforces TLS/SSL server authentication and uses `password` auth by default instead of `trust`. Shared-repository headless commands require `-keystore <path>` and a valid server certificate.
