# m2c CLI Flags and Macro Reference

Load this reference when you need exact `m2c` CLI options, formatting flags, context preprocessing rules, or meanings of `m2c_macros.h` macros emitted in `--valid-syntax` mode.

## Input and Context Options

- `filename [filename ...]`: One or more GNU `as` compatible assembly files. Use `-` to read from `stdin`.
- `--context C_FILE`: Preprocessed C context file (structs, typedefs, globals, prototypes). May be specified multiple times.
- `--no-cache`: Disable writing/reading `*.m2c` parsed context cache files.
- `-D SYM[=VALUE]`, `-U SYM`: Define or undefine symbols for `#ifdef` / `.ifdef` directives in assembly files.
- `--incbin-dir DIR`: Add search path for `.incbin` directives in assembly files (repeatable).

### Context File `#ifdef M2C` Preprocessing

`m2c` does not run a full C preprocessor on `--context` files. It strips `#define`/`#undef` lines and evaluates only `#ifdef M2C` / `#ifndef M2C` blocks:

```c
#ifdef M2C
typedef int MyPlatformInt;
#else
typedef long MyPlatformInt;
#endif
```

Avoid other preprocessor conditionals in `--context` files; preprocess them first with `cpp` or the project's context generator script.

## Output and Debugging Options

- `-f FN`, `--function FN`: Function name (raw assembly symbol or demangled C name) or 0-based function index in the input. Repeatable.
- `--globals {all,used,none}`: Control emitted global declarations and initializers (default: `used`).
- `--stack-structs`: Emit template `struct _m2c_stack_<fn>` definitions for each function's stack frame.
- `--debug`: Print basic block boundaries, labels, and debug notes inline.
- `--debug-patterns`: Dump assembly after each matched assembly pattern.
- `--print-assembly`: Print the parsed assembly of each function before its C output.
- `--dump-typemap`: Dump all parsed structs and functions from `--context` and exit.
- `--stacktrace`: Print full Python tracebacks on `DecompFailure`.
- `--stop-on-error`: Abort immediately on the first decompilation error.
- `--visualize [{asm,c}]`: Emit a control-flow graph (`c` by default when flag is given without a value).
- `--visualize-format {dot,svg}`: Format for `--visualize` (default: `svg`, which requires `graphviz`; use `dot` for plain text DOT output).

## Analysis Options

- `-t TARGET`, `--target TARGET`: `platform[-compiler[-language]]` triple. Default: `mips-ido-c`.
  - Platforms: `mips`, `mipsel`, `mipsee`, `ppc`, `arm`, `gba`, `sh2`, `sh4`.
  - Compilers: `ido`, `gcc`, `mwcc`, `shc`.
  - Languages: `c`, `c++`.
- `-P N`, `--passes N`: Number of translation passes for cross-function and struct type inference (default: `2`).
- `--void`: Assume decompiled functions return `void`.
- `--gotos-only`: Disable loop and structured `if` recovery; emit `goto` statements for all branches.
- `--no-switches`: Disable coalescing irregular `if`-trees into `switch` statements (jump-table switches remain).
- `--no-andor`: Disable combining branches into `&&` / `||` expressions.
- `--no-unk-inference`: Disable type inference for unknown struct fields (`unk_*`, `UNK_*`, `M2C_UNK*`) and untyped globals.
- `--no-stack-spill`: Disable stack spill detection (useful on unoptimized code where stack slots are real locals).
- `--heuristic-strings`: Heuristically detect ASCII strings in `.rodata` even without `.ascii`/`.asciz` directives.
- `--reg-vars REGS`: Comma-separated list of registers to represent as single variables instead of temps/phis.
- `--goto PATTERN`: Emit a `goto` for any branch instruction on a line containing `PATTERN` (default: `GOTO`). Repeatable.
- `--union-field STRUCT:FIELD`: Force `m2c` to select `FIELD` when accessing union `STRUCT` (repeatable).
- `--disable-gc`: Disable Python GC for faster batch runs at the cost of higher memory use.

## Formatting Options

- `--valid-syntax`: Emit compilable C using `m2c_macros.h` macros for unknowns and unhandled instructions.
- `--allman` / `--knr`: Brace placement style (mutually exclusive).
- `--indent-switch-contents`: Indent `switch` bodies an extra level.
- `--pointer-style {left,right}`: Place `*` next to type (`left`) or variable (`right`, default).
- `--unk-underscore`: Emit `unk_X` instead of `unkX` for unknown struct fields.
- `--hex-case`: Format `switch` `case` labels in hexadecimal.
- `--comment-style {multiline,oneline,none}`: Comment syntax (default: `multiline`).
- `--comment-column N`: Column to align trailing comments to (`0` disables alignment; default: `52`).
- `--no-casts`: Suppress emitted type casts.
- `--zfill-constants`: Zero-pad hex constants to their type width.
- `--force-decimal`: Format integer constants in decimal instead of hex.
- `--deterministic-vars`: Name temp/phi variables from asm locations rather than incrementing counters.
- `--descending-regs`: Sort register variables in descending register number order.
- `--backwards-bss`: Reverse `.bss` variable ordering relative to assembly.

## Common `m2c_macros.h` Macros (`--valid-syntax`)

When `--valid-syntax` is enabled, `m2c` replaces unparseable placeholders (`?`, raw field offsets, unhandled ops) with macros defined in `m2c_macros.h`:

- `M2C_UNK`, `M2C_UNK8`, `M2C_UNK16`, `M2C_UNK32`, `M2C_UNK64`: Unknown scalar types.
- `M2C_FIELD(expr, type_ptr, offset)`: Raw pointer-offset field access (`*(type_ptr)((s8 *)(expr) + (offset))`).
- `M2C_BITWISE(type, expr)`: Bitwise reinterpret cast between types (such as float/int bit reinterpretation).
- `M2C_LWL`, `M2C_FIRST3BYTES`, `M2C_UNALIGNED32`: Unaligned load patterns (MIPS).
- `M2C_MEMCPY_ALIGNED`, `M2C_MEMCPY_UNALIGNED`, `M2C_STRUCT_COPY`: Inlined copy/struct-copy instruction sequences.
- `M2C_CARRY`, `M2C_OVERFLOW(a)`: Carry or overflow flags from partially modeled arithmetic instructions.
- `M2C_ERROR(desc)`: Unhandled instruction or translation failure; inspect the underlying assembly at that point.
- `M2C_TRAP_IF`, `M2C_BREAK`, `M2C_SYNC`, `M2C_DCACHE_*`, `M2C_ICACHE_*`, `M2C_PREFETCH*`: Architecture-specific trap, sync, and cache instructions.
- Bit/math helpers: `GLUE_F64`, `MULT_HI`, `MULTU_HI`, `DMULT_HI`, `DMULTU_HI`, `CLZ`, `REVERSE_BITS`, `ROTATE_RIGHT`, `ARM_RRX`, `BSWAP32`, `BSWAP16`, `BSWAP16X2`.
- SuperH helpers: `M2C_LOAD_SR`, `M2C_LOAD_GBR`, `M2C_LOAD_VBR`, `M2C_STORE_SR`, `M2C_STORE_GBR`, `M2C_STORE_VBR`, `M2C_CMP_STR`, `M2C_TAS_B`.
