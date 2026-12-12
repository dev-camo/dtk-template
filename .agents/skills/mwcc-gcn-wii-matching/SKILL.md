---
name: mwcc-gcn-wii-matching
description: Reverse-engineer and match C/C++ source code to byte-identical PowerPC assembly for any GameCube (Gekko) or Wii (Broadway) game compiled with Metrowerks CodeWarrior (MWCC / mwcceppc). Use this skill when decompiling new translation units from linker maps, recovering classes and vtables, reconstructing UNUSED/inlined functions, diagnosing MWCC PowerPC assembly mismatches (control flow, inlining decisions, CSE/load-store order, register allocation, stack frame size or offsets, float/vector math, loops, templates, sections), or running safe regression checks in dtk/objdiff/ninja decompilation projects. Do not use for non-MWCC compilers (GCC, Clang, IDO, MSVC) or clean-room rewrites that do not target byte-matching object output.
---
# MWCC GameCube / Wii Matching Decompilation

Systematic methodology and compiler-verified patterns for reconstructing human-readable, byte-matching C/C++98 source code for GameCube and Wii games built with Metrowerks CodeWarrior (`mwcceppc`).

## Compiler Families (Read First)

MWCC for GameCube/Wii is three different code generators. Rules in this skill carry a family tag where they do not hold everywhere:

| Family | Compilers | Quick tell in the target |
|---|---|---|
| **A** | `GC/1.0`, `1.1`, `1.2.5`, `1.2.5n` | Prologue `mflr r0; stw r0,4(r1); stwu`; `addi rD,rS,0` moves; `stmw` |
| **B** | `GC/1.3`, `1.3.2`, `2.0`, `2.5`, `2.6`, `2.7` | Prologue `stwu; mflr r0; stw r0,N+4(r1)`; `_savegpr_NN` calls; frames in multiples of 16 |
| **C** | `GC/3.0a*`, `Wii/1.0RC1` to `1.7` | As B, plus tail calls (`b callee`) and removed dead stores |

Before diagnosing anything, find the compiler and flags of the unit (`mw_version` and `cflags` in `configure.py`, or `ninja -t commands <object>`), then read `references/compiler-versions.md`. It lists what was measured on all 20 compilers: inline limits, eligibility rules, optimizer behaviour, frame layout, register saves, mangling and section placement, and which tools exist for each compiler. An untagged rule in the other references was first measured on family A; a rule tagged **[A]** is known not to hold on B and C and must not be applied there. Never borrow frame sizes, statement limits or register counts from a game built with another family.

## When to Use

- Decompiling a brand-new translation unit (TU) or recovering classes, headers, vtables, and symbol order from a linker `.MAP` file.
- Matching non-matching PowerPC functions against target object files via `objdiff` / `objdiff-cli` / `dtk`.
- Diagnosing stubborn MWCC codegen differences: unexpected `bl` vs inline expansion, extra loads/stores, register swaps or rotations, `this` shifting to `r31`, or stack frame size/offset deficits.
- Reconstructing `UNUSED` (inlined or dead-stripped) symbols without fabricating unverified code.
- Auditing near-matching functions (97-99.8%) for hidden logic bugs or reviewing changes for fakematches.

## Core Matching Workflow

Follow this priority order. Later stages often resolve automatically once earlier stages match:

1. **Control flow and call order** - Match branches, switches, early returns, and the exact sequence of function calls first.
2. **Load and store order** - MWCC does not reorder memory accesses or calls relative to each other; align loads and stores to the target. (Family C removes dead stores and reuses more loads, so a missing access there is not always a source difference.)
3. **Instruction selection** - Fix opcodes (`|`), missing instructions (`<`), and extra instructions (`>`) before worrying about operand-only (`~`) diffs.
4. **Register allocation** - Only tackle register swaps or rotations once instructions and inline depth match, because extra inline temps change colouring order.
5. **Stack frame size and offsets** - Match the frame last; a frame difference is a diagnostic signal, not a target to pad.

### Daily Working Habits

