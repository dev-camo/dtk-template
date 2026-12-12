# Program Structure, Symbols, Sections, and Templates

Use this reference when reverse-engineering a new translation unit (TU) from a linker `.MAP` file, reconstructing class hierarchies and vtables, resolving symbol linkage/sections/mangling, handling `UNUSED` symbols, or controlling template instantiation.

**Compiler scope:** Linkage, vtable layout, `UNUSED` handling and `-inline deferred` ordering are the same on all compilers. Symbol spellings, a few section placements, explicit-instantiation linkage and the `@NNN` gap table depend on the family; see `compiler-versions.md`, section 6.

## 1. Reversing a TU from a Linker `.MAP` File

Object files (`.o`) correspond 1-to-1 with `.c`/`.cpp` translation units, and `.MAP` files list the source filename and the `.a`/`.rel` library each object belonged to.

### Scaffolding Workflow

1. Filter all lines mentioning `<FileName>.cpp` (or `.c`) from the `.MAP` file.
2. Separate the hierarchical symbol-closure tree (top section, lines with depth numbers like `42]` and `>>>` weak-emission markers) from the flat section layouts (`.init`, `.text`, `.rodata`, `.data`, `.sdata`, `.sbss`, `.bss`, etc.).
3. Define every function and global variable listed for the TU, respecting linkage (`static`, anonymous namespace, global, or omitting weak header inlines from the `.cpp`) and emission order, **including `UNUSED` symbols**. Use `void` as a temporary return type until the body is decompiled.
4. Group `.cpp` files into folders matching their `.a` or `.rel` library from the map. Recover exact directory paths from assertion strings when available.
5. Check `-inline deferred` for the TU: when enabled, define functions in **reverse** order of the map's `.text` layout; when disabled, define them in **forward** order.

### Header Placement Heuristics

- **Class `Foo`:**
  - All non-weak methods live in `src/Dir/A.cpp` -> put the class in `include/Dir/A.hpp`.
  - Non-weak methods span files sharing a common prefix (`Foo*.cpp`) -> put the class in `include/Dir/Foo.hpp`.
  - Non-weak methods span unrelated files or none exist -> put the class in a header named after the class (`Foo.hpp`).
- **Free functions:**
  - Strong global in `src/Dir/A.cpp` -> declare in `include/Dir/A.hpp`.
  - Strong local -> declare at the top of `src/Dir/A.cpp` (or omit declaration if definition order suffices).
  - Weak -> place in the header matching its subsystem/naming convention.
- **Complete class scanning:** Whenever creating or auditing a class header, grep the **entire** `.MAP` file for `__[0-9]*ClassName` (or the qualified namespace pattern) so no weak, inlined, or `UNUSED` methods are missed. Never build a class declaration piecemeal only "as needed".

## 2. Linkage, Sections, and Mangling

### Symbol Linkage

- **Local (`local`):** TU-private. Mark free functions and global variables `static` at definition. If mangled with `@unnamed@`, place inside an anonymous `namespace { ... }` instead.
- **Weak (`weak`):** Safe to duplicate across TUs. For free functions, mark `inline` in a header. For class methods, define inside the class body in the header (implicitly `inline`; do not add a redundant `inline` keyword). Avoid `__declspec(weak)` unless truly forced.
- **Global (`global`):** Externally visible non-weak definition in the `.cpp`.
- **Closure tree insight:** The symbol-closure section of the `.MAP` file shows `>>>` lines for every other TU that emitted the same weak symbol. A weak symbol listed in the map that your build does not emit indicates a site where the original compiler did *not* inline it.

### Section Meanings and Placement Quirks

| Section | Meaning and MWCC Quirk |
|---|---|
| `.text` | Functions (unless overridden with `__declspec(section "...")`). |
| `.bss` | Zero-initialized or uninitialized globals above the small-data threshold. |
| `.sbss` | Small `.bss` variables accessed via `@sda21` (threshold set by `-sdata` / `-sdata2`). |
| `.data` | Non-zero initialized mutable globals. |
| `.sdata` | Small `.data`. Also holds writable float temps created for `const T&` literal arguments. |
| `.sdata2` | Small read-only constants (float/double literals, small const data). |
| `.rodata` | Larger read-only `const` data and string literals. |
| `.comm` | Weak-behaving globals, typically C++ class instances with constructors. |

Section placement traps:

