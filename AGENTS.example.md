<!--
Template guide for AI coding agents working on this decompilation project.
Before using:
1. Replace all [PLACEHOLDER] values and GAMEID references with your project's details.
2. Fill in project-specific sections (Restricted Scope, Compiler & Flags, Source Organization,
   Code Conventions, and whether a linker .MAP file is available).
3. Remove sections that do not apply (e.g., UNUSED Functions if your game has no linker map)
   and delete this comment block.
4. Rename this file to AGENTS.md.
   Optionally symlink CLAUDE.md and GEMINI.md to AGENTS.md so all agents read the same guide.
-->

# Agent Guide for [Game Name] Decompilation

This document describes the structure, conventions, and workflows of this repository to help AI agents contribute effectively.
The project is a matching decompilation of **[Game Name]** ([GameCube / Wii], Metrowerks CodeWarrior `[MWCC_VERSION]` [C / C++], PowerPC [Gekko / Broadway] target).

Note on documentation edits: put each sentence in `.md` files on its own line to keep `git diff` clean when rewording a single sentence.

## Project Goal

Reconstruct the original [C / C++] source code so that compiling it with the original Metrowerks CodeWarrior compiler produces **byte-identical** object files to the original game binary (`main.dol`<!-- , plus any RELs/RSOs -->).
This is a **matching** decompilation.

### Mindset

The work is about reconstructing what the original developers wrote using only the available evidence — the binary, debug strings, compiler behavior, and any shipped symbol or map data.
Doubt and verify every assumption: naming guesses, struct layouts, control flow choices, and whether a function "looks right."
Commit to a decision only when the evidence is strong.

When progress stalls because a tough choice lacks strong evidence, **leave the code nonmatching with a `TODO` and move on**.
New evidence often emerges later from matching a neighboring function, inspecting another TU, or finding a debug string.
Premature commitment to a guessed approach creates technical debt that is harder to undo than a `TODO`.
The ultimate goal is not just a matching binary, but **human-readable, modifiable source code**.
Defer truly hard judgment calls — ambiguous architecture, naming disputes, or major refactors — to humans.

## Bundled Skills & Reference Docs

This repository ships specialized agent skills under `.agents/skills/` and tool guides under `docs/`.
Consult them before starting work in their respective areas:

| Resource | When to use |
| --- | --- |
| `.agents/skills/mwcc-gcn-wii-matching` | MWCC PowerPC codegen patterns across compiler families (A/B/C), matching workflow, inlining, register allocation, stack frames, and UNUSED functions. |
| `.agents/skills/matching-decomp-quality` | Quality bar (structural truth, author plausibility, shiftability, portability), evidence discipline, and fakematch prevention. |
| `.agents/skills/m2c` & `docs/m2c.md` | Generating from-scratch C drafts from assembly with `tools/decomp.py`. |
| `.agents/skills/ghidra` & `docs/ghidra.md` | Headless Ghidra decompilation, cross-references, and string searches with `tools/ghidra_dtk.py`. |
| `.agents/skills/mwcc-tools` & `docs/mwcc_tools.md` | Native compilers, `mw-ninja`, and `mwcc-tools` compiler oracle tracing (`oracle.trace`, `oracle.regdiff`, `trace.search`, `experiment.run`). |
| `docs/formatting.md` | C/C++ formatting (`clang-format`), static analysis (`cppcheck`), and `tools/lint.py`. |
| `docs/symbols.md` & `docs/splits.md` | Editing `symbols.txt` and `splits.txt` for `decomp-toolkit`. |

## Repository Layout

Paths below use `GAMEID`, the default version in `configure.py`.
Each supported version has the same layout under its own ID.

```text
config/GAMEID/
  config.yml          — decomp-toolkit project configuration
  symbols.txt         — binary symbol table (addresses, sizes, types, scopes, names)
  splits.txt          — per-TU section address ranges
  build.sha1          — SHA-1 hashes of target build artifacts

src/                  — decompiled game source files
include/              — game headers (types, declarations, inline functions)
libs/                 — SDK and middleware sources/headers (if applicable)
orig/GAMEID/          — original game files / disc image (not committed)
build/GAMEID/         — build artifacts, extracted target objects, recompiled objects, asm/
build/compilers/      — retro CodeWarrior compilers, downloaded during build
build/mweppc/         — native Linux GC 2.x compilers (x86 Linux)
build/mwcc-tools/     — in-process compiler runner (mw-ninja) and compiler oracle
build/binutils/       — PowerPC binutils
build/tools/          — dtk, objdiff-cli, wibo, sjiswrap
ghidra_project/       — per-version Ghidra projects created by tools/ghidra_dtk.py (not committed)

tools/
  project.py          — build system library
  decomp.py           — m2c wrapper for decompiling functions/units from asm
  ghidra_dtk.py       — headless PyGhidra wrapper
  lint.py             — clang-format + cppcheck runner
  decompctx.py        — decomp.me context generator
  changes_fmt.py      — formats objdiff-cli report changes

configure.py          — main build configuration, compiler flags, and object matching status
pyproject.toml        — Python environment and [tool.lint] settings (managed by uv)
.clang-format         — C/C++ formatting rules
.cppcheck-suppressions — cppcheck suppressions for matching decomp patterns
docs/                 — project and tooling documentation
```

