# Register Allocation and Stack Frame Matching in MWCC

Use this reference only **after** control flow, call order, load/store order, and instruction selection already match.

**Compiler scope:** The colouring order in sections 1 and 2 behaves the same on all three families in simple probes (first-declared local highest, `this` and arguments below locals), and the allocator is the same code from `GC/1.3` to `2.7`. Family C coalesces more aggressively. Section 3 differs sharply: families B and C round frames to 16 and drop unreferenced temps, so the slot table there is family A only. Details are in `compiler-versions.md`, section 5.

## 1. How MWCC Colours Registers

`allocate_local_vregs` (`CodeGen.c`) assigns virtual register (vreg) numbers in this order:

1. Function arguments (in parameter order).
2. Named locals in **reverse** declaration order (`CParser_NewLocalDataObject` prepends each new local).
3. Front-end temps `@NNN` (later temp gets a lower number).
4. Back-end temps.
5. TOC list.

`simplifygraph` (`Coloring.c`) sweeps nodes in **ascending** vreg number, pushing any node with `degree < 29` (available GPRs: `r0`, `r3`-`r12`, `r14`-`r31`) and decrementing its neighbours' degrees, repeating until a sweep pushes nothing. `colorgraph` pops the stack (**reverse push order**), assigning the lowest free volatile register or an already-used callee-saved register, and taking a **new** callee-saved register counting down from `r31` only when needed.

Consequences:

- **First-declared named local gets the highest callee-saved register** (closest to `r31`).
- **Every compiler temp outranks every named local**; arguments rank below locals.
- Inner-scope locals outrank outer-scope locals.
- `r0` goes to the higher-numbered node of an interfering pair (never a load/store base).

## 2. Register Allocation Levers

### Local Declaration Order

- When callee-saved registers are rotated, permute **declaration order** (moving a declaration earlier shifts it toward `r31`). Sweep "move each local to the front" first.
- A loop-invariant value held in a register *below* a named local means the original named it and declared it after that local.

### Inside an Inline Expansion, Order Flips

When MWCC expands an inline, it prepends the callee's locals a second time, so the **last**-declared local of an inlined body gets the highest register and highest stack slot.

If an inline's out-of-line copy and its inlined sites demand two locals in opposite slot/register orders, no declaration order satisfies both. Reduce the inline to **one** stack-homed local by turning the other into a compiler temp (for example, returning `void*` and casting `(u8*)` in the initializer). Arguments of an inlined function still rank below its locals in parameter order.

### Bound Inline Arguments Run Last-Parameter-First

`CInline_SetupArgsExpression` binds unsafe-to-repeat arguments (calls, forced getter loads, address-taken local fields) into a comma chain executing **last parameter first**. The last parameter's temp gets the highest stack slot and register. Constants, unmodified locals, and `const` object reads are not bound. If the target evaluates two complex arguments of an inline in source order, the parameter order is reversed.

### Web Splitting (Single-Register Mismatch)

MWCC splits a variable into live-range webs. The **first** web keeps the variable's own low vreg number; **later** webs become high-numbered temps with high colouring priority:

- **Lower priority:** Give the value its own fresh variable instead of reusing an earlier one.
- **Raise priority:** Reuse an existing variable.

Neither changes instruction count. Check the interference graph: if the vreg does not interfere with the target register, the register was free and this is a priority issue.

### CSE Temp Birth

`IRO_CommonSubs` creates a CSE temp at the **second** occurrence of the expression. Statement order controls temp priority; operand order within a single statement does not.

### The Degree Limit (`this` in `r31` vs `r28`)

Because `this` is live across the entire function, it interferes with 12 physical registers plus every live vreg:

`deg(this) = 12 + live_vregs`

- At 16 live vregs (`deg = 28 < 29`): `this` is pushed in pass 1, coloured last -> `r28`.
- At 17 live vregs (`deg = 29`): `this` waits for a later sweep, coloured first -> `r31`, shifting all other callee-saved registers by one.

To diagnose fast, construct a variant 1 vreg over the threshold; any edit that removes 1 vreg flips `this` back immediately:

