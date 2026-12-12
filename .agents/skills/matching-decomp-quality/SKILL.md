---
name: matching-decomp-quality
description: Use this skill when writing, reviewing, refactoring, or auditing byte-matching decompilation C or C++ code (matching functions, recovering types and structs, cleaning up fake matches, checking portability or shiftability, or reviewing AI-assisted decomp PRs). Enforces plausible, human-readable, portable, and shiftable source rather than mere byte equivalence. Avoid triggering for static recompilation pipelines or clean-room engine rewrites that do not target byte-identical output with the original compiler.
---

# Matching Decomp Quality

Ensure byte-matching decompilation code is not just byte-identical under the original compiler, but plausible, well-typed, shiftable, and portable source that the original developers could reasonably have written.

## When to Use

- Decompiling or matching a function, translation unit, or module against a target binary
- Running a cleanup or refactoring pass on newly matched functions to remove fake matches and decompiler artifacts
- Recovering structs, classes, inheritance hierarchies, enums, headers, or inlined helpers across related functions
- Reviewing human or AI-assisted matching decompilation diffs before committing or merging

## Core Standard: Byte-Matching Is Necessary, Not Sufficient

A byte match proves only that one historical compiler lowered your C/C++ into the target instructions. It does not prove that your code has the right types, valid C/C++ semantics, shiftability, or portability across compilers, ABIs, pointer widths, or endianness.

Judge every matched function against four pillars:

1. **Structural truth**: Data accesses go through real, single-definition structs, classes, arrays, enums, and bitflags - never raw byte-offset pointer arithmetic, synthetic offset-view wrappers, or per-function shadow structs.
2. **Author plausibility**: Control flow, variable lifetimes, C++ inheritance/special members, helper calls, and expressions look like code a studio programmer of that era would write, not an adversarial puzzle solved against register allocation.
3. **Shiftability**: Inserting, resizing, or relocating code or data still builds and runs cleanly because no hardcoded ROM/RAM addresses, raw jump-table blobs, or unlinked offsets remain.
4. **Portability and UB safety**: The code has consistent prototypes, valid return paths, and no silent reliance on historical compiler/ABI quirks (or guards unavoidable quirks behind the project's `AVOID_UB` / `NON_MATCHING` macro).

## Evidence Discipline

Every name, helper, and function body needs binary evidence. A guess that compiles to the right bytes is not evidence: many different sources compile to the same bytes.

Rank evidence from strongest to weakest:

1. Shipped linker maps, PDBs, DWARF, or RTTI strings from the target binary
2. Embedded debug strings, assert conditions, or parameter-registration macros
3. Callers, setters, and allocation sizes (`count * sizeof(T)`)
4. Unused/dead-stripped symbol metadata (sizes and emitted weak-symbol clusters)
5. Sibling titles' *shipped* maps or strings (verified against the target binary; never borrow another compiler's register/frame layout)