- **One change at a time.** Make a single source-level edit, rebuild, and inspect the diff immediately. Small edits have non-local effects on register allocation and instruction scheduling.
- **Read the full diff directly.** Use full/uncollapsed diff output (`--no-collapse` in diff wrappers, or full `objdiff-cli` output) to see sequential instruction flow and locate all mismatch clusters, then tackle the largest cluster first. Do not filter diff output through regexes that drop surrounding context.
- **Bracket unknown regions with temporary markers.** When a function lacks obvious call anchors, temporarily declare `extern void marker__();` and insert calls at candidate source points to align source lines with assembly offsets. Remove every marker before measuring registers or frames.
- **Use tools for all arithmetic.** Compute hex-to-decimal conversions, struct offsets, section sizes, and instruction counts (`size / 4`) with Python or a shell command, never mentally.
- **Use `m2c` for orientation on fresh functions.** Run `m2c` (`-t ppc --globals=used`) on `dtk`-disassembled `.s` files to get a fast structural draft, then replace placeholder structs and rough expressions using real headers and the raw assembly. Never trust `m2c` over the target assembly.
- **Read the compiler instead of guessing.** When every instruction matches yet registers swap, frames differ by a few slots, an inline expands at one site and calls at another, or CSE behaves unexpectedly, inspect the decompilation of the project's own compiler (`rayanht/mwcc` for GC 1.x, `doldecomp/mweppc` for GC 2.x, `PrimeDecomp/mwcc-tools` `gc2/` for GC 1.3.2 and Wii 1.0RC1: `CInline.c`, `Iro*.c`, `CodeGen.c`, `Coloring.c`, `InterferenceGraph.c`, `StackFrame*.c`, `Peephole.c`) or trace the compile with the mwcc-tools oracle (GC 1.3, 1.3.2, 2.6, 2.7) instead of guessing spellings blindly.
- **Measure, do not transfer.** When a threshold matters and the project's compiler is not the one a rule was measured on, compile a minimal probe with the unit's exact compiler and flags (`references/compiler-versions.md`, section 10). Keep probes outside the project tree.

### Regression Testing and Worktree Safety

- **Baseline before and after.** In `dtk`-template Ninja projects, run `ninja baseline` before editing and `ninja changes_all` afterward. Read the full `changes_all` report across the entire binary, not just the function you edited: a gain in one function is not valid if a header or inline change regresses another unit.
- **Test every configured game version.** Multi-version projects (JP/US/PAL/revisions) keep separate baselines per version. Reconfigure and verify `changes_all` and DOL hash `OK` across all available versions before finishing.
- **Never run destructive git commands to test "before" vs "after".** Do not use `git checkout`, `git restore`, `git stash`, or `git reset` to undo experiments; the worktree may hold uncommitted human work. Copy files to a scratch directory and copy them back, or undo edits directly.
- **Prove every hunk.** Before finalizing a PR, revert questionable edits individually and keep only changes that demonstrably move the object toward the target or improve verified readability without regressing codegen.

## Evidence Discipline and Anti-Fakematch Rules

The goal is **human-readable, modifiable C/C++ source** that the original developers could plausibly have written, not merely byte equivalence.

### Hierarchy of Evidence

