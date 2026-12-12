---
name: m2c
description: Decompile 32-bit MIPS, PowerPC, ARM, GBA, and SuperH assembly into matching-oriented C/C++ drafts using matt-kempster/m2c. Use this skill when decompiling functions or translation units from assembly (.s/.asm) from scratch, choosing m2c target triples (-t ppc, mips, gba, sh2, sh4, etc.), preparing C context files (--context) or custom stack structs (--stack-structs), generating compilable permuter input (--valid-syntax), or troubleshooting m2c control flow, globals, and type inference. Do not trigger for functions that are already close to matching (use diff tools directly) or for IDA/Ghidra-only workflows.
---

# m2c

Decompile 32-bit MIPS, PowerPC, ARM, and SuperH assembly into rough C/C++ drafts tailored for byte-matching decompilation projects using `m2c` (`https://github.com/matt-kempster/m2c`).

## When to Use

- Starting a from-scratch decompilation of an uncompiled function or an entire translation unit (TU) from GNU `as` compatible assembly (such as `dtk`, `splat`, or `spimdisasm` output).
- Getting structural orientation on control flow, stack layout, jump tables, or referenced `.data`/`.rodata`/`.bss` symbols before writing matching source.
- Refining a decompilation with preprocessed C type context (`--context`), unknown struct field inference, or custom stack variable layouts (`--stack-structs`).
- Generating syntactically valid C (`--valid-syntax`) to feed into `decomp-permuter`.
- Debugging tangled branches, loops, or type mismatches in `m2c` output.

Skip `m2c` when a function is already written and nearly matching; inspect assembly diffs (`objdiff`, `asm-differ`, `decomp-diff`) directly instead.

## Step 1: Locate `m2c`

Before running `m2c`, check where it is installed in the environment:

1. Check for an installed CLI entrypoint: `command -v m2c`
2. Check common sibling or project paths: `../m2c/m2c.py`, `./tools/m2c/m2c.py`, or a path configured in the repository's build tooling or documentation.

If `m2c` is not found locally, ask the user for the path to their local `m2c` checkout (or whether to install it from `https://github.com/matt-kempster/m2c`). Do not fall back to manual assembly translation of large functions without first checking for `m2c`.

## Step 2: Pick Target, Input Files, and Function Scope

Run `m2c` using either `m2c` (if installed as a package) or `python3 /path/to/m2c/m2c.py`:

```bash
python3 ../m2c/m2c.py -t <target> [--context ctx.c] [-f <fn>] --globals=used <asm_files...>
```

### Target Selection (`-t` / `--target`)

`m2c` parses a `platform-compiler-language` triple. Omitting compiler or language applies sensible defaults:

| Short `-t` | Expands to | Endianness / Use case |
|---|---|---|
| `mips` | `mips-ido-c` | Big-endian MIPS O32 (N64 IDO) |
| `mipsel` | `mipsel-gcc-c` | Little-endian MIPS O32 (PS1/PSP GCC) |
| `mipsee` | `mipsee-gcc-c` | Little-endian MIPS eabi64 (PS2 Emotion Engine) |
| `ppc` | `ppc-mwcc-c++` | Big-endian PowerPC (GameCube/Wii CodeWarrior) |
| `arm` | `arm-gcc-c` | Little-endian ARM |
| `gba` | `gba-gcc-c` | Little-endian ARM APCS (GBA) |
| `sh2` | `sh2-gcc-c` | Big-endian SuperH-2 (Saturn) |
| `sh4` | `sh4-shc-c` | Little-endian SuperH-4 (Dreamcast) |

Override any component explicitly when needed (for example, `-t ppc-mwcc-c`, `-t mips-gcc-c`, or `-t arm-mwcc-c++`).

### Passing Assembly and Data Sections

- Pass all relevant assembly files together (for example, `.text`, `.rodata`, `.data`, and `.bss` files if split). Providing data/rodata files lets `m2c` resolve float constants, string literals, jump tables, and global initializers.
- Use `-` as the filename to read assembly from `stdin`.
- Use `--globals=used` (default) to emit declarations and initializers for referenced globals not already in context. Use `--globals=all` to convert `.data`/`.rodata` files without decompiling functions, or `--globals=none` to omit globals.
- Use `-f <name_or_index>` (repeatable) to target specific functions. In PowerPC/CodeWarrior `dtk` assembly, copy the exact mangled symbol name from the `.fn` directive and quote it if it contains template angle brackets (`<`, `>`):

```bash
python3 ../m2c/m2c.py -t ppc -f "execute__22TNerveFireWanwanEscapeCFP24TSpineBase<10TLiveActor>" --globals=used build/asm/fireWanwan.s
```

- When decompiling an entire TU or large function, redirect output to a temporary scratch file rather than flooding terminal output, then inspect functions selectively.

## Step 3: Provide Context (C Projects Only)

`m2c` parses `--context` files with `m2c_pycparser`, which is a **C parser, not a C++ parser**.

