# Portability, Undefined Behavior, and Shiftability Guide

Load this reference when auditing matched functions for modern-compiler safety, 64-bit/little-endian porting readiness, shiftability, or subtle behavior mismatches.

## Why Byte-Matching Code Can Still Be Wrong

Historical compilers (IDO, KMC GCC, EGCS, MWCC, PsyQ GCC, older MSVC) deterministically fill in gaps that standard C/C++ leaves undefined or implementation-defined. A byte-identical build on the original target hides these bugs until the code is compiled for another ABI, endianness, pointer size, or optimizer.

## High-Risk UB and ABI Traps

### 1. ABI Return-Register Leftovers

- **Trap**: A function is declared `void` (or falls off the end of a non-void function without `return`), ending with a call to another function whose return value happens to remain in the return register (for example, `$v0` on MIPS, `r3` on PowerPC, or `eax` on x86). Callers read that leftover register and the original binary matches 100%.
- **Failure on ports**: Modern compilers or WebAssembly/x86-64 builds assume a `void` function returns nothing or optimize away undefined fall-through paths, corrupting the caller's value.
- **Fix**: Give the function its true return type and explicit `return` statement. If the original developers genuinely forgot a `return` or gave a function a mismatched return type and fixing it breaks the byte match, guard the fix with `#ifdef AVOID_UB` (or a dedicated `BAD_RETURN(type)` macro that expands to `type` when matching and `void` under `AVOID_UB`) and document it clearly.

### 2. Prototype and Calling-Convention Mismatches

- **Trap**: Calling a function through a missing, implicit, or mismatched prototype - such as declaring a fixed-argument function as variadic (`f(void *, ...)`), declaring a variadic function (`sprintf`) with fixed parameters, passing wrong parameter counts, or passing a `u8`/`s16` where the callee expects `s32` (hidden on 32-bit register ABIs).
- **Failure on ports**: Calling conventions on x86-64, ARM64, and WASM pass variadic arguments, narrow integers, and floating-point values differently from legacy console ABIs, causing wrong sign extension, truncated structs, or garbage arguments.
- **Fix**: Place **one** authoritative prototype in a shared header included by both the defining source file and all callers, keeping parameter names consistent between declarations and definitions. Verify with `-Wstrict-prototypes -Wmissing-prototypes -Werror=implicit-function-declaration` under a modern host compiler.

### 3. Struct-by-Value Size Mismatches and ABI-Scoped Layout Checks

- **Trap**: Passing or receiving a struct by value whose declared size is smaller than what the original binary copies on the stack, or accidentally shifting a struct member during a header edit.
- **Failure on ports**: The callee reads past the end of the copied struct, truncating fields or reading garbage.
- **Fix**: Verify exact struct sizes and field offsets with ABI-scoped and version-scoped compile-time checks guarded under the target compiler and build macro (for example, `#if defined(__MWERKS__) && VERSION == VERSION_TARGET`). Guarding the checks to the target compiler and version catches layout regressions in every translation unit without breaking 64-bit host builds, alternate game versions, or IDE analysis where `sizeof(void *)` is 8.

### 4. Endianness, Bitfields, Width-Narrowing, and Pointer Truncation

- **Trap**:
  - Relying on big-endian bitfield packing order (first bitfield in MSB vs. LSB).
  - Type-punning across widths (for example, reading a `u32` via a `u16` pointer or relying on a 32-bit load followed by `& 0xFFFF` not being narrowed to a halfword load of the wrong half on big-endian).
  - Casting pointers to 32-bit integers (`(u32)ptr`, `reinterpret_cast<unsigned int>(ptr)`, or dereferencing `*(unsigned int *)((char *)this + 0x178)` as a pointer), which silently truncates addresses on 64-bit targets.
- **Fix**: Prefer explicit bitmasks and shifts over bitfields when exact wire/hardware bit layout matters, avoid strict-aliasing violations (use `memcpy` or project-sanctioned union helpers under `AVOID_UB`), and keep pointer math typed (or use `uintptr_t` only where an integer address is genuinely required).

### 5. Adjacent Stack Locals and Overlapping Globals

- **Trap**: Code that indexes past the end of one local or global array into an adjacent variable (for example, reading past a sine table into an adjacent cosine table) because the original compiler/linker placed them contiguously.
- **Failure on ports**: Modern optimizers assume out-of-bounds array accesses cannot happen and reorder stack locals or fold bounds checks aggressively.
- **Fix**: Guard with `#ifdef AVOID_UB` to use a single combined table or explicit pointer offset when the original layout cannot be changed without breaking the byte match.

### 6. Unlinked Data and Jump Tables

- **Trap**: A `switch` statement or table lookup appears to match only because its jump table or rodata pool is still linked from raw extracted binary bytes rather than generated from C/C++.
- **Failure on ports and shifted builds**: Case labels can silently disagree with the jump table, or shifting code/data breaks raw addresses baked into the extracted blob.
- **Fix**: Migrate rodata and jump tables into source where the toolchain supports it, and verify that `switch` case values actually match the disassembly branch targets.

## Shiftability Checklist

A shiftable decompilation can have instructions inserted or data resized without crashing the target binary. Check for:

- [ ] No hardcoded RAM/VRAM/ROM addresses in C/C++ source (use linker symbols, `extern` arrays, and `sizeof`).
- [ ] No hardcoded struct or array sizes where `sizeof(Type)` or `ARRAY_COUNT(arr)` expresses the real relationship.
- [ ] No raw pointer arithmetic or hardcoded-size `memcpy` crossing struct boundaries.
- [ ] All code and data references go through relocatable symbols rather than literal address constants (except genuine hardware MMIO addresses, which should be named macros in hardware headers).

## Portability Seams and Guarding Unavoidable Quirks

- **Isolate platform differences in portability seam headers**: Keep ordinary gameplay `.c`/`.cpp` files free of scattered `#ifdef` blocks by routing platform-specific types, compiler intrinsics, endianness helpers, and hardware abstractions through dedicated shared headers (for example, declaring target-compiler intrinsics under `#ifndef <TARGET_COMPILER>` so `clangd` and modern host compilers parse the tree cleanly).
- **Reserve inline `#ifdef AVOID_UB` for genuine retail defects**: When an original developer bug or historical compiler quirk cannot be fixed without breaking the byte match, document it (`//! @bug ...`) and isolate the safe behavior cleanly using the repository's existing macro (`AVOID_UB` or `NON_MATCHING`):

```c
/* In a shared header (e.g. avoid_ub.h) */
#ifndef AVOID_UB
#define BAD_RETURN(type) type
#else
#define BAD_RETURN(type) void
#endif

/* In source */
s32 check_collision(Actor *actor) {
    if (actor->state == ACTOR_STATE_HIT) {
        return 1;
    }
    //! @bug Original code omits return on non-hit path, leaving prior call result in return register.
#ifdef AVOID_UB
    return 0;
#endif
}
```

## Recommended Verification Layers (Lowest to Highest Cost)

1. **Original compiler + object diff**: Confirms byte-identical output for the target binary.
2. **Modern host compiler syntax/warning check**: Run `gcc` or `clang` with `-fsyntax-only -Wall -Wextra -Wreturn-type -Wstrict-prototypes` (and `-DAVOID_UB` if applicable) to catch UB, implicit declarations, and prototype mismatches cheaply.
3. **Shiftability test**: Build with a shiftable/padding flag (if the repo supports one) to catch hidden hardcoded addresses or offsets.
4. **Native/port or differential test**: When a native or WebAssembly build exists, exercise the decompiled subsystem under a different compiler/ABI and compare state against the original binary in an emulator.
