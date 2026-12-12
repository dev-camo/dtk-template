# MWCC Compiler Versions and What Changes Between Them

Read this first on any project, before applying a numeric rule from the other references. Most thresholds in this skill were first measured on `GC/1.2.5`. This file says which of them hold on other compilers and what replaces them.

Everything in the tables below was measured by compiling the same probe sources with all 20 compilers (`GC/1.0` to `GC/2.7`, `GC/3.0a3` to `GC/3.0a5.2`, `Wii/1.0RC1` to `Wii/1.7`) with `-proc gekko -O4,p -inline auto -fp_contract on -str reuse -Cpp_exceptions off -RTTI off`, unless a row names other flags. Statements taken from the decompiled compiler sources instead are marked *(source)*.

## 1. Three Code Generators

The 20 compilers fall into three families. Inside a family, output is nearly identical; between families almost every function differs.

| Family | Compilers | Front end | `.comment` bytes 0x0B-0x0F |
|---|---|---|---|
| **A** | `GC/1.0`, `1.1`, `1.2.5`, `1.2.5n` | 2.3.3 | `08 02 03 00 01` |
| **B** | `GC/1.3`, `1.3.2` | 2.4.2 | `0A 02 04 02 01` |
| **B** | `GC/2.0`, `2.5`, `2.6`, `2.7` | 2.4.7 | `0A 02 04 07 01` (`0B` for 2.7) |
| **C** | `GC/3.0a3`, `3.0a5`, `3.0a5.2` | 4.1 / 4.2 | `0E 04 00 00 01` (a3), `0F ...` (a5+) |
| **C** | `Wii/1.0RC1` to `Wii/1.7` | 4.2 / 4.3 | `0F 04 00 00 01` |