### Restricted Scope

<!--
Customize this section for your project.
List any SDK, runtime, or middleware libraries that autonomous agents must not modify
(for example: Dolphin/Revolution SDK, MSL/Runtime, TRK, or third-party middleware).
-->

Autonomous agents must **not** modify `[LIST RESTRICTED DIRECTORIES / LIBRARIES, e.g. libs/dolphin/, libs/Runtime/, etc.]` without explicit human direction and supervision.
Focus work on game code under `src/` and `include/` instead.

## Build, Diff & Regression Workflow

All Python tooling and `ninja` are managed by `uv` in a project-local `.venv`.
Run `uv sync` once after cloning.
On Windows, use native tooling rather than WSL, and note that tool binaries under `build/` carry a `.exe` suffix.

```sh
uv run configure.py          # generate build.ninja and objdiff.json
uv run ninja                 # build, verify SHA-1 hashes, and report progress
```

On x86 Linux, supported compilers run natively via `mweppc` or `mwcc-tools` (configured automatically; pass `--no-native-compilers` to `configure.py` to force `wibo`).
`uv run ninja tools` downloads all tools without running a full build.

### Git & Worktree Safety

**Never** run `git checkout`, `git restore`, `git stash`, `git reset`, or `git checkout-index` to undo an experiment or measure a "before" state.
The worktree may hold uncommitted human work or earlier changes in the same files, and those commands can destroy it.
To measure before/after, copy the file(s) to a scratch location (such as under `build/`), test, and copy them back — or undo changes with explicit edits.

### Regression Testing

Always use `uv run ninja baseline` and `uv run ninja changes_all` for regression testing:

- Before starting work (on a clean worktree or one with only initial scaffolding), run `uv run ninja baseline`.
- If the worktree already has unrelated changes and you need a baseline of the committed tree, ask the human to stash and restore them.
- After finishing work, run `uv run ninja changes_all` and verify that the target artifact(s) still report `OK`.
- Read the **entire** `changes_all` report, not just the function you worked on: a gain in one function is not valid if another function regresses.
- When a change affects many call sites (such as a header or accessor edit), report the number of functions that improved, regressed, and gained or lost 100%.

If the project supports multiple versions in `VERSIONS` (`configure.py`), test **every** version whose original files exist in `orig/<version>/` before finishing, and tell the human which versions could not be tested:

```sh
# before the change
for v in [GAMEID_1 GAMEID_2]; do uv run configure.py -v "$v" && uv run ninja baseline; done
# after the change
for v in [GAMEID_1 GAMEID_2]; do uv run configure.py -v "$v" && uv run ninja changes_all; done
uv run configure.py   # return to the default version
```

Each version stores its own baseline in `build/<version>/baseline.json`.
`objdiff.json` follows the last `configure.py -v`, so reconfigure back to the version you want to diff.

### Diffing (`objdiff` and `objdiff-cli`)

Humans typically keep the **objdiff** GUI open in the background, where it watches files and rebuilds automatically on save.
If you run `uv run ninja` after an edit and it reports "no work to do," objdiff has already compiled your latest changes — do not waste time touching files to force a rebuild.

For CLI diffing, use `build/tools/objdiff-cli` (run `build/tools/objdiff-cli --help` for subcommands and options) or `uv run ninja diff` (`dtk dol diff`).
Unit names come from `objdiff.json` — grep `objdiff.json` for a source filename to find its exact unit name.
<!-- If your project adds a custom CLI diff wrapper (like tools/decomp-diff.py) or map validator, document it here. -->

## Decompilation & Analysis Tools

### `m2c` (`tools/decomp.py`)

Use `m2c` when starting a from-scratch decompilation of a function or TU that has no source yet.
Skip it for functions that are already written and close to matching — inspect the assembly diff directly instead.

```sh
uv run tools/decomp.py fn_80001234
uv run tools/decomp.py --unit path/to/unit -o build/unit_draft.c
```