- **For C projects (N64, PS1, GBA, C-only PPC)**: Pass one or more already-preprocessed C context files (`--context ctx.c`, repeatable). `m2c` does not run `cpp` itself (it only strips `#define`/`#undef` lines and evaluates `#ifdef M2C` / `#ifndef M2C` blocks). Most decomp repos provide a helper such as `tools/m2ctx.py` or `tools/decompctx.py` to generate a preprocessed `ctx.c`.
- **For C++ projects (such as GameCube/Wii CodeWarrior C++ codebases)**: Do **not** feed raw C++ headers or full C++ context files into `--context`; `m2c_pycparser` cannot parse classes, namespaces, templates, or references. Run `m2c` without `--context` for orientation, or craft a small pure-C context file with plain `struct` layouts and C prototypes if you need typed field access for a complex function.
- **Context caching**: `m2c` caches `foo/ctx.c` as `foo/ctx.c.m2c` and auto-regenerates it when `ctx.c` changes. Pass `--no-cache` in ephemeral or untrusted environments, and `--dump-typemap` to verify that `m2c` parsed your structs and prototypes as expected.

### Iterative Type and Stack Refinement

1. **Struct field inference**: Unknown struct regions declared as `char unk_10[4];` or typed with `UNK_*` / `M2C_UNK*` are inferred automatically across passes (`-P 2` by default; increase `-P` when decompiling multiple interacting functions). Disable with `--no-unk-inference`.
2. **Custom stack variables**: Run with `--stack-structs` to print `struct _m2c_stack_<fn>` matching the detected frame size. Copy that struct into a small C context file, rename and retype fields while keeping the exact total byte size, and re-run with `--context` to get clean local names and struct accesses.

## Step 4: Troubleshoot Rough Output

When `m2c` produces tangled control flow, wrong types, or errors, narrow down the issue with targeted flags (read `references/cli-and-macros.md` for the complete flag and `m2c_macros.h` catalog):

- **Tangled loops or conditionals**: Re-run with `--gotos-only` for a near 1-to-1 assembly translation, or `--no-andor` / `--no-switches` to disable aggressive pattern coalescing. To force only one branch into a `goto`, add `# GOTO` in a comment on that assembly line (or match another marker via `--goto PATTERN`).
- **Control-flow visualization**: Run `--visualize=c` or `--visualize=asm` with `--visualize-format=dot` (text DOT output, no Graphviz required) or `svg` (requires `graphviz`) to inspect basic-block edges.
- **Return type or register noise**: Use `--void` if a void function returns garbage; use `--reg-vars r3,r4` to collapse temps/phis for specific registers; use `--no-stack-spill` on unoptimized code; use `--union-field UnionName:field` when `m2c` picks the wrong union member.
- **Compilable output for `decomp-permuter`**: Pass `--valid-syntax` so unknown types and expressions emit macros defined in `m2c_macros.h` (`M2C_UNK`, `M2C_FIELD`, `M2C_BITWISE`, `M2C_ERROR`, etc.).
- **Parser/translation diagnostics**: Pass `--debug`, `--debug-patterns`, `--print-assembly`, or `--stacktrace` to see basic block boundaries, matched asm patterns, or failure causes.

## Step 5: Clean Up Draft Output Toward Matching Source

Treat `m2c` output as a structural draft, never as ground truth over the assembly or compiler diff:

- Replace inferred placeholder structs (`unk0`, `M2C_FIELD`), guessed casts, and `M2C_*` error/helper macros with real project types, struct fields, and inline helpers.
- Watch for common decompiler artifacts when rewriting:
  - **Repeated getter into the same pointer local** before each operation often means the original source called an inlined wrapper method.
  - **Negated fused multiply-subtract expressions** like `-(a * b - c * d)` (for example, from PowerPC `fnmsubs`) usually represent `c * d - a * b` or `b - a * c`.
  - **Overly verbose loops or extra temporaries** often collapse once you restore the real local variables, `for` loop structure, and inline helpers.
- Verify every edit against the target compiler and diff tool rather than trusting `m2c`'s semantics.

## Gotchas

- **C++ context files fail silently or error out**: `m2c`'s context parser only understands preprocessed C. Never assume `-t ppc` (which defaults to `ppc-mwcc-c++`) enables C++ `--context` parsing; the `c++` target setting handles CodeWarrior symbol demangling and output syntax, not C++ input parsing.
- **Unquoted mangled C++ names in shells**: CodeWarrior template symbols contain `<` and `>` (such as `TSpineBase<10TLiveActor>`), which bash/zsh will interpret as I/O redirection unless quoted.
- **Missing `.rodata`/`.data` files**: Passing only a `.text` assembly file hides float constants, jump tables, and string literals, producing poor output or unresolved symbols. Include sibling data/rodata assembly files or use a combined TU `.s` file.
- **Stack struct size mismatch**: Custom `struct _m2c_stack_<fn>` declarations must match the exact stack frame size detected by `m2c`, or `m2c` will fail with an error.
- **Stale `.m2c` cache files**: Add `*.m2c` to `.gitignore` so context cache files are never committed to a project repository.
