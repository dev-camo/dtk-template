# Control Flow and Inlining in MWCC

Use this reference when matching branches, ternaries, `&&`/`||` boolean expressions, switches, release-stripped asserts, or diagnosing why MWCC inlined a function at one site and emitted `bl` at another.

**Compiler scope:** Sections tagged **[A]** hold on family A only (`GC/1.0` to `1.2.5n`). Families B (`GC/1.3` to `2.7`) and C (`GC/3.0`, Wii) replace them with the rules in `compiler-versions.md`, sections 3 and 4.

## 1. Control Flow Patterns

### `if` / `else`

- MWCC **never** swaps the true and false blocks. Source polarity matches assembly 1-to-1: `cmplwi r31, 0; beq L_else` followed by the non-null path means `if (p != nullptr)`.
- Find where an `if`/`else` ends by locating the unconditional `b .L_end` at the bottom of the true arm; `.L_end` is the first statement after the `if`. A misplaced closing brace changes only a single branch target, which barely moves the match percentage.

### Ternaries vs Early Returns [A]

On families B and C a simple integer select compiles to the same branchless code (`srawi`/`andc`, `srawi`/`xor`/`subf`) whether it was written as a ternary or as an early return, so the signatures below apply to family A and, on the others, to float selects and selects too large to be made branchless.

MWCC may pre-load the "else" value into the result register before the compare so the false block disappears:

- **Ternary signature:** Branch target contains only `fmr`/`mr` into the result register, or the constant is loaded *before* the compare (`f32 x = d < 0.0f ? 0.0f : d;`).
- **Early `return` signature:** The constant is loaded *inside* the taken branch (`if (d < 0.0f) return 0.0f;`).
- Write chained clamps as two ternaries with a named intermediate rather than one nested ternary.
- Compares preserve source operand order: `a > b` emits `fcmpo cr0, a, b`.

### Sequential Integer Compares

(Family A emits the single range test below; B adds a second compare after it; C emits a branchless `subfic`/`orc`/`srwi` form.)

MWCC can fold `if (a == 8 || a == 9 || a == 10)` into `if ((u32)(a - 8) <= 2)`. When you see a range subtraction on an enum in disassembly, write it back as separate `==` comparisons.

### `&&` / `||` Chains Assigned to `bool` [A]

Families B and C branch directly and materialize the result once in one register, and turn `x < y ? false : true` into branchless carry arithmetic, so the flag-temp signatures below identify the source form on family A only.

- Assigning a multi-term `&&`/`||` expression to a `bool` creates intermediate flag temps (`CInline_SerializeELOR`): several `li rN, 0`, `li rN, 1` at success points, `cror`/`mfcr`/`extrwi`, and `clrlwi.`/`beq` merges across **two or more registers**. Nested `if` statements branch directly to the body and do not create these merges. Group parentheses to match flag nesting.
- A **ternary chain** assigned to a `bool` writes the destination directly in each arm, using **one** register (`li rN, 0` / `li rN, 1` into the same register, then one `clrlwi. rN, rN, 24`).
- A comparison inside a ternary arm emits `mfcr`/`extrwi`. If the target branches there instead, the arm itself is a ternary (`x < y ? false : true`, not `x >= y`).
- An `&&` inside a ternary condition is evaluated as `0`/`1`, not short-circuited.

### `switch` Statements

- Compiles either as a jump table (`mtctr`/`bctr`) or a binary-search branch chain (multiple conditional branches after one `cmpwi`).
- MWCC **never** reorders `case` labels; match the jump-table or branch-chain order exactly.
- Wii compilers lower a small switch to a linear `cmpwi`/`beq` chain in case order where every GC compiler (including `GC/3.0`) emits the binary search.
- A compare constant in a branch-chain switch is not always an explicit `case` value: `build_case_ranges` inserts default ranges between gaps, so `emit_case_range_binary_search` can compare against the start of a default gap.

### Goto-Like Control Flow

A jump that does not fit any structured `if`, `switch`, or loop is almost always an **early `return` inside an inlined helper**, where the jump target is the end of the inline expansion. Factor the block into a helper with early returns. If the map has no `UNUSED` symbol for it, mark the helper `inline` (or `static inline`), never plain `static`.

