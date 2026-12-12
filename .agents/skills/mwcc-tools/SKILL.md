---
name: mwcc-tools
description: Use PrimeDecomp/mwcc-tools (CLI, mw-ninja, JSON-RPC methods, and the mwcc_tools Python package) to build GameCube/Wii CodeWarrior (mwcceppc.exe) decompilation projects in process, diagnose matching mismatches with the compiler oracle, run what-if register colouring or PCode injection sweeps, and execute non-destructive source experiments and mutation sweeps. Use this skill when working with mwcc-tools, mw-ninja, oracle.trace, oracle.regdiff, trace.search, experiment.run, source.variants, or diagnosing MWCC register allocation, inlining, stack frame, scheduling, alias/memory-order, CSE, or value-numbering differences in dtk-template decomp projects. Do not trigger for general C/C++ style reviews without mwcc-tools or for non-MWCC toolchains.
metadata:
  source_repo: https://github.com/PrimeDecomp/mwcc-tools
  version: "1.0"
---

# mwcc-tools

Tools for matching code compiled by `mwcceppc.exe` (Metrowerks CodeWarrior for GameCube/Wii). `mwcc-tools` runs compilers and linkers in process via WebAssembly modules, exposes compiler internals through a relinked oracle trace, and scores candidate edits in memory without modifying the checkout.

## When to Use

- Building `dtk-template` projects faster in process with `mw-ninja` (`mwcc-tools run ninja`) or merging multi-version builds with `mwcc-tools run configure`.
- Diagnosing why a function fails to match: register swaps, stack frame shifts, scalarization differences, inlining mismatches, instruction scheduling, alias/memory-order reordering, CSE, value numbering, or basic-block cuts.
- Running what-if register colouring (`trace.*`) or PCode injection (`run --inject`, `inject` experiment space) to pinpoint what graph or instruction change yields the target's registers.
- Running parallel, non-destructive source experiments, variant files, or standard C++98 mutation sweeps (`experiment.run`, `source.variants`, `Unit.mutation_sweep`).
- Scanning a whole project for instruction patterns (`project.scan`), comparing data layouts (`tu.data_diff`), auditing header edits (`tu.header_impact`), or testing another compiler version (`compiler=...`).

## Setup and Compiler Support

A dtk-template project downloads the release itself: after `ninja tools` (or any build) the programs are in `build/mwcc-tools/bin` and the Python package in `build/mwcc-tools/python` (`PYTHONPATH=build/mwcc-tools/python`). If `mwcc-tools` is not on the `PATH`, use those. On Linux such a project compiles through `build/tools/native/wibo`, a script that runs native compilers; `build.ninja` still names the original `mwcceppc.exe`, so every method here works unchanged.

To install the release binary (`mwcc-tools`, `mw-ninja`) and standard-library-only Python package (`mwcc_tools`) for the user instead:

```sh
# Linux x64 / macOS Apple Silicon
curl -LsSf https://github.com/PrimeDecomp/mwcc-tools/releases/latest/download/install.sh | sh
# Update later:
mwcc-tools self update
# Pre-download all WebAssembly compiler modules for offline use:
mwcc-tools download wasm
```