Pass `-v GAMEID` (or set `DTK_VERSION`) when working on a non-default version.
Write large drafts to a scratch path under `build/` so they stay out of the repository.

Important limitations:
- `m2c` output is rough: placeholder structs, guessed field names, missing types, and broken expressions are normal.
- `m2c` parses context files (`uv run ninja build/GAMEID/src/path/to/file.ctx`) as **C only**; C++ headers with classes, templates, or references will fail.
- Treat `m2c` output as orientation only. When it disagrees with the disassembly or diff, the disassembly is ground truth.

### Ghidra (`tools/ghidra_dtk.py`)

When Ghidra 12.0+ is installed (`GHIDRA_INSTALL_DIR`), `tools/ghidra_dtk.py` provides headless decompilation, cross-references, and string search against `main.dol` with names from `symbols.txt`:

```sh
uv run tools/ghidra_dtk.py import
uv run tools/ghidra_dtk.py decompile fn_80001234
uv run tools/ghidra_dtk.py xrefs fn_80001234
uv run tools/ghidra_dtk.py strings 'error'
```

- Read-only commands (`decompile`, `xrefs`, `strings`, `renames`, `status`) do not lock the project and can run concurrently across multiple agents.
- `symbols.txt` remains the source of truth: run `sync` after `symbols.txt` changes, and `renames --apply` (followed by `git diff` review) to pull GUI renames back into `symbols.txt`.
- Ghidra and `m2c` make different mistakes; reading both drafts side by side often clarifies control flow and cross-function types faster than either alone.

### Compiler Oracle (`mwcc-tools`) & Compiler Sources

Do not guess blindly for hours on stubborn codegen differences — register swaps/rotations, frame size/offset mismatches, unexpected inlining decisions, CSE/load-store differences, or section placement.

- **For `GC/1.3.2`, `GC/2.6`, and `GC/2.7`**: use `build/mwcc-tools/bin/mwcc-tools` (see `docs/mwcc_tools.md` and `.agents/skills/mwcc-tools`):
  ```sh
  build/mwcc-tools/bin/mwcc-tools call oracle.trace project=. unit=<unit> function=<fn> views.text=true
  ```