### Release-Stripped Debug Code and Asserts

Disabled asserts and warnings still affect MWCC codegen:

- `if (cond) {}` leaves the compare as dead nodes that survive through register allocation and steal registers. **[A]** Families B and C delete the dead compare.
- `if (cond) (void)0;` evaluates `cond` (preserving loads) but drops the compare before the back end. Use the project's assert/warning macros (which expand to `(void)0;`), never raw empty braces.
- `(void)0;` is an `ST_EXPRESSION` node: it changes temp numbering, can reserve a frame slot if wrapping a bare call, and **counts as 1 statement** toward the auto-inline statement gate (and, on family B, adds to the callee's inline cost). The frame-slot effect is **[A]**. A single assert can push a callee over the inline limit.
- **Dead `subfc`/`subfze` pair [A]:** MWCC lowers `unsigned >= 0` using carry arithmetic (`li 0`, `li -1`, `subfc`, `subfze`). When the result is unused, the arithmetic (or hoisted `li`s in a loop preheader) survives. `(cond) ? (void)0 : (void)0;` drops the second half of an `&&`, whereas `(void)(cond);` keeps it. (Note: `x == -1` on unsigned emits `addis r0, rX, 1; cmplwi r0, 0xffff`, which is a real compare.)

## 2. MWCC Inlining Mechanics

The numbers in this section are family A's. Before using any of them on another compiler, read the limits table in `compiler-versions.md`, section 3: family B replaces the pass ladder with a cost limit of roughly 30 simple statements that applies at every depth and to in-class bodies too, with an auto-inline gate of 30 statements from `GC/1.3.2`; family C has no size limit at `-O4,p` and a strict call-size test at `-O4,s`. `#pragma inline_bottom_up off` brings the ladder back on B and C.

### Is a `.cpp` Callee Inlinable at All?

(Applies with `-inline auto`, which Wii compilers also enable implicitly at `-O4`. The 15-statement limit is 30 on `GC/1.3.2` to `2.7`; family C inlines varargs callees.)

For functions defined out-of-line in a `.cpp`, `CInline_GenFunc` checks two per-function gates (identical at every call site; **differences between two call sites are never caused by the callee's gate**):

1. **`CInline_IsSmallFunction`:** At most **15 statements** and at most **1024 bytes** of locals (on `GC/1.2.5`).
2. **`CInline_CanInline`:**
   - `CI_CanInline0` (never inlined): varargs, or a by-value class parameter or return value whose class has a destructor.
   - `CI_CanInline6`: expression statements only, plus one final `return`.
   - `CI_CanInline3`: contains control flow.

Flat statement count table (counts everything except `ST_NOP` and `ST_LABEL`):

| Source Construct | Statements |
|---|---|
| Declaration with initializer (including `T& r = x;`, `T* p = &x;`) | 1 |
| Declaration without initializer | 0 |
| `if (c) stmt;` | 2 (`if` + body; label is free) |
| `(void)0;` (including release-stripped assert macro) | 1 |
| Empty `;` or `{}` | 0 |
| `break`, `continue` | 1 |
| `while` or `for` | 4 |
| `return` (including implicit `return` in `void` functions) | 1 |
| `&&` chain in a single `if` | 1 |

- **Target inlines, our build calls `bl`:** Original body was `<= 15` statements. Look for an inlined helper replacing a multi-statement block, or fold `if (c) continue;` guards into one `&&` condition.
- **Target calls `bl`, our build inlines:** Original body exceeded 15 statements (e.g., an extra named local or a release-stripped assert pushed it to 16).

### In-Class Bodies and Templates

- A method defined **inside the class body** sets `Q_INLINE`: MWCC bypasses `CInline_IsSmallFunction` (inlines even 25+ statements) and ignores `#pragma dont_inline`. On family B the body is still subject to the cost limit: an in-class body of about 31 simple statements stays a `bl`.
- A **class template** member defined outside the class body without the `inline` keyword is never inlined (always emits `bl`), and neither is a function template instance not declared `inline`, even with `-inline auto` (all families). Move it inside the class body only if every caller in the binary inlines it.

### The Inline Pass Ladder [A]

(Families B and C: only with `#pragma inline_bottom_up off`, with budgets 10 / 7 / 3 on B and 12 / 9 / 4 on C. By default they allow 8 levels with the same limit at each. `-inline level=N` removes the size budgets on family A.)

`CInline_Expand` sweeps the statement list in passes with shrinking budgets (`GC/1.2.5`):

| Pass | Origin of Call | Max Callee Statements |
|---|---|---|
| 0 | Written directly in source | Unlimited (if inlinable) |
| 1 | Uncovered by a pass-0 expansion | 10 |
| 2 | Uncovered by a pass-1 expansion | 7 |
| 3 | Uncovered by a pass-2 expansion | 3 |
| 4 | None (no pass 4 exists) | 0 (always `bl`) |

- Any call inside a pass-3 expansion stays a `bl` - even a 1-statement getter that MWCC inlines everywhere else - causing MWCC to emit a weak copy in that TU. Signature: a `bl` to a trivial accessor right next to an inlined expansion of the same accessor.
- Calls chained in one statement's arguments (`a()->b()->c()`) are walked in the same pass (1 pass, not 3).
- **A call in the argument of an expanded call drops one pass deeper** (e.g., `stack.push(fetch())`: `push` is pass 0, implicit conversion is pass 1, `fetch` is pass 2).
- To push one callee deeper than a sibling without changing the callee's body, wrap it inside another inline's body rather than nesting it as an argument.

### Why a Pass-0 Call Stays a `bl`

A pass-0 call is expanded unless:

1. **It is in a conditional sub-expression [A]:** (families B and C inline these) RHS of `&&`, `||`, or `,`, an arm of `?:`, or a null-check condition. There, `CI_CanInline3` callees stay `bl` while `CI_CanInline6` callees still expand. (An `if (...)` condition itself is *not* conditional, and `new T(...)` puts the ctor on the unconditional side so `CI_CanInline3` ctors expand.)
2. **Non-expression statement with early return:** The call is the full expression of `return`, `if`, or `switch`, and the callee has a `return` before its last statement.
3. **Pass depth overflow:** The site came from an earlier pass and exceeds that pass's statement limit.
4. **Not inlinable:** `CI_CanInline0`, body not yet defined (without `-inline deferred`), or virtual call through vtable.
5. **Too costly (families B and C):** the callee's estimated size is over the limit (`compiler-versions.md`, section 3), or the call sits at the depth limit.

Things that do **not** affect inline decisions: argument shape, `Class::f()` vs `this->f()`, or source position of an in-class body under `-inline deferred`.

### Default-Argument Constructors Cost One Pass [A]

(Pass depth only limits size under the ladder. On families B and C the extra level matters only at the 8-level depth cap.)

Calling a constructor with zero arguments when it has default parameters (`Foo(int a = 0, int b = 0)`) causes MWCC to synthesize a 1-statement wrapper `__ct__FooFv`, pushing the real constructor body **one pass deeper** (the same applies to default-initialized members of that type). Signature: calls inside a ctor body stay `bl` even though they seem to fit the pass budget.

Conversely, when a call passes values equal to a callee's default arguments, **omit them and use the defaults** so MWCC matches the original pass depth.

### Inspecting Out-of-Line Weak Copies and Wrapper Inlines

- **Diff out-of-line copies first:** When the target emits a weak copy of an inline in some TU, that copy is ground truth for the inline's body. Check its `blr` count: two `blr`s with no join proves `if (a) return a; return b;` (`CI_CanInline3`), not a ternary (`CI_CanInline6`), which changes every caller's inlining behavior.
- **Repeated lookup = wrapper inline:** If `m2c` repeatedly reloads the same handle before every operation (`p = getHandle(id); p->op1(); p = getHandle(id); p->op2();`), the source likely called static/namespace wrappers (`op1(id); op2(id);`).
- **`-inline deferred` vs forward order:** Without `-inline deferred`, MWCC can only inline a helper into functions defined *below* it in the `.cpp`; only symbols below an `UNUSED` function in the map can be its callers.