- **Remove 1 vreg:** Cast both uses of a shared `u16` to `(u32)` (removes `u16` CSE temp + `rlwinm`), or use `var += call();` (from `0`) instead of `var = call();` to fold the return copy.
- **Add 1 vreg:** Reusing a local adds 1 vreg per new assignment/web.

### Coalesced Nodes and Allocator Replay

`simplifygraph` skips coalesced nodes (locals copied directly into call arg registers, or temps from inline getters/bound `this` feeding arg registers), so each coalesced node permanently adds `+1` to the degree of every node it interferes with. If a sweep stalls, MWCC pushes the node with the lowest `spillCost / degree`, colouring it last (the only way a node lands below `this`).

For pure register-only diffs, dump the interference graph (`regalloc-gpr-pass-1-all.txt`) and replay `simplifygraph`/`colorgraph` in a short Python script: verify it reproduces your build, then search single-node deletions, un-coalesces, merges, or adding `k` coalesced neighbours of `this` (e.g., global accessors like `getInstance()`) to identify the exact source change.

### Targeted Codegen Quirks Affecting Registers

- **One value written twice into one local = 1 node:** `u32 k = x.f; k <<= 16; out |= k;` uses 1 node (load and shift in the same register), whereas `out |= x.f << 16;` or `u32 k = x.f << 16;` uses 2 nodes.
- **Local feeding a call argument:** Naming an argument expression moves its computation *before* `mr r3, this; mr r4, arg1`, freeing `r3`/`r4` for the calculation.
- **Constant locals:** Constant propagation replaces a constant local only where an immediate operand is legal (`li r28, 0x100; slwi r7, r28, 1; li r6, 0x100` signals one local used twice). Two counters declared at function scope and zeroed in two `switch` cases emit `li` + `addi rN, rJ, 0`; declared inside each case, they emit two `li`s.
- **`mr` vs `addi rD, rS, 0` [A]:** (families B and C always emit `mr`) A late peephole turns `mr` into `addi rD, rS, 0` only if another instruction precedes it in the basic block before scheduling. An isolated `mr`/`addi` diff often comes from a dead conversion (e.g., `BOOL` vs `bool` return mismatch on a forwarding inline, or a redundant narrowing cast emitting a dead `rlwinm`).
- **Move between two named locals never coalesces:** `coalescenodes()` only coalesces moves between two temps. A dead `fmr f1, f0` before the epilogue signals an inner local assigned to a multi-definition outer `result` variable (single exit). Conversely, threading a sequence of multi-return inlines through the same destination variable (`res = f(res); res = g(res);`) avoids an extra temp/move.
- **`int` vs `s32` (`long`) float conversion:** Converting float to `int` emits **two** `stfd`/`lwz` pairs (and +8 frame bytes) when reused; `s32`/`long` emits one pair. (Measured in context on family A; a minimal probe gave one pair for both types on every family, so confirm before relying on it.)
- **Reference locals (`Node& n = arr[i];`):** Use only when the target clearly loads the base pointer once and reuses it across operations; overuse breaks offsets and registers. Note that an inlined method on `field->inlineBoth()` also loads `field` once as `this`.
- **Intermediate variables:** Test inline arithmetic first, then named temporaries, then split compound assignments (`c0 = a; c0 -= b;`). Named `static_cast` locals (`T* x = static_cast<T*>(...); x->f();`) are a common MWCC idiom.

## 3. Stack Frame Arithmetic and Layout

```text
family A:        frame = round8 ( 8 + round8(locals) + 4 * saved_GPRs + 8 * saved_FPRs )
families B, C:   frame = round16( 8 + locals + 4 * saved_GPRs + 8 * saved_FPRs )
```

On B and C the smallest frame of a non-leaf function is 16, the LR is stored at `N+4(r1)` after the `stwu`, and five or more saved GPRs go through `bl _savegpr_NN` / `_restgpr_NN` (with `addi r11,r1,N`) unless the unit was built with `-use_lmw_stmw on`.