- **Unsized vs sized arrays:** An array with an explicit size `<= 8` bytes (or within `-sdata`) can go to `.sdata` (`@sda21`, `lwzx`). An unsized array (`const char* names[] = ...`) always goes to `.data` (`lis`/`addi`) on family A; from `GC/1.3` on it goes to `.sdata` when it fits.
- **Initialized `extern const` scalars:** `.sdata` on family A, `.sdata2` from `GC/1.3` on.
- **Self-typed static member:** A static member whose type is its own incomplete class has unknown size at declaration time and goes to `.bss` instead of `.sbss`. Using a nested class type places it in `.sbss` without changing the mangled name.
- **Constructors do not block small-data placement.**
- **PCH anonymous literals:** An anonymous aggregate literal from a header inline compiled in a precompiled header (PCH) goes to `.data` (often with a high `@NNNN` ID), whereas the same literal in a `.cpp` goes to `.rodata`.
- **`const` changes sections:** Always verify `const`-ness of globals against the map's section.
- **Section size check:** `original_size = linked_size_in_map + sum(UNUSED_sizes_in_section)`. Compare against `objdump -h` of your compiled `.o`. An extra `.rodata` literal shifts every subsequent `.rodata` offset; an extra dead `.data` object shifts nothing.
- **Include order affects `.bss`/`.sbss` and `__sinit` order.** Document includes added solely for BSS/static-init ordering (e.g., `// rogue includes needed for matching sinit & bss`).

### MWCC C++ Mangling Cheatsheet

- Signature encodes parameter types and enclosing class/namespace, **not** return type.
- Classes and namespaces mangle identically; inspect whether `r3` is used as `this` in assembly to distinguish non-static methods from static methods or namespace functions.
- `(func, local)` with a qualified name is a `static` function inside `namespace X { ... }` (class members are never `local`) or a function template instance.
- `@unnamed@` - anonymous namespace (`f__9@unnamed@Fv` on family A; `f__17@unnamed@file_cpp@Fv`, with the file name, from `GC/1.3` on).
- `@42069` - unnamed constant (float literal, string literal, struct/array literal, or PTMF entry).
- `varName$42` and `init$69` - function-local `static` with non-trivial initializer and its 1-byte `.sbss` guard (named `init$NNN` on families A and B, `@GUARD@varName$NNN` on `GC/3.0` and `Wii/1.0RC1`; from `Wii/1.0` the pair is weak and named `@LOCAL@<mangled_fn>@varName` / `@GUARD@<mangled_fn>@varName`; always checked with `lbz`/`extsb.`/`bne`). Do not write the guard as a manual `static bool`. Aggregate PODs and zero-initialized statics have no guard.
- `<name>$localstatic<N>$<mangled_fn>` - `static` local inside an inline/in-class function (`<name>` is the original variable name).
- `__vt__*` - virtual table.
- `@42@<mangled_method>` - `this`-adjustment thunk for multiple or virtual inheritance.
- `__sinit_<FileName>_cpp` - static constructor initializer function for the TU (`__sinit_\<FileName>_cpp`, with a backslash, on family C).
- Function template instances carry their return type on family C only: `tf<i>__Fi` on A and B, `tf<i>__Fi_i` on C.
- `Q2<class><name>$<uniqueid><file>_cpp` - local class defined inside a member function.
- **Static arrays of pointers to member functions (PTMF):** MWCC emits one 12-byte `@NNN` constant per non-null entry (and uses `__ptmf_null` for nulls) and copies them in `__sinit` via `lwz`/`stw`. Pair the map closure's `@NNN` references with `__sinit` copies to recover the table.

## 3. Recovering Vtables and Inheritance

1. Locate `__vt__*` in disassembly/Ghidra/IDA.
2. MWCC vtables begin with two 4-byte zero words (virtual inheritance / RTTI offset slots, typically 0 when RTTI is disabled), followed by virtual function pointers in declaration order.
3. Mark every listed function `virtual` (even overridden methods) in exact vtable order.
4. A `0` slot in the middle indicates a pure virtual function (`= 0`); trailing zeros may be alignment padding (check the vtable symbol size). Recover pure virtual signatures from derived classes that override them.
5. **Determine parent classes from constructors/destructors:**
   - First call on `this` in a ctor is the base class ctor; multiple calls at different `this` offsets indicate multiple inheritance.
   - If ctors/dtors were inlined, find references to the class vtable. MWCC does not optimize away redundant vptr writes, so you will see sequential vptr stores from base vtable to derived vtable in inheritance order.
   - Multiple inheritance writes multiple vptrs at different offsets and generates `@NN@` adjustment thunks.