Patched compilers (`1.1p1`, `1.3.2r`, `2.0p1`, `3.0a3p1`, `Wii/0x4201_127`, and project-specific builds such as mweppc's `2.0p2`) belong to the family of the release they patch and differ only in the narrow behaviour the patch targets (for the 2.0 patches: aliasing and scheduling of small-data globals and float literals).

How many functions changed between neighbouring releases, out of 175 probe functions:

| Step | Functions that differ | What changed |
|---|---|---|
| 1.0 -> 1.1 -> 1.2.5 | 0 | Nothing observed |
| 1.2.5 -> 1.2.5n | 51 | Epilogue order only: `addi r1` before `mtlr r0` |
| 1.2.5n -> 1.3 | 144 | Family A to B |
| 1.3 -> 1.3.2 | 16 | Plain `char` and the auto-inline gate (below) |
| 1.3.2 -> 2.0 -> 2.5 -> 2.6 -> 2.7 | 0 | Differences exist but are narrow (section 7) |
| 2.7 -> 3.0a3 | 129 | Family B to C |
| 3.0a3 -> 3.0a5 -> 3.0a5.2 | 0 | Nothing observed |
| 3.0a5.2 -> Wii 1.0RC1 | 43 | Switches, aliasing, defaults (section 6) |
| Wii 1.0RC1 -> 1.0 | 2 | Local-static symbol names |
| Wii 1.0 -> 1.1 -> 1.3 -> 1.5 | 0 | Nothing at `-O4,p`; inlining at `-O4,s` changes at 1.5 |
| Wii 1.5 -> 1.6 -> 1.7 | 1 | `@NNN` numbering only |

A count of 0 means "no difference in these probes", not "the same compiler". Always build with the project's exact compiler.

## 2. Identifying the Compiler of a Target

1. **Read the `.comment` section** of an original object or library member, if one survives (SDK libraries, middleware `.a` files): `powerpc-eabi-objdump -s -j .comment file.o`. Byte 0x0B is the format version and bytes 0x0C-0x0E the front-end version (table above). Objects split from a DOL by `dtk` have no original `.comment`.
2. **Read the prologue** of any non-leaf function:

   | Family | Prologue | Other tells |
   |---|---|---|
   | A | `mflr r0; stw r0,4(r1); stwu r1,-N(r1)` | `addi rD,rS,0` used as a register move; frames in multiples of 8; `stmw`/`lmw` |
   | B | `stwu r1,-N(r1); mflr r0; stw r0,N+4(r1)` | Only `mr`; frames in multiples of 16; `bl _savegpr_NN` / `_restgpr_NN` |
   | C | Same as B | Tail calls (`b callee` with no frame); destructors test the delete flag with `cmpwi`, not `extsh.` |

3. **Narrow it down inside the family** by compiling a matched unit with each candidate (`unit.score` with `compiler=...` in mwcc-tools, or a second `mw_version` in `configure.py`) and comparing per-function scores:
   - `1.2.5` against `1.2.5n`: `mtlr r0; addi r1,r1,N; blr` (1.2.5 and older) against `addi r1,r1,N; mtlr r0; blr` (1.2.5n).
   - `1.3` against `1.3.2`: `1.3` treats plain `char` as unsigned (`lbz` alone) where every other release sign-extends (`lbz; extsb`), and its `-inline auto` gate is 15 statements where `1.3.2` to `2.7` use 30.
   - `3.0` against Wii: section 6.
4. **One game can use several compilers.** SDK libraries, MSL, middleware and game code were often built with different releases. Check each library separately and set `mw_version` per library.

## 3. Inlining

This is the largest difference between families. The statement gate, the pass ladder and the "conditional sub-expression" rule in `control-flow-and-inlining.md` describe family A.

### Limits

Depth 0 is a call written in the function being compiled; depth 1 is a call uncovered by expanding a depth-0 call, and so on. Bodies below are counted in statements of the form `g += a;` plus one `return`.

| | Family A | Family B | Family C |
|---|---|---|---|
| `-inline auto` gate for functions not declared `inline` | 15 statements | 15 on `1.3`; **30** on `1.3.2` to `2.7` | 15 |
| `-O4` turns `-inline auto` on by itself | No | No | Wii only (not `GC/3.0`) |
| Size limit on `inline` and in-class bodies at depth 0 | None | About 30 statements (25 at `-O4,s`) | None at `-O4,p` |
| Size limit at depth 1, 2, 3 | 10 / 7 / 3 statements | Same as depth 0 | Same as depth 0 |
| Deepest level that can expand | 3 | 7 | 7 |
| In-class bodies exempt from the size limit | Yes (there is none at depth 0) | **No** | Yes |

- **Family B uses a cost model, not a statement count.** Each expression node adds to the cost of a body, nested inlinable calls are costed recursively, and the body is rejected above a threshold *(source: `CInline_EstimateSizeOfFunc`, `inline_max_size`)*. "About 30 statements" is what the threshold comes to for one-operator statements; a body with larger expressions is rejected sooner, and a member function was accepted one statement later than a free function. On `1.3.2`, `2.6` and `2.7` read the exact cost with the mwcc-tools oracle (`views.inline_cost`, `views.near`) instead of counting statements.
- **`#pragma inline_bottom_up off` restores the ladder on families B and C** (10 / 7 / 3 on B with the depth-0 cost limit kept; 12 / 9 / 4 on C). If a family B or C target shows the family A signature (a trivial accessor left as `bl` right beside an inlined copy of itself), look for this pragma in the original build before anything else.
- **`-inline level=N`** caps the depth at `N` levels on every family. On family A it also removes the 10 / 7 / 3 size limits.
- **Family C at `-O4,s`** inlines a body only when the expansion is not larger than the call it replaces: in the probe, 4 statements or fewer on `GC/3.0` to `Wii/1.3`, and only a 1-statement body on `Wii/1.5` and later. Wii games built for size therefore keep many small `inline` functions as weak out-of-line copies.

### Eligibility

| Rule | A | B | C |
|---|---|---|---|
| Callee with control flow stays `bl` on the right of `&&`/`\|\|` or in a `?:` arm | Yes | No, it is inlined | No, it is inlined |
| Varargs callee is never inlined | Yes | Yes | No, it is inlined |
| By-value class parameter with a destructor blocks inlining | Yes | Yes | Yes |
| Function template instance not declared `inline` stays `bl`, even with `-inline auto` | Yes | Yes | Yes |
| Class template member defined outside the class without `inline` stays `bl` | Yes | Yes | Yes |
| `inline` function called before its definition stays `bl`; `-inline deferred` inlines it | Yes | Yes | Yes |
| `-inline deferred` emits functions in reverse source order | Yes | Yes | Yes |
| `#pragma dont_inline on` around a caller still works under `-inline deferred` | No | No | Yes |

## 4. Optimizer and Code Selection

| Behaviour | A | B | C |
|---|---|---|---|
| Repeated `g += a;` on a global | Load, add, store each time | Loads forwarded; every store kept | One load, one store |
| `p->f = a; p->f = a + 1;` | Both stores | Both stores | First store removed |
| `if (a < b) {}` leaves dead compare code | Yes | No | No |
| `d < 0 ? 0 : d`, `a < 0 ? -a : a`, `a < b ? false : true` | Compare and branch | Branchless (`srawi`/`andc`, `srawi`/`xor`/`subf`, `subfc`/`adde`) | Branchless |
| `a == 8 \|\| a == 9 \|\| a == 10` | `addi; cmplwi; bgt` range test | Range test plus a second compare | Branchless (`subfic`/`orc`/`srwi`) |
| `bool r = (a < b && b < c) \|\| a == c;` | Flag temps in two registers, `clrlwi.` merge | Direct branches, one register | Direct branches, one register |
| `(a & 0x80) != 0`, `a == 0`, `a != 0` | Longer forms (`neg; addic; subfe; clrlwi`) | Short forms (`rlwinm`; `cntlzw; rlwinm`) | Short forms (`cntlzw; srwi`) |
| `a * 7`, `a * 3` | `mulli` | `mulli` | Shift and subtract/add |
| Struct assignment `*a = *b` of three floats | Word copies (`lwz`/`stw`) | Member-typed copies (`lfs`/`stfs`) | Member-typed copies |
| Struct assignment of four `u8` | One `lwz`/`stw` | Four `lbz`/`stb` | Four `lbz`/`stb` |
| Load through a `const T*` parameter in the caller and again in an inlined callee | One load | Two loads | Two loads |
| `o->m4` reloaded after a store to an unrelated global `int` | Yes | Yes | `GC/3.0`: yes. Wii: no, the load is reused |
| Call in tail position | `bl` + epilogue | `bl` + epilogue | `b callee`, no frame when none is needed |
| Update-form loads from pointer walks (`*d++ = *s++` three times) | `lbzu` appears | Plain `lbz` with displacements | Plain `lbz` with displacements |
| Register move spelled `addi rD,rS,0` | Often | Never | Never |
| Whole-function `asm` turns the peephole off for later functions | Yes | No | No |

Consequences for the other references:

- "Every write in source appears in assembly" and "duplicate writes mean duplicate source writes" hold on A and B. On C a missing store can be a store the compiler removed.
- "A ternary and an early return have different signatures" holds on A. On B and C both compile to the same branchless code for simple integer selects, so the assembly does not tell them apart.
- "`operator=` copies words, `set()` copies floats" holds on A. On B and C a float-typed copy does not prove a `set()` call.
- A dead `subfc`/`subfze` pair or other dead compare from a stripped assert is a family A signature. On B and C a stripped assert usually leaves only its loads and its statement count.

## 5. Stack Frames and Saved Registers

| | A | B and C |
|---|---|---|
| Frame size rounded to | 8 | **16** |
| Smallest frame of a non-leaf function | 8 | 16 |
| LR save | `stw r0,4(r1)` before `stwu` | `stw r0,N+4(r1)` after `stwu` |
| Dead slots for unused temps of inlined calls | Kept | **Dropped** *(source: `compress_data_area` removes unreferenced locals before sizing)* |
| GPR saves at `-O4,p` | `stw` each for 1 to 4 registers, `stmw` for 5 or more | `stw` each for 1 to 4, `bl _savegpr_NN` for 5 or more |
| GPR saves at `-O4,s` | `stmw` from 2 registers | `bl _savegpr_NN` from 3 registers |
| GPR saves with `-use_lmw_stmw on` | No effect | `stmw`/`lmw` wherever a call would be used |
| FPR saves | `stfd` each (`_savefpr_NN` from 2 at `-O4,s`) | `stfd` each up to 3, `_savefpr_NN` from 4 (from 3 at `-O4,s`) |
| `new T[n]` cookie for a class with a destructor | 8 bytes | 16 bytes |

- The frame formula in `regalloc-and-stack-frame.md` becomes `round16(...)` on B and C, so one 4-byte slot changes the frame by 0 or 16.
- **The "what reserves a stack slot" table is family A only.** A probe with inline getters on an embedded member, a pointer member and a global gave frames of 24 and 40 bytes on A and 16 bytes on every B and C compiler. On B and C a frame deficit comes from storage that is really referenced (address-taken locals, struct temps, conversion slots), not from dead inline temps, and zero-instruction probes such as `(void)getGlobal();` reserve nothing.
- Declaration order and callee-saved registers behave the same on all three families: the first-declared local gets the highest register, `this` and arguments rank below locals. The allocator is the same code from `1.3` to `2.7` *(source)*. Family C adds iterated coalescing, so a return value is moved straight into its callee-saved register where B goes through `r0` (`mr r0,r3; ...; mr r31,r0`).

## 6. Symbols, Sections and Mangling

| | A | B | `GC/3.0` | Wii |
|---|---|---|---|---|
| Anonymous namespace | `f__9@unnamed@Fv` | `f__17@unnamed@file_cpp@Fv` | As B | As B |
| Function template instance | `tf<i>__Fi` | `tf<i>__Fi` | `tf<i>__Fi_i` (return type appended) | As 3.0 |
| Function-local static and its guard | `s$23`, `init$24` (local) | `s$50`, `init$51` (local) | `s$66`, `@GUARD@s$66` (local) | `@LOCAL@f__Fv@s`, `@GUARD@f__Fv@s` (weak); `1.0RC1` still uses the 3.0 names |
| Static initializer | `__sinit_file_cpp` | `__sinit_file_cpp` | `__sinit_\file_cpp` | `__sinit_\file_cpp` |
| `template class L<int>;` emits members as | Global | Global | Weak | Weak |
| `const char* names[] = {"a", "b"};` (8 bytes, unsized) | `.data` | `.sdata` | `.sdata` | `.sdata` |
| `extern const int k = 7;` | `.sdata` | `.sdata2` | `.sdata2` | `.sdata2` |
| Default `.text` alignment at `-O4` | 4 | 4 | 4 | **16** (pass `-func_align 4` if the target packs functions) |
| Small dense `switch` | Binary search (`beq`/`bge` pairs) | As A | As A | Linear `cmpwi`/`beq` chain |

The `@NNN` counter is shared in every family, but the number of IDs each construct consumes differs (the same file gave `@4, @6, @8` on A and `@7, @12, @17` on B and C). The ID-gap table in `program-structure-and-symbols.md` is family A only; on other compilers measure the gaps with the project's own compiler before reading anything into them.

## 7. Differences Inside Family B

From the decompiled sources of `1.3.2` to `2.7` *(source; not all reproduced in probes)*:

- **2.0 and later** fold `(x & bit) ==/!= constant` against the real mask, add shorter forms for unsigned compares with 0, and emit `li; or`/`li; xor` for small negative constants where `1.3.2` uses `oris`+`ori`.
- **2.0 and later** keep a load through a `const T*` parameter alive across pointer stores and calls; `1.3.2` reloads.
- **2.5 and later** hoist loads through pointer-to-const parameters and loads of local statics out of loops that store through other pointers, and reload less around indexed accesses to a known object.
- **2.5 and later** fold a lone `++`/`--`/`op=` into its use with the type of the use; expect an extra `extsb`/`extsh`/`clrlwi` on `char`/`short` values compared with 2.0.
- **2.5 and later** do not strength-reduce `iv >> k` or `iv / c` unless the step is a multiple of the divisor.
- **Bitfield layout** has three variants: 2.0, 2.5, and 2.6/2.7.
- **Before 2.0**, relocations against pooled data name the pool section; from 2.0 they name the object's own symbol.
- A source file **name of 64 or 65 characters** overruns a buffer in the 2.x compilers and can change generated code; keep original file name lengths.

## 8. Flags That Exist or Matter Only on Some Compilers

| Flag or pragma | Compilers | Effect |
|---|---|---|
| `-use_lmw_stmw on` | B, C | `stmw`/`lmw` instead of `_savegpr`/`_restgpr` calls |
| `-char signed` / `unsigned` | All | Pass it explicitly; only `GC/1.3` defaults to unsigned |
| `-func_align N` | All | Needed on Wii to undo the `-O4` default of 16 |
| `-ipa file` | C only | Whole-file inlining; changes function emission order and the register order of inlined locals. A and B reject the flag |
| `#pragma inline_bottom_up off` | B, C | Brings back the family A pass ladder |
| `-inline level=N` | All | Depth cap; removes the ladder size limits on A |
| `-O4,s` | All | Lowers the inline cost limit on B and applies the call-size test on C |

## 9. Tools per Compiler

| Compiler | Decompiled source to read | mwcc-tools oracle trace | Native Linux build |
|---|---|---|---|
| `GC/1.0` to `1.2.5n` | `rayanht/mwcc` | No (`1.2.5n` runs in process, build only) | No |
| `GC/1.3` | `rayanht/mwcc`, `henriquegemignani/mwcc` (`build-1.3`) | Yes (native oracle) | No |
| `GC/1.3.2` | `PrimeDecomp/mwcc-tools` (`gc2/`) | Yes | No |
| `GC/2.0`, `2.5` | `doldecomp/mweppc` | No | Yes (mweppc) |
| `GC/2.6`, `2.7` | `doldecomp/mweppc` | Yes | Yes (mweppc) |
| `GC/3.0a*` | None | No | No |
| `Wii/1.0RC1` | `PrimeDecomp/mwcc-tools` (`gc2/`, `VERSION_WII_1_0RC1`; research notes in `gc2/research/`) | Partial, opt-in | No |
| `Wii/1.0` to `1.7` | None; `Wii/1.0RC1` is the nearest | No | No |

File names are stable across these trees: `CInline.c` (inliner), `Iro*.c` (IR optimizer), `CodeGen.c`, `Coloring.c`, `InterferenceGraph.c`, `StackFrame*.c`, `Peephole.c`, `Alias.c`, `Scheduler.c`.

## 10. Measuring a Rule on the Project's Compiler

When a rule in this skill is not listed above, or the project uses a compiler between two measured ones, measure instead of assuming:

1. Write the smallest source that isolates the rule: one function per variant (for example the same body with 14, 15, 16 statements, or the same call at depth 0, 1, 2).
2. Compile it with the project's exact compiler and the unit's exact flags (`ninja -t commands <object>` prints them). Optimization level, `-inline` options and `-O4,s` against `-O4,p` all move the thresholds above.
3. Disassemble with `powerpc-eabi-objdump -dr` and compare the variants with each other, not with another compiler.
4. Keep the probe out of the project tree, and record the result with the compiler version next to it.
