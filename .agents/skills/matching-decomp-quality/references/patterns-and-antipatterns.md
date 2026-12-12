# Positive and Negative Patterns in Matching Decompilation

Load this reference when refactoring newly matched functions, diagnosing fake matches, or auditing human and AI-assisted decompilation diffs.

## 1. Typed Structs vs. Fixed Byte Offsets and Synthetic Views

Raw pointer arithmetic is the single most destructive anti-pattern in AI-assisted decompilations. It hides shared data layouts, breaks 64-bit portability, prevents shiftability, and degrades pattern recognition in every downstream function that touches the same object.

**Negative patterns (reject even if 100% byte-matching):**

```c
/* Raw byte-offset pointer casts */
float r = *(float *)((char *)obj + 0x58);
*(unsigned int *)((char *)model + 0x10) |= 1;

/* Double-whammy: raw offset + 32-bit pointer truncation */
if (*(unsigned short *)((char *)*(unsigned int *)((char *)this + 0x178) + i * 8 + 4) == 1)

/* Hardcoded offset + hardcoded byte size in memcpy/IO */
memcpy((char *)this + 0x30, (char *)other + 0x30, 300);

/* Disguising raw offsets behind synthetic "OffsetView" wrappers */
((ActorOffset08View *)((char *)this + 4))->GetFlags();
```

Disguising an offset behind a `#define` macro (`#define OBJ_RADIUS_OFF 0x58`) or an ad-hoc `Offset08View` struct is still the same anti-pattern.

**Positive pattern:**

```c
/* Single canonical definition in a shared header (include/object.h) */
typedef struct Object {
    /* 0x00 */ u8 unk_00[0x58];
    /* 0x58 */ f32 radius;
} Object;
CHECK_SIZEOF(Object, 0x5C);
CHECK_OFFSETOF(Object, radius, 0x58);

/* In source */
f32 r = obj->radius;
model->flags |= MODEL_FLAG_DIRTY;
m_impactData = other->m_impactData;
```

**Rule of thumb:** Define each struct or class **once** in a shared header. Use forward declarations (`struct Actor;`) to resolve header cycles instead of duplicating definitions or adding preprocessor hacks. Keep unknown padding fields clearly labeled with their hex offset (`unk_00`, `field_0x58`) so later passes can split them safely without shifting known fields.

## 2. Real Class Hierarchies vs. Function Islands and Fake Vtable Shims

A notorious C++ AI anti-pattern is matching each function inside an isolated namespace with throwaway fake base classes or raw vtable pointer math.

**Negative patterns:**

```cpp
/* Function-island namespace + fake vtable padding shim */
namespace fn_008a5230 {
struct Mid : Pad<29> {
    virtual void fx(int (*)[100000]) = 0;
};
struct Hack : Mid {
    virtual void Target() = 0;
};
void Holder::Actor_ClearLastAttackHitData() {
    if (reinterpret_cast<Actor *>(this)->GetProcess())
        reinterpret_cast<Hack *>(reinterpret_cast<Actor *>(this)->GetProcess())->Target();
}
}

/* Raw vtable slot dispatch */
((void(__thiscall *)(void *, SaveBuffer *))(*((int **)cover))[0])(cover, buffer);
```

**Positive pattern:** Declare the real `virtual` method on the target class in its canonical header (even if other slots are named `virtual void vfn_04();` until identified) and invoke `process->ClearLastAttackHitData();` or `cover->Save(buffer);` directly.

## 3. Plausible Control Flow vs. Decompiler/Permuter Contortions

Old compilers are sensitive to basic-block shape, but genuine studio code almost always uses standard structured C/C++ idioms.

**Negative patterns (fake-match red flags):**

- `goto` chains reconstructing an ordinary `for`, `while`, `if/else`, or `switch`
- Unused local variables declared purely to pad the stack frame or nudge register allocation
- Self-assignments (`x = x;`), dummy `do { } while (0)` wrappers, or empty `if (...) {}` blocks used to perturb optimization
- Fake `volatile` casts on normal RAM variables or globals (`(*(Manager * volatile *)&g_mgr)->Create(0)`, `volatile bool flag = p->flag;`) to defeat register caching (contrast with legitimate hardware MMIO registers or interrupt/callback-cleared flags such as `volatile u8 requestBusy[]`)
- `#pragma optimize("", off)` or `#pragma pack(push, 1)` slapped onto normal functions/structs to coerce bytes
- Inline `__asm` / `asm` blocks smuggling assembly into ordinary C/C++ functions
- Excessive intermediate temporaries copied straight from `m2c`, Ghidra, or Hex-Rays (`temp_v0`, `phi_s1`, `var_r3`, `LODWORD`, `HIDWORD`, `LOBYTE`)

**Positive patterns:**