- **For `GC/1.0` through `GC/1.3`**: a matching decompilation of `mwcceppc.exe` exists at [`rayanht/mwcc`](https://github.com/rayanht/mwcc) (often cloned at `../mwcc`). If a stubborn mismatch needs compiler-level verification and the source is not present locally, ask the human whether they can make it available rather than brute-forcing spellings.

An explanation from the compiler or oracle is **not** permission for a fakematch: use it to understand why codegen differed, then write clean source that a real developer would plausibly write.

## Source Organization, Compiler & Flags

Each `.o` file maps 1:1 to a source file listed in `configure.py` under `config.libs`, with one of three statuses:

- `Matching` — compiles byte-identically and is linked into the final binary.
- `NonMatching` — work in progress; original split object is linked instead.
- `Equivalent` — functionally equivalent but not byte-identical; linked only when configured with `--non-matching`.

<!--
Fill in your project's directory layout and compiler details below.
-->

### Directory Structure

| Directory | Description |
| --- | --- |
| `src/[subsystem]/` | [Describe game subsystems] |
| `include/[subsystem]/` | [Describe public/internal headers] |
| `libs/[library]/` | [Describe SDK / middleware libraries, if any] |

### Compiler & Flags

- **Compiler**: Metrowerks CodeWarrior `[e.g. GC/1.3.2, GC/2.7, Wii/1.3]` (check `mw_version` per library/object in `configure.py`)
- **Language standard**: [C89 / C++98 (Metrowerks dialect); no C++11]
- **Key game flags**: `[copy key flags from configure.py, e.g. -O4,p -fp_contract on -inline auto]`
- **RTTI / C++ exceptions**: `[off / on]`

### Compiler Behavior to Keep in Mind

- MWCC's codegen varies substantially across compiler families (GC 1.0–1.2.5n vs. GC 1.3–2.7 vs. GC 3.0a/Wii 1.x). Check the unit's `mw_version` and `cflags` in `configure.py` (or `uv run ninja -t commands <object>`) before applying any compiler-specific rule.
- Function and variable definition order must match the binary. When `-inline deferred` is enabled, MWCC emits functions in **reverse** source order; otherwise it emits in forward order.
- Include order affects BSS/SBSS layout and static initialization order. Includes added solely to match BSS/sinit ordering should be marked clearly (e.g., `// rogue include needed for matching bss`).
- MWCC aggressively inlines small functions defined in headers or marked `inline`.
- `const` qualification on globals changes which section they are emitted into (`.rodata`/`.sdata2` vs. `.data`/`.sdata`).

## Evidence Discipline

Every name, helper, struct layout, and function body needs evidence.
A guess that compiles to the right bytes is **not** evidence: many different sources compile to the same bytes.

Rank evidence from strongest to weakest:

1. Shipped linker `.MAP` files, DWARF/debug info, or RTTI strings from the target binary (if present).
2. Embedded debug strings, assert/panic conditions, or parameter-registration strings in `.rodata`.
3. Callers, setters, and allocation sizes (`count * sizeof(T)`).
4. UNUSED/dead-stripped symbol metadata (mangled signatures, sizes, and emitted weak-symbol clusters).
5. Sibling titles' *shipped* maps or strings — verified against this binary (never borrow register allocation or frame layouts from a game built with a different compiler version).

Existing decompiled source (including earlier agent edits or another project's unverified `symbols.txt`) is a **hypothesis**, not proof.
Do not cite guessed names back as evidence.

### Key Data Files

- `config/GAMEID/symbols.txt` — every symbol that survived in the binary (address, size, type, scope, alignment).
- `config/GAMEID/splits.txt` — maps each TU to its section address ranges.
- `build/GAMEID/asm/<path>.s` — `dtk`-generated disassembly including `.rodata`, `.data`, `.sdata2`, strings, floats, jump tables, and vtables.
<!-- If the game ships a linker .MAP file, document its path under orig/GAMEID/ here as the priority source of truth for symbol names, signatures, ordering, and UNUSED functions. -->

## Code Conventions & Quality

<!--
Fill in your project's naming and style conventions below (or delete placeholders you don't use).
-->

### Naming & Style

- Use original names wherever binary evidence provides them; keep unknown fields as `unkXX` with hex offset comments (`/* 0xXX */`).
- Classes / structs / functions / members / locals: `[document project naming conventions, e.g. camelCase, snake_case, mMember, sStatic, gGlobal]`.
- `#include` style and header guards: `[e.g. #include "path/to/header.h" or <path/to/header.hpp>, #ifndef PATH_HEADER_H]`.
- Cast between pointers and integers using `uintptr_t` (not `u32`/`s32`/`int`) to keep 64-bit portability intact without changing PowerPC codegen.
- Prefer existing project macros, enums, and inline helpers over raw magic numbers or duplicated logic.

### Formatting & Linting

Run `uv run tools/lint.py` before committing:

```sh
uv run tools/lint.py                 # check formatting and run cppcheck
uv run tools/lint.py --fix           # format in place, then run cppcheck
uv run tools/lint.py src/path        # check specific files or directories
```

- **MWCC `asm` blocks and hand-aligned data tables** must be wrapped in `// clang-format off` and `// clang-format on`. `tools/lint.py` errors on unwrapped `asm` bodies.
- **Watch `__LINE__` in assert/panic macros**: if reformatting shifts the line number of an assert that embeds `__LINE__`, the object will stop matching; guard those lines with `// clang-format off`.
- **Original game bugs flagged by `cppcheck`**: keep the original behavior when required to match, and add a targeted inline suppression on the line above explaining why:
  ```c
  // Original bug: reads one past the end. Needed to match.
  // cppcheck-suppress arrayIndexOutOfBounds
  value = table[count];
  ```

### Comments & Annotations

Keep in-source comments concise and structured:
- `/* 0x1C */` — struct/class field offset comments.
- `// TODO: ...` — genuine unknowns, suspected inaccuracies, or unverified guesses (keep existing `TODO`s unless resolved; delete ones you resolve).
- `// fabricated` — temporary code invented to compile/match that needs proper reconstruction.

Do not write explanatory prose paragraphs or function summaries in source files unless asked.
Put matching rationale, evidence, and measurement results in commit messages or PR descriptions.

### Fakematches (**Important**)

A **fakematch** is code that compiles to byte-identical output but is clearly not what the original developers wrote — nonsensical casts, unnecessary temporaries, artificial control flow, or abusing compiler quirks to force codegen.
Avoid fakematches; leave a function nonmatching with a `TODO` rather than committing artificial code.

- **Never commit stack-padding tricks** (such as `volatile char pad[...];` or unused locals) to fix frame size. You may use them temporarily as a **diagnostic** to verify that a function matches modulo frame size, then remove every pad/probe before measuring anything else or committing.
- **Frame deficits are not evidence.** A missing stack slot can be filled in many unrelated ways. If only stack offsets differ and you have no non-frame evidence (instruction diff, sibling idiom, debug string, or map entry) for what occupies the slot, stop, leave the function nonmatching, and note "frame-only" in your summary.
- **The accessor consistency test.** An inline getter/setter with no binary/map proof is a hypothesis. Test it at **every** site touching that member and read the full `changes_all` report. If any function regresses, the hypothesis is refuted — remove it rather than cherry-picking sites where it scores higher.
- **Do not trust high match percentages blindly.** `objdiff` can score a function at 97–99.8% while hiding real logic bugs (wrong field offset, wrong bitmask, wrong vtable slot, wrong receiver, swapped stores, `min` vs `max`). Inspect the data flow of every operand-only (`~`) mismatch.

## UNUSED Functions (If a Linker Map Is Available)

<!-- Delete this section if the game does not ship a linker .MAP file. -->

A shipped linker map lists `UNUSED` functions that were compiled but stripped from the final binary (either inlined at every call site or dead code), along with their mangled names and compiled byte sizes.

- **Check recoverability fast**: an out-of-line `UNUSED` function in a `.cpp`/`.c` file can only be inlined inside its own TU. If a nonmatching linked function in that TU is missing a block of roughly that size, recover the inline body from the caller's assembly (checking both caller match and standalone compiled size). If every linked function in the TU already matches and no other map/reference confirms the body, leave the stub empty (`void Foo::bar() {}`).
- **Never fabricate an UNUSED body without evidence.** An exact byte size is a necessary check on an evidence-backed body, never proof of a guessed body. Do not tune guessed code until its size matches.
- **Use weak-helper clusters as fingerprints.** When MWCC emits weak helpers immediately after an `UNUSED` entry in the map, your body should reproduce that cluster in order.
- **Linkage of fabricated helpers**: any temporary helper that has no `UNUSED` map entry must be `inline` (or `static inline`), never plain `static`, so it does not emit an extra local symbol.

## Matching Workflow

- **Priority order**: fix differences in this order — (1) control flow and call order, (2) load and store order, (3) instruction selection (`|`, `<`, `>`), (4) register allocation (`~`), (5) stack frame size and offsets. Later stages often fall into place once earlier stages match.
- **One change at a time**: make a single source edit, rebuild, and inspect the diff immediately. Small edits have non-local effects on register coloring and scheduling.
- **Read full diffs directly**: do not filter assembly diffs through regexes that strip surrounding context. Locate all mismatch clusters first and tackle the largest cluster first.
- **Use tools for all arithmetic**: compute hex/decimal conversions, struct offsets, section sizes, and instruction counts (`size / 4`) with Python or shell commands — never mentally.
- **Use temporary markers when anchors are missing**: if a large function lacks obvious call anchors, temporarily declare `extern void marker__();` and call it at candidate lines to align source with assembly offsets. Always remove every marker before measuring registers/frames or committing.
- **Prove every hunk**: before finishing, ensure every edit actually moves the object toward the target or fixes a real bug; drop speculative edits that made no difference.
- **Follow the file's own idioms**: prefer spellings already used by matching functions in the same file or directory, and when two spellings both match, pick the one that invents nothing.
- **Rename in small batches**: state the evidence for each rename and verify with `uv run ninja changes_all` that no object changed.

### Editing Files on Windows

- Do not edit source files with `python -c` one-liners; use proper file edits or a script file.
- Avoid `open(p, 'wb').write(open(p, 'rb').read())` (truncates before reading).
- Watch out for PowerShell 5 stripping embedded `"` arguments, `Set-Content -Encoding utf8` adding a UTF-8 BOM, and `sed -i` converting CRLF to LF.
- Check `git diff --stat` after any scripted edit.

## Pre-PR Checklist

Before submitting or finalizing changes:

- [ ] `uv run tools/lint.py` passes with no formatting or `cppcheck` errors (and no `// clang-format off` missing on MWCC `asm` blocks).
- [ ] `uv run ninja baseline` / `uv run ninja changes_all` has been run across **all** supported versions available in `orig/`, with zero unintended regressions and `OK` SHA-1 verification on each version.
- [ ] After any header edit, the full project was rebuilt to confirm no other TU regressed.
- [ ] No temporary pads, probes, `volatile` frame tricks, or `marker__()` calls remain in the source.
- [ ] Function and global definitions are in the correct order (reversed if the TU uses `-inline deferred`), with accurate `const`/section placement and linkage (`static`, `inline`, `virtual`).
- [ ] All `~` diffs in near-matching functions were audited for logic bugs (offsets, masks, vtable slots, receivers, constants).
- [ ] No restricted SDK/middleware directories were modified without explicit approval.
- [ ] Commit messages are concise and follow repository conventions.