1. Original linker `.MAP` files (names, mangled signatures, sizes, section layout, symbol closure trees, and alternate/debug-link maps if present).
2. Debug strings in the binary (assert conditions, stringified parameter names, format strings, file paths).
3. Direct setters or constructors that initialize fields and related state together.
4. Allocation sizes (`count * sizeof(T)`) and parameter types of called functions.
5. Sizes and trailing weak-helper clusters of `UNUSED` map symbols.
6. Reference games sharing middleware (source-level names, field order, control flow, and asserts only; trace borrowed names back to a shipped map or binary string, and let the current game's map win on conflicts).

A name or placeholder already written in decompiled source is **not** evidence.

### Fakematches and Frame Deficits

- **Frame deficits are not evidence.** On family A, many unrelated changes (dead locals, dummy casts, invented getters) close the same 4-byte or 8-byte gap. Never commit `volatile char trash[N]`, unused locals, or dummy reference locals inside one-line accessors. If only stack offsets remain and no independent evidence (instruction diff, sibling idiom, map, or debug string) explains the missing slots, leave the function non-matching with a "frame-only" note. On families B and C unreferenced temps are dropped and frames round to 16, so a deficit there points at storage that is really used.
- **Clear probes before measuring.** Temporary probes or pads mask real fixes by holding the frame fixed so legitimate candidates score worse. Remove all probes before testing real hypotheses.
- **Run the accessor consistency test.** An unmapped inline accessor is a hypothesis. Apply it at **every** site touching that member and check `ninja changes_all`. If any function regresses, the hypothesis is refuted; remove it rather than cherry-picking sites by score. Apply the "protected field" heuristic: a class's own methods usually read its own fields raw, while external callers use getters/setters.
- **Never fabricate `UNUSED` bodies.** Reconstruct an `UNUSED` symbol only from evidence (an inline site in the same TU, an alternate debug map's call tree, or a verified reference). Without evidence, leave the stub empty. An exact byte size confirms an evidence-based reconstruction; it never validates a guess.
- **Audit the last 1-3% of near-matches.** `objdiff` scores single-operand differences lightly, so real gameplay bugs hide in 97-99.8% matches: wrong field offsets, wrong bitmasks, wrong vtable slots, wrong `bl` targets, swapped receivers, misplaced closing braces, or `min`/`max` inversions. Check data flow on every `~` line.

## Reference Guides (Load on Demand)

Read the relevant reference file when working on a specific class of problem:

- **Identifying the compiler, or checking whether a rule holds on the project's compiler (GC 1.3 to 2.7, GC 3.0, Wii):** Read `references/compiler-versions.md`.
- **Recovering TUs, headers, classes, vtables, mangling, sections, templates, or `UNUSED` symbols:** Read `references/program-structure-and-symbols.md`.
- **Fixing branches, ternaries, switches, `&&`/`||` bool chains, release-stripped asserts, or inlining decisions (statement gate, pass ladder or cost limit, pass-0 `bl`, default-arg ctors, `-inline deferred`):** Read `references/control-flow-and-inlining.md`.
- **Fixing load/store ordering, CSE, local struct scalarization, copy ctors/destructors, float/vector math (`fmadds`/`fnmsubs`/`TVec3`), loops/strength reduction, or type/signedness casts:** Read `references/loads-stores-math-and-loops.md`.
- **Fixing register swaps/rotations, `this` in `r31` vs `r28`, web splitting, allocator replay, or stack frame size/offset deficits:** Read `references/regalloc-and-stack-frame.md`.

## Gotchas

- **Order under `-inline deferred`:** Most MWCC C++ TUs compiled with `-inline deferred` emit functions in **reverse** source order relative to the linker map; TUs compiled without it emit in forward order (all families). Check the unit's compiler flags before reordering functions.
- **Family A habits on a newer compiler:** Counting to 15 statements, padding for dead inline temps, telling a ternary from an early return by its branches, and reading `lwz`/`stw` struct copies as `operator=` are all family A techniques. On B and C they give wrong answers; see `references/compiler-versions.md`.
- **Defaults differ by release:** `GC/1.3` treats plain `char` as unsigned, Wii compilers align functions to 16 and enable auto-inlining at `-O4`, and families B and C save registers through `_savegpr_NN` unless `-use_lmw_stmw on` is given. A whole unit that is slightly off everywhere is usually a flag or compiler-version problem, not a source problem.
- **Plain `static` vs `inline` fabricated helpers:** A plain `static` helper stays in the object file even when fully inlined, creating an `UNUSED` map entry. Any helper with no `UNUSED` entry in the map must be `inline` (or `static inline`).
- **`#pragma dont_inline` hides real causes:** It is evaluated once at function end, cannot target a single call site, and disables inlining of the enclosing function. Under `-inline deferred` on families A and B it has no effect on a caller it surrounds. Treat it as a temporary marker and look for the real cause in the inline pass ladder or conditional sub-expression rules.
- **Object files watched by `objdiff`:** When `objdiff` GUI is running in the background, it auto-recompiles on save. If `ninja` reports "no work to do", the object is already up to date.
- **Windows scripted edits:** Avoid `python -c` one-liners, `open(p,'wb').write(open(p,'rb').read())` truncation, PowerShell 5 quote stripping or UTF-8 BOMs, and tools that convert CRLF to LF silently. Verify scripted edits with `git diff --stat`.
