# Loads, Stores, CSE, Math, Loops, and Types

Use this reference when diagnosing extra or missing memory loads/stores, CSE differences, local struct/vector scalarization, copy constructor or destructor side effects, floating-point/vector idioms, loop strength reduction, or integer/pointer casts.

**Compiler scope:** Items tagged **[A]** were measured on family A (`GC/1.0` to `1.2.5n`) and did not reproduce on families B and C; see `compiler-versions.md`, section 4, for what B and C do instead. CSE and alias analysis are where the families differ most, so confirm any load-count argument with the project's own compiler.

## 1. Loads, Stores, and CSE

### Ordering Guarantees

- MWCC **never** reorders loads, stores, or function calls relative to each other. Match their source order to the target first.
- Every write in source appears in assembly on families A and B (they never eliminate redundant stores), so duplicate writes in assembly mean duplicate writes in source. Family C removes a store that is overwritten before any read or call, so on C a single store can hide two source writes.
- Repeated updates of a global (`g += a;` three times) reload it every time on A, keep the value in a register but store every time on B, and collapse to one load and one store on C.
- Any function call and most indirect stores through pointers kill all cached loads. Stores to plain locals do not kill cached member loads. Wii compilers (not `GC/3.0`) keep a member load across a store to an unrelated global of the same type.

### Member-Load CSE and Inline Accessors

- Front-end CSE (`IroCSE.c`) merges repeated reads of `this->member` after inlining finishes, **except** for members at **offset 0** (their address is bare `this`, not `this + offset`, so they are not CSE candidates).
- **Inline accessors break member CSE:** CSE matches by AST spelling, not address. A read inside an inlined accessor binds to that call's temp, so a subsequent direct read emits a second `lwz`. An unexpected extra `lwz` of a field MWCC could keep in a register is strong evidence of an inline accessor.
- **Flag checkers:** Return the masked integer bits (`u32` or `BOOL`), not `bool`. Returning `bool` inside a `||` chain forces 0/1 materialization before testing. A `void` flag setter (`onFlag`/`offFlag`) costs no temp. For repeated flag tests followed by clears, calling the getter at *every* test keeps the `lhz` reloads; a single raw `mFlags & X` becomes a CSE root and collapses them.
- **`const` on a pointer parameter stops CSE:** `f(const T* p)` emits two loads when both caller and inlined callee read `p->field`, while `f(T* p)` shares one load. This reproduced on every B and C compiler; a minimal family A probe shared the load in both cases, so on A confirm it in context.
- **Reading an array through `void*` stops CSE:** Typing `src` as `T*` lets MWCC prove non-aliasing, hoist reads, and unroll aggressively (e.g., x8). Keeping `void* src` and casting `((T*)src)[i]` at each use prevents CSE and yields smaller unrolls (e.g., x2).

### Global Base vs Local Base

`IRO_IsSubableExpression` (`IroSubable.c`) rejects `base + constant` as a CSE candidate only when `base` is a register-eligible local. A global base always generates `addi rT, rBase, 0xNN` CSE temps for offsets used twice or more:

- Target uses `lwz rX, 0xNN(rBase)` everywhere while yours emits `addi rT, rBase, 0xNN; lwz rX, 0(rT)` -> target used a local or pointer parameter (seeded via a getter `T* x = getGlobal();`, since `T* x = &TheGlobal;` propagates back into the global).
- Calling an inline method on a bare global (`gObj.set(x)`) folds member offsets into `gObj + offset` CSE temps; calling through an accessor (`getObj()->set(x)`) binds `this` to a temp holding `&gObj` and indexes from it.
- Note: every source-declared register local outranks `this` in the allocator; if the target keeps `this` in `r31`, it did not have an extra declared register local there.

### Array Reads, Held Addresses, and Pointer Propagation

- **`mArray[i]` reads in one block:** 1 read into a named local -> `lwzx r0` + `mr`; 2 reads -> `lwzx` directly into the consumer register; 3 reads -> `add` + `lwz 0(r3)` keeping the address.
- **Address held across calls:** When the target keeps an element address in a callee-saved register across calls, name the **array base** (`Entry* arr = ...; arr[i].a; arr[i].b;`), not the element. `arr + i * stride` uses only locals, survives calls as a compiler temp, and outranks named locals.
- **Pointer local read twice (`IRO_ExpressionPropagation`):** MWCC propagates an assignment into its reader only when the variable has exactly one read in the same basic block. A surviving pointer local folds member offsets into load displacements (`add rB, base, idx; lwz rB, 4(rB)`); a propagated one adds the offset to the index (`addi rI, idx, 4; lwzx`).