On Windows PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://github.com/PrimeDecomp/mwcc-tools/releases/latest/download/install.ps1 | iex"
```

Inside a Python virtualenv, install the bundled package editable so it tracks updates: `pip install -e ~/.local/share/mwcc-tools/python` (or `$env:LOCALAPPDATA\mwcc-tools\python` on Windows).

### Supported Compilers

- **In-process WebAssembly modules (auto-downloaded on first use):** GC `1.2.5n` (build only, no trace hooks), `1.3.2`, `2.6`, and `2.7`. Your project still needs its original compilers on disk (matched by SHA-1).
- **Native oracle fallback:** GC `1.3` (and `1.3.2` without its module) traces via `build/<version>/oracle/mwcceppc.exe` (through `wibo` on Linux/macOS).
- **Environment controls:** `MWCC_ORACLE_ROOT` forces modules/oracles from a local source checkout (unset it to use auto-downloads); `MWCC_WASM_DOWNLOAD=0` disables downloads; `MWCC_IN_PROCESS=0` forces the native oracle executable.

## Fast Project Builds

Replace `ninja` with `mw-ninja` (alias for `mwcc-tools run ninja`) to run supported compilers and linkers in process:

```sh
python configure.py
mw-ninja                     # accepts standard ninja flags: -j N, -k N, -n, -v, targets
```

For multi-version projects, merge all versions into one parallel `build.ninja`:

```sh
mwcc-tools run configure -- --map
mw-ninja
```

## Choosing the Right Method

Three interfaces expose the same JSON-in / JSON-out methods:

- **One-off CLI:** `mwcc-tools call METHOD KEY=VALUE ...` (values that parse as JSON are read as JSON; `@params.json` loads a file). List schemas with `mwcc-tools methods [METHOD]`.
- **Persistent session:** `mwcc-tools serve --project DIR` (JSON lines over stdin/stdout).
- **Python client:** `from mwcc_tools import Engine, Unit, Trace` (preferred for multi-step loops because projects, targets, compile caches, and persistent compiler snapshots stay warm).

Pick the method by symptom:

| Symptom or Goal | Start With | Next Step |
| --- | --- | --- |
| Triage nonmatching functions in a unit | `unit.residuals` (`below=100.0`) | Group by register, stack, or structural residual |
| Register swap or wrong registers | `oracle.regdiff` (`text=true full=true`) | `oracle.trace` with `views.exchange=rA,rB` and `views.cse=true` |
| Permutation of non-volatile registers | `trace.verify` -> `trace.target` -> `trace.force` | `trace.search` -> `trace.realize` -> `experiment.run` |
| Register diff no colouring edit fixes | `oracle.trace` with `views.memory_order=true` | Or PCode `inject` sweep at `stage=raw` |
| Stack size, slot shifts, extra stack copies | `oracle.trace` with `views.locals=true` | Check scalarizer reasons, user `operator=`/copy ctor, by-value formals |
| Function inlined on one side only | `oracle.trace` with `views.inline_cost=CALLEE streams.full_cost=true` | `inline.window`, `inline.diff`, or `inline.calibrate` |
| Repeated literal or field loads | `project.scan` (`patterns=literal_reload`) | `oracle.trace` with `views.why_not_cse=A,B` or `views.value_numbering=true` |
| Basic block splits differ (e.g. `__sinit`) | `oracle.trace` with `views.blocks=true` | Test `cut_limit` / `merge_limit` on source compile |
| Data / float literal ordering differs | `tu.data_diff` (`text=true`) | Check compile order and missing functions |
| Try many source edits safely | `source.variants` or `experiment.run` | `Unit.mutation_sweep` (`reread`, `reuse`, `declaration_variants`, etc.) |
| Check shared header edit before merge | `tu.header_impact` (`git=REV` or `files=...`) | Verify no unit regresses (`WORSE`) |
| Test whether target used another compiler | `unit.score` with `compiler=GC/2.0p1` | Compare per-function scores against default compiler |

## Core Workflows

### 1. Diagnose a Function with the Oracle

Run a single traced compile and request only the views you need (each view enables its required trace stream automatically):

```sh
mwcc-tools call oracle.trace project=../project unit=main/Foo function=Draw \
  views.text=true views.locals=true views.schedule=true

mwcc-tools call oracle.regdiff project=../project unit=main/Foo function=Draw \
  text=true full=true
```

For detailed interpretation of every `views.*` option (`pcode`, `exchange`, `schedule`, `memory_order`, `locals`, `inline_cost`, `near`, `instantiation`, `cse`, `ir`, `value_numbering`, `why_not_cse`, `alias`, `objects`, `stages`, `blocks`), read `references/oracle-views.md`.

### 2. What-If Colouring and PCode Injection

When instructions match structurally and only registers differ, load a trace in a Python session and follow the verify -> target -> force -> search -> realize pipeline:

```python
from mwcc_tools import Engine, Trace, Unit