- Natural loops (`for (i = 0; i < count; i++)` or pointer walks `for (p = start; p < end; p++)`)
- Early returns or `break`/`continue` matching the natural exit structure
- Clean block-scoped variables matching the language standard of the original compiler (for example, C89 declarations at the top of blocks when the original compiler was C89)
- Leaving a function honestly documented as `Not matching:` with the exact register/schedule diff when a clean match is not yet found, rather than merging an unreadable fake match

## 4. Inline Helper and Macro Recovery

When the same 5-15 instruction idiom repeats across functions (especially with identical temp lifetimes or register pressure), the original code almost certainly called a `static inline` function or preprocessor macro.

**Strong signal of an inlined `bool` helper:**

```cpp
bool allowed;
if (!mgr->flags.Test(1)) {       /* redundant when outer `if (mgr->flags.Test(1))` already ran */
    allowed = true;
} else if ((u32)(id >> 12) != 0xE) {
    allowed = false;
} else {
    for (int j = 0; j < 10; j++) {
        if (id == table[j]) {
            allowed = true;
            goto checked;
        }
    }
    allowed = false;
}
checked:
```

Whenever you see a `bool` flag + loop + `goto checked;` (especially paired with a redundant outer/inner condition check), test factoring that block into a clean `static inline bool` helper with normal `return true;` / `return false;` statements.

## 5. Constants, Enums, and Authentic SDK/Library Headers

**Negative patterns:**

- Raw hex/decimal magic numbers scattered through gameplay logic (`if (actor->state == 0x17)`)
- Over-naming unverified values with invented lore or speculative meanings
- Re-declaring OS/SDK/library prototypes inline in `.cpp` files (`extern "C" __declspec(dllimport) long __stdcall InterlockedIncrement(...)`) instead of including authentic SDK headers

**Positive patterns:**

- Use named enums and bitflag macros (`ACTOR_STATE_JUMPING`, `OBJ_FLAG_ACTIVE`) whenever behavior, strings, or cross-references confirm the meaning
- Keep numeric constants raw (or clearly named `STATE_0x17`) when the meaning is not yet verified, and use `sizeof(...)` or `ARRAY_COUNT(...)` for buffer and table lengths so the code stays shiftable
- Reuse authentic SDK, standard library, and third-party middleware headers (with original license notices intact)

## 6. Type Precision and Signedness

Wrong integer widths or signedness often compile to near-matches that tempt agents into adding ugly casts to force identical instructions.

**Diagnostic signs of a type bug rather than a logic bug:**

- Unexpected sign-extension or zero-extension instructions (`sll`/`sra`, `andi 0xFFFF`, `extsh`, `lsl #16 / asr #16`, `movsx`/`movzx`)
- Wrong load/store width (`lb`/`lbu` vs. `lh`/`lhu` vs. `lw`; `ldrb`/`ldrh` vs. `ldr`)
- Extra casts like `(s16)(u16)x`, `*(s32 *)&f`, or `reinterpret_cast<NiPointer<T> *>(&unrelatedField)` needed only to paper over a wrong struct field or parameter type

Fix the underlying struct member, local variable, or function parameter type first instead of stacking casts at the usage site.

## 7. AI-Assisted Decomp Failure Modes Summary

| Failure Mode | Symptom in Diff | Fix |
| :--- | :--- | :--- |
| **Offset soup** | `*(T *)((char *)p + 0xNN)` or `memcpy((char *)this + 0x30, ..., 300)` | Define/update the canonical struct in a shared header first |
| **Function islands** | Per-function `namespace fn_XXXXXX` with local `Holder`/`Hack`/`Pad<N>` shims | Reconstruct real classes and virtuals once in shared headers |
| **Duplicate local types** | Same struct re-declared across many `.cpp` files with different fields | Consolidate into one header definition; forward-declare elsewhere |
| **Raw vtable dispatch** | `((fn)(*((int **)obj))[N])(obj, ...)` or `Offset08View` casts | Declare the real `virtual` method in the class header |
| **Pragma / asm hacks** | `#pragma optimize("", off)`, `#pragma pack(push, 1)`, inline `__asm` | Fix types, build flags, or control flow; only use commented, compiler-justified pragmas |
| **Checker gaming** | Edits to build scripts, objdiff config, linker scripts, or raw `.s`/data blobs | Treat verification harness as read-only; fix the C/C++ source |
| **Permuter scarring** | Bizarre casts, swapped operands, dead assignments, fake `volatile` casts | Run a mandatory post-match cleanup pass removing artifacts one by one |
| **Decompiler residue** | `temp_v0`, `sp24`, `var_a0`, `LODWORD`, `HIDWORD` left in committed code | Rename from evidence or project naming convention during cleanup |
| **Speculative naming** | Confident domain names/comments contradicting actual callers or data | Distinguish binary-proven vs. inferred names; mark unknowns honestly |
| **Cross-TU signature drift** | Function declared `void` or wrong arity in one file, called differently in another | Put one authoritative prototype in a shared header included by both definition and callers |