### Local Structs, By-Value Params, and Triviality

- **Field-by-field scalarization (`IRO_ScalarizeClassDataMembers`):** Local structs/arrays live in registers only when every access hits a fixed field with matching type/size. Any unknown-offset access, cast between dereference and object, or whole-struct copy (`*(Vec*)this = *(Vec*)&other`) forces the **entire** struct onto the stack.
- **Integer struct copies [A]:** Compiler-generated `Vec` (3-float) copies use `lwz`/`stw`, preventing values from staying in FPRs. Setting 4 bytes of a color struct individually prevents packing into a single register. Families B and C copy member by member with the member's type (`lfs`/`stfs` for floats, four `lbz`/`stb` for a 4-byte colour).
- **By-value class parameters:** Even a 2-word POD passed by value copies through stack memory. For non-inlined callees:
  - A **user-declared** copy constructor builds the argument in place (one store, no copy).
  - An **implicit** copy constructor copies slot-to-slot via `lwz`/`stw` pairs. Stack-to-stack copies around a small value class (such as an iterator) mean it has **no** user-declared copy constructor (even if a weak `__ct__<C>FRC<C>` appears in the map).
- **User-declared destructors break triviality:** Even an empty `~T() {}` makes `T` (and any class containing or inheriting `T`) non-trivial. Non-trivial types are kept in memory, reload fields after calls, store `new`-ed pointers to the stack before reloading `this` in inlined ctors, and cannot be passed/returned by value in inlined functions (`CI_CanInline0`). Conversely, a spurious destructor declaration absent from the map breaks constructors.

### Other Load/Store Idioms

- **Chained assignment:** `f32 y = pos.y; f32 g = y;` propagates `pos.y` into both, producing a temp and two moves. `f32 y; f32 g = y = pos.y;` copies the variable directly (one load into callee-saved register + one move).
- **Pointer walks:** `*d++ = *s++;` repeated gives update-form loads (`lbzu`) on family A and plain displacement loads (`lbz 1(rS)`, `lbz 2(rS)`) on B and C.
- **Memory locals are not spills:** MWCC spills only after exhausting 18 callee-saved registers. Stack-resident locals come from taking `&x`, struct/union types, or sub-word `u8`/`u16` locals. A 4-byte array or struct local stops loop hoisting; a 1-byte address-taken local does not.
- **Never use raw byte-offset casts** to read fields; declare the field or use the real accessor.

## 2. Vectors and Floating-Point Math