with Engine(project='../project') as engine:
    unit = Unit(engine, 'main/Foo')
    trace = Trace(engine, unit, function='Draw', evidence=True)
    assert trace.verify()['result']['ok']
    found = trace.search('Draw', class_='GPR')['result']
    if found['exact']:
        realized = trace.realize('Draw', found['exact'][0]['edits'], class_='GPR', evaluate=unit, text=True)
        print('\n'.join(realized['text']))
```

If colouring edits cannot reach the target, check `views.memory_order=true` (alias/const-method scheduling) or run a PCode `inject` sweep at `stage="raw"`. For full `trace.*` edit syntax, `trace.remap`, `trace.realize` heuristics, and `run --inject` / `inject` sweeps, read `references/colouring-and-inject.md`.

### 3. Run Non-Destructive Experiments and Mutation Sweeps

Experiments compile candidates through an in-memory overlay, never touching the working tree, with compile/score caching and persistent compiler snapshots:

```python
from mwcc_tools import Engine, Unit

with Engine(project='../project') as engine:
    unit = Unit(engine, 'main/Foo')
    # Standard C++98 mutation sweep (reread, reuse, declaration_variants, split_initializer, inline_local, declaration_order)
    res = unit.source_variants(mutations={'function': 'CFoo::Draw', 'depth': 1})
    print([r['name'] for r in res['mutations']['exact']])
```

For `experiment.run` plans (`variants`, `axes`, `combinations`, `mutations`, `inject`), the `### / @@@ old / @@@ new` variants format, `run_variants`/`run_matrix`, and decomp-kit helper scripts, read `references/experiments-and-python.md`.

### 4. TU Comparisons, Scans, and Advanced APIs

For `project.scan`, `inline.diff`, `inline.window`, `inline.calibrate`, `tu.data_diff`, `tu.header_impact`, cross-version `compiler=...` checks, `corpus` replay verification, and development provenance/source-search APIs (`provenance.*`, `source_search.*`, `source_reduce.*`), read `references/tu-and-advanced.md`.

## Verification Rules and Gotchas

- **Never trust a trace without checking equality:** A zero exit code does not prove oracle fidelity. On `oracle.trace`, check `identical` and `compared_with` (`build` or `stock_compiler`). On `experiment.run`, check `summary['control']['identical_to_build']` and `deterministic`. On `trace.*`, run `trace.verify` first.
- **Keep sessions alive for repeated work:** `mwcc-tools call` starts a fresh cold session every time. Use `Engine` in Python (or `mwcc-tools serve`) whenever running multiple compiles, traces, or experiments so the in-memory compile cache (256 MB), score cache (4096 objects), and persistent compiler snapshots stay active.
- **Precompiled headers (PCH) block header overlays:** Units compiled with `-prefix X.mch` refuse overlaid headers because the compiler would read the PCH instead. Overlaying the `.cpp` source still works.
- **Relative `#include` paths:** Headers included via a path relative to the including file (rather than `-i` include paths) are not replaced by `files` overlays in `tu.header_impact` or native oracle runs.
- **Version-specific views:** `views.value_numbering`, `views.why_not_cse`, `views.alias`, and `views.memory_order` rely on `gc2` probes and work in process on GC 2.6 and 2.7 only. Backend provenance expression/dispatch/coalescing streams are partial in Wasm; set `MWCC_IN_PROCESS=0` for full x86 native provenance.
- **Review generated matches for semantics:** `trace.realize` and `mutations` flag `may_change_meaning` when a rewrite could alter evaluation order, aliasing, or type conversion. A byte match from an automated variant is a hypothesis to review for readability and semantic equivalence, not proof.
- **Spills break colouring replay:** `trace.*` does not model spills; if a class re-coloured after a spill round, `trace.target` warns and its register targets cannot be trusted.