6. **Validate the vtable:** Define at least one non-inline method in the TU that owns the vtable and verify in `objdiff` that `__vt__*` matches 100%.

## 4. `UNUSED` Symbols (Inlined or Dead Code)

Map entries marked `UNUSED` were compiled into the `.o` but stripped by the linker because every call was inlined or the function was never called.

### Fast Recoverability Check

An out-of-line `UNUSED` function in a `.cpp` can only be inlined inside its own TU, and no linked function calls it out of line:

- If a linked function in the same TU is non-matching and missing a block roughly the size of the `UNUSED` symbol, that is an inline site; reconstruct the body from the caller's assembly and verify both caller match % and standalone compiled size.
- If every linked function in the TU already matches, nothing in the linked binary reaches the `UNUSED` symbol. Check alternate/debug-link maps (whose closure trees list callees one indentation level below each function) or reference games; if no evidence exists, leave the stub empty (`void Foo::bar() {}`).

### Key Rules for `UNUSED` Symbols

- **Define `UNUSED` symbols in the `.cpp`, not the header.** An `inline` function expanded at every site leaves no map entry at all, so an `UNUSED` entry normally indicates a non-inline `.cpp` definition (except when a weak symbol's callers were also dead-stripped, since dead-stripping drops linkage info in the map).
- **Weak helper cluster fingerprinting:** MWCC emits weak helpers immediately after the first function that needs them. The run of weak symbols right after an `UNUSED` entry in the map fingerprints its body:
  - `__dt__` -> by-value local of that class (do not manually declare; let usage generate it).
  - `__construct_new_array` -> `new T[n]`.
  - A run of a class's accessors -> the body interacted with that class.
- **Destructor delete-tail sizing:** Every destructor has a hidden `s16` delete flag checking `this != 0` and `flag > 0` (`extsh.` on families A and B, `cmpwi` on C) with inlined `operator delete`, adding roughly `0x70` bytes to an empty destructor. Subtract this tail before estimating an `UNUSED` destructor's body size.
- **Fabricated helpers:** Never make an unmapped helper plain `static` (that emits an extra `UNUSED` symbol); use `inline` or `static inline`.

## 5. Templates, Unique-ID Counter, and `asm` Functions

### Template Instantiation

- Implicitly instantiated class template members are **weak**. Any TU that sees the member body emits a weak copy; a TU that sees only the declaration emits an external reference. An extra weak copy in an earlier TU steals ownership from the TU that owned it in the original binary.
- Place out-of-line template bodies in `<Header>.tpp` (including its own `.hpp` first) and include the `.tpp` **only** in the TUs that the `.MAP` file shows as owners of those weak symbols.
- Explicit instantiation (`template class MyList<A, B>;`) emits members as **global** on families A and B (weak on C) and fixes their emission order. Wrap in the enclosing `namespace` on older MWCC versions (like GC 1.2.5) that reject qualified names in explicit instantiations.

### The Unique-ID Counter (`@NNN`)

(The counter is shared on every compiler, but the IDs consumed per construct in the table below are family A's. The same file numbers its first literals `@4, @6, @8` on A and `@7, @12, @17` on B and C; rebuild the table with the project's compiler before using gaps as evidence there.)

MWCC numbers literals, labels, temps, and local classes from a single shared counter per TU. Comparing the **gaps** between consecutive `@NNN` IDs in target `.s` vs your compiled object (`nm`) distinguishes spellings that produce identical assembly:

| Construct | IDs Consumed |
|---|---|
| Extra inline level on a call | 1 per site |
| Named pointer local replacing repeated `p->` | 1 |
| Nested `if (a) { if (b) ... }` vs `if (a && b)` | +1 |
| `if (c) ...;` / `if`/`else` | 2 / 3 |
| Each extra `&&` or `\|\|` term | +1 |
| `while` | 4 |
| `for` | 4 at head, +1 at closing brace |
| Anonymous `enum` block in a class | 1 |
| Plain statements, calls, float/string literals, header inline call site | 0 |

### Whole-Function `asm` Disables Peephole [A]

(Fixed from `GC/1.3` on: functions after a whole-function `asm` are optimized normally on families B and C.)

A whole-function `asm` definition turns off both peephole passes for **every function defined after it** in the TU (an inline `asm { }` block inside a C++ function does not). Signature: trailing functions in a TU lack record-form instructions (`rlwinm` + `cmpwi rX, 0` instead of `rlwinm.`) and lack update-form loads/stores (`lbzu`/`stbu`).