- **Constructor vs component assignment:** `Vec3 pos(x, y, z);` evaluates all arguments first (`z` first via `set(x, y, z)`), then stores `x, y, z`. Separate assignments (`pos.x = ...; pos.y = ...;`) interleave computation and stores, and reload shared factors mutated during computation.
- **`zero()` vs `set(0, 0, 0)`:** On standard Nintendo `TVec3`, `.zero()` stores in reverse order (`z, y, x`), whereas `.set(0, 0, 0)` stores forward (`x, y, z`).
- **`operator=` vs `set()` [A]:** `a = b` emits integer `lwz`/`stw` word copies; `a.set(b)` emits float `lfs`/`stfs` copies. On families B and C the implicit `operator=` of an all-float struct also emits `lfs`/`stfs`, so the copy width no longer tells the two apart.
- **Implicit `Vec` to `TVec3` conversion:** Passing a `Vec` to `const TVec3&` constructs a 12-byte stack temp via `set(const Vec&)`. One inline level deeper, that `set` often stays a `bl`.
- **Offset-0 vector component (`x`):** When `x, y, z` feed two sequential stores, CSE merges `y` and `z` but creates two temps for `x` (offset 0), colouring `x` after `y` and `z`.
- **Fused multiply-add (`fmadds`):** (all families, with `-fp_contract on`) Generated per expression (`a + b * c`), never across separate statements or inlined vector operations (`sub`, `scale`, `add`). Absence of `fmadds` signals split statements or vector inlines.
- **`fnmsubs`:** MWCC emits `fnmsubs` for `B - A * C` (even though mathematically `-(A*C - B)`). Rewrite `m2c`'s `-(a * b - c * d)` as `c * d - a * b`.
- **Multiplying by `0.0f` or `1.0f`:** MWCC folds literal `0.0f * x` and `1.0f * x` written in source, but keeps them when they originate from an inlined function (such as crossing with an "up" vector `(0, 1, 0)`). Similarly, adding literal `0.0f` to components indicates constructing a vector with literal zeros and using `+=`.
- **`-1.0f * x` vs `-x`:** `-x` emits `fneg`; a separate unfused `fmuls` by `-1.0f` means the source literally wrote `-1.0f * x`.
- **Literal ordering under `-inline deferred`:** Literals inside an inline body are created at expansion time (after the caller's own literals), and deferred inline calls evaluate after plain operands (`PI() * x` -> `fmuls fD, fx, fpi`, whereas `3.14159f * x` -> `fmuls fD, fpi, fx`).
- **`.sdata` float constants:** Normal float literals live in `.sdata2`. Writable float constants in `.sdata` are temps for `const T&` parameters (e.g., template `Min(const T&, const T&)` / `Max` clamps, which also emit an extra `fmr` per arm compared to a ternary).

## 3. Loops

Loop shapes differ between families even for identical source: a counted `for` over `p[i]` unrolls by 8 on all of them, but A places the remainder loop setup after the unrolled body with extra branches, B falls through into it, and C adds an overflow guard on the trip count before unrolling (`lis; addi; cmpw; bgt`). The remainder of a constant-count loop (100 iterations) is a second loop on A and B and straight-line stores on C. Match the loop's source form first and treat these shapes as the compiler's.

- **Strength reduction (`isinductionvariable`):** Even with `-opt nostrength`, the back end strength-reduces `array[i]` using `addi rN, rN, sizeof(T)` and `lwzx` when the index uses `mulli` or a pure left shift. A `u16` index inserts `clrlwi`, breaking strength reduction and leaving `mulli` inside the loop.
- **Signed counter vs unsigned bound:** `int i < u32 n` yields a shorter unrolled body than `u32 i < u32 n` on families A and C (family B emits the same code for both), and can also shift a caller's frame when the loop is inside an inline helper.
- **Pointer advance merging (`adjustforward`):** Peephole merges consecutive `addi rX, rX, 1` advances into `addi rX, rX, 2` (stopping at stores of `rX`, branches, calls, or indexed accesses). Casting the dereference (`*(s8*)data++`) prevents merging.
- **Pointer add operand order (`add rD, rA, rB`):** Pointer arithmetic (`p + off`, `off + p`, `p[n]`) normalizes to `rA = base, rB = offset`. Integer arithmetic (`off + (uintptr_t)p`) keeps `rA = offset, rB = base`. `&p[c + i]` keeps `addi rD, rD, c` in the loop with index first, whereas `p + i + c` hoists `p + c`.
- **Constant hoisting:** MWCC automatically hoists `lfs`/`lfd` loads out of loops based on loop body structure and inlines; if hoisting differs, fix the loop body/inlines rather than manually hoisting locals.
- **Keeping small local arrays on the stack:** If MWCC scalarizes `f32 arr[3]` into registers but the target does consecutive `stfs`/`lfs` on the stack, initialize it with a small unrolled `for (int i = 0; i < 3; ++i)` loop instead of `(void)&arr;`.

## 4. Casts, Types, and Signedness

- **Plain `char`:** signed on every compiler except `GC/1.3`, which treats it as unsigned unless `-char signed` is passed. A unit whose `char` reads all lack `extsb` was built with `GC/1.3` or with `-char unsigned`.
- **Branchless idioms on B and C:** `srawi; xor; subf` is `a < 0 ? -a : a`, `srawi; andc` is `d < 0 ? 0 : d`, a lone `rlwinm` is `(a & mask) != 0`, and `slwi; subf` is a multiply by `2^n - 1` (family C only; A and B use `mulli`).

- **Fix declared types, not casts:** `cmpwi` vs `cmplwi` and `extsb`/`extsh` vs `clrlwi` reveal the true sign and width of a parameter, return value, local, or member.
- **`u8` to `f32` idiom:** `lbz`, `lis 0x4330`, `lfd 4503599627370496.0`, `stw`/`stw`, `lfd`, `fsubs` is `(f32)u8_val`.
- **Narrowing cast before wider store:** `clrlwi r0, r3, 24` before `sth` means `mU16Field = (u8)func();`.
- **Pointer casts are free:** Pointer-to-pointer casts change no codegen. For pointer-to-integer casts, always use `uintptr_t` (identical bytes on 32-bit PPC, 64-bit safe).

## 5. Reading Initializer-Heavy Assembly

For constructors and `init()` functions that are mostly field writes, read the raw `dtk` `.s` file directly: map each `stb`/`sth`/`stw`/`stfs` offset against header `/* 0xNN */` comments, look up `@NNNN` float/int literals at the bottom of the `.s` file, and trace `.rodata` string offsets (`addi r4, r30, 0xNNN`) one by one.