- Saved registers sit at the top (`stmw rN, (frame - 4*(32-N))(r1)`). A 4-byte gap between the highest local and `stmw` is 8-byte rounding, not a missing local.
- **Always compare local offsets from the top of the frame, not from `r1`.** If saved registers and conversion temps sit at the same distance from the top, the difference is dead temp slots below named storage.
- Because of 8-byte rounding (16 on B and C), one 4-byte slot changes the frame by either `0` or `8` (`0` or `16`); always count raw slots in compiler variable dumps rather than eyeballing `stwu`.
- `assign_locals_to_memory` lays out slots in size passes (1, 2, 4, ... bytes). Earlier declaration -> higher address. Int-to-float conversion temps (8 bytes, 8-byte aligned) sit above all named locals. Parse-time temps sit above inline expansions (in creation order), and each inline expansion's locals sit in reverse declaration order.

### What Reserves a Stack Slot [A]

Families B and C drop every local and temp that no instruction references before sizing the frame, so nothing in this subsection reserves space there: the same inline-getter probes that gave 24- and 40-byte frames on family A gave 16 bytes on every B and C compiler. On those compilers look for storage that is really used (address-taken locals, struct temps passed by address, conversion slots, saved registers).

MWCC keeps slots for compiler temps even after optimization deletes every instruction using them.

Per inline expansion site:
`4 * (expression receiver) + sum(sizeof each expression arg) + 4 * (named locals in body) + 4 * (non-void return)`

| Inlined Call Pattern | Dead 4-Byte Slots |
|---|---|
| `mFoo.get()` where `mFoo` is at **offset 0** | 0 |
| `mFoo.get()` where `mFoo` is an embedded member at non-zero offset | 2 |
| `mPtr->get()` where `mPtr` is a pointer member | 3 |
| `obj->get()` on a **local** pointer or object | 0 |
| Free or static function returning a global / computed value | 1 |
| Any `void` setter, or free function returning `void` / compile-time constant | 0 |
| Bare discarded call `(void)f();` or `(f()) ? (void)0 : (void)0;` | 1 |
| Compound discarded call `(void)(x < f());` or `(void)0;` | 0 |

Additional slot costs:

- **Accessor chains:** An accessor reserves frame only when its result is the receiver of *another inlined call*. The final link (or an accessor feeding an out-of-line `bl`) is free.
- **`T x = f();` vs `T x; x = f();`:** For an inlined `f`, initialization creates a return temp plus `x` (2 objects); declare-then-assign constructs directly into `x` (1 object), changing only the frame.
- **Naming an argument removes a bound temp:** Splitting `f(g())` into `u32 t = g(); f(t);` removes the bound arg temp if `t` fits in a register (if `t` goes to memory, it shifts offsets above it).
- **Post-increment iterators:** `it++` (`operator++(int)`) on list iterators often costs 3 temps (`0xC` bytes) per site, whereas `++it` costs 0.
- **Named locals inside proven helpers:** A namespace/static helper reserves nothing when inlined unless its body has a named local (1 slot per expansion site). Remember that an initialized local also adds +1 statement toward the 15-statement inline gate.
- **Other slot holders:** Struct locals (even when scalarized to registers), block-scoped arrays (even with constant indices), redundant pointer casts (shift offsets below by 4), each int-to-float conversion site (8 bytes), folded constant locals, unused locals, and sub-word (`u8`/`u16`) named locals.

### Measuring a Deficit and Legitimate Levers

1. Count missing slots via compiler dumps (`variables.txt`) or line up every `r1` offset from the top of the frame.
2. Calibrate temporarily with a zero-instruction probe (e.g., `(void)getGlobal();` for 1 slot, or `volatile f32 d[2];` to test size and position). The `(void)getGlobal();` probe works on family A only; on B and C use a referenced `volatile` local.
3. **Delete every probe before testing real candidates.** Never commit pads or probes.
4. Use only legitimate, human-written levers supported by independent evidence: real inline accessors used consistently, named locals for chain receivers, named locals inside proven (`UNUSED`/mapped) helpers, `it++` vs `++it`, declare-then-assign, real constant locals, or default constructor arguments.