Treat previously written decompiled source (including your own earlier edits or another decomp's unverified symbol files) as a hypothesis, not proof. Never fabricate the body of a dead-stripped/unused function by tuning a guess until its byte size matches; leave unproven dead stubs empty.

## Workflow

### 1. Ground in Project Conventions and Scope First

- Read `AGENTS.md`, `CONTRIBUTING.md`, style guides, and nearby already-matched files in the same subsystem.
- Respect project boundaries: check for forbidden SDK/middleware directories and strict clean-room policies before editing.
- Reuse existing headers, typedefs, enums, macros, and authentic SDK/middleware/standard library headers. Follow Include What You Use (include the unit's own main header first, then headers for every symbol used) so headers stay self-contained; never re-declare SDK functions inline in `.c`/`.cpp` files or hand-decompile standard library templates from scratch.
- Record a full-project baseline before making broad edits, and never use destructive git commands (`git checkout`, `git restore`, `git reset`, `git stash`) in a shared worktree to test before/after states.

### 2. Recover Types and Layout Before Chasing the Final Percent

When a function is close (for example, 85-98% match) and fighting register allocation or load/store instructions, stop permuting expressions and check the types first:

- Instruction mismatches like halfword vs. word loads, sign-extension ops, or unexpected shifts almost always indicate wrong field width, signedness, or struct layout.
- Define each struct or class **once** in a shared header (use forward declarations to break cycles, never duplicate definitions or per-function `namespace fn_XXXXXX` shadow structs).
- Lock recovered layouts with ABI-scoped and version-scoped compile-time checks (`CHECK_SIZEOF` / `CHECK_OFFSETOF` / `STATIC_ASSERT` active only under the target compiler/version macro so 64-bit host builds and IDEs still compile cleanly).
- Use tools or scripts for hex/decimal conversions, struct offsets, and instruction counts instead of mental math.

### 3. Iterate Structurally, Not by Guessing Spellings

- Fix diffs in priority order: (1) control flow and function call order (`|`, `<`, `>`), (2) memory load/store ordering (calls and stores invalidate cached loads), (3) operand/register differences (`~`) last.
- Make one change at a time, rebuild, and prove every hunk before keeping it. When two spellings both match, choose the one that invents nothing and matches the file's existing idioms.
- Apply the **accessor consistency test**: test any hypothesized (non-map-proven) inline accessor across *every* call site in the codebase and inspect the full project diff. If it improves one function and regresses another, the hypothesis is refuted; never score-shop by applying it selectively.
- Inspect data flow on every operand-only (`~`) diff: serious logic bugs (wrong field offset, wrong vtable slot, wrong bitmask, swapped stores, inverted `min`/`max`) routinely hide inside 97-99.8% "almost-matched" functions.
- If a compiler decompilation or source exists for your target compiler, read the compiler's behavior to explain stubborn scheduling/register puzzles instead of guessing for hours (understanding the compiler still never justifies a fake match).
- For detailed positive and negative patterns (including AI-specific failure modes), read `references/patterns-and-antipatterns.md`.
- For C++ projects (vtables, destructors, RTTI, anonymous namespaces, deferred inlining, templates, and `.ctors`), also read `references/cpp-matching-guide.md`.

### 4. Run a Dedicated Cleanup Pass After Matching

Treat the first 100% byte match as a draft, not the finish line:

1. Remove any speculative temps, marker calls, stack pads/probes, extra blocks, fake `volatile` casts, `#pragma` hacks, or `goto`s one by one while re-verifying the match.
2. Replace magic numbers and hardcoded `memcpy` byte counts with named constants, enums, bitflags, typed struct assignments, or `sizeof(...)` / `ARRAY_COUNT(...)` where supported by evidence.
3. Rename functions, parameters, and locals using binary evidence. Keep parameter names identical between header declarations and source definitions, keep uncertain names clearly prefixed per project convention (for example, `unk_`, `field_0x`, or `fn_`), keep provenance clear between proven and inferred names, and tag binary addresses with the region/version when multiple builds exist.
4. Confirm no unrequested changes were made to the build harness, linker script, checksums, or comparison tooling.

### 5. Triage Frame Deficits, Quirks, and Non-Matches Honestly

- **Frame deficits are diagnostics, not evidence**: Temporary stack-padding probes may confirm instructions match modulo stack frame, but must be removed before measuring anything else or committing. If only stack offsets still differ, leave the function honestly nonmatching ("frame-only") instead of committing unused locals, extra ref locals in one-line getters, or self-getters on a class's own fields.
- Never fabricate a `struct Hack : Pad<N>` fake vtable shim, raw offset cast, or `#pragma optimize` hack just to turn a progress bar green. Leaving a function honestly marked `Not matching:` with the exact register or schedule diff is strictly better than merging unreadable fake-matched code.
- Document genuine original-developer bugs directly above the site (for example, `//! @bug ...`) instead of silently altering retail behavior or leaving them unexplained. When a localized matching workaround or UB fix is required, guard UB behind the project's portability macro (`#ifdef AVOID_UB` or `#ifdef NON_MATCHING`) and add a brief, factual `Matching workaround:` comment explaining *what* compiler behavior forces it.

### 6. Verify Beyond the Byte Diff

Before considering a function or PR done, run every available check:

- [ ] **Automated static quality audit**: Run `python3 scripts/audit_decomp.py <changed-files-or-dir>` and resolve all high-severity findings.
- [ ] **Full-project & multi-version regression check**: Verify zero regressions across all units and all supported regions/versions, not just the edited function.
- [ ] **Modern compiler check**: Compile with a strict modern host compiler (for example, `gcc`/`clang -fsyntax-only -Wall -Wextra -Wstrict-prototypes -Wmissing-prototypes -Wreturn-type`) with `AVOID_UB` enabled when supported.
- [ ] **Single-prototype audit**: Every called function has one authoritative prototype in a shared header matching its definition (exact arity, return type, signedness, variadic status, and parameter names).
- [ ] **Shiftability and portability review**: Check for ABI leftovers, endianness/bitfield assumptions, 32-bit pointer casts, and unlinked data. Load `references/portability-and-ub.md` whenever auditing for portability, porting readiness, or subtle UB.

## Gotchas

- **Optimizing the checker instead of the code**: Agents chasing a green diff can drift into editing build scripts, relaxing comparison flags, smuggling inline `__asm`, or stacking fake-match hacks. Never alter verification harnesses to force a pass.
- **Function-island type silos**: Matching functions in isolation leads to per-function namespaces (`namespace fn_XXXXXX`), duplicated local structs, and synthetic `FooOffset08View` or `Pad<N>` shims. Always reconcile types in shared headers as soon as two functions touch the same object.
- **Permuter tunnel vision**: Brute-force code permuters often emit unnatural mutations (dummy assignments, bizarre casts, shuffled dead code) that agents then treat as structural signal and propagate across files. Use permuters only as a last-resort diagnostic, then rewrite the insight cleanly.
- **Circular self-citation and fabricated dead code**: Treating guessed names from earlier commits as evidence, or tuning an UNUSED function's guessed body to hit a map byte size, bakes fiction into the codebase.
- **Silent UB hidden by deterministic old compilers**: Missing return statements, wrong prototypes, and mismatched `u8`/`s32` parameters can match 100% on legacy console/x86 ABIs while silently breaking on x86-64, ARM64, or WebAssembly. Always pair byte diffs with modern-compiler warning checks.
