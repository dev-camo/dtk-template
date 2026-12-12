# Oracle Trace Views Reference

Load this reference when running `oracle.trace` or `oracle.regdiff` and interpreting compiler internals.

## Running `oracle.trace`

Unit form (uses the unit's `build.ninja` edge and compares against the build object):

```sh
mwcc-tools call oracle.trace project=../project unit=main/Foo function=Draw views.text=true
```

Standalone source form (`version` defaults to `GC_1_3_2`; compares against the stock compiler unless `check=false`):

```sh
mwcc-tools call oracle.trace source=example.cpp version=GC_2_7 flags='["-O4,p","-inline","auto"]' views.text=true
```

Key options:

- `function` matches a display or link name; `link` requires an exact mangled link name.
- `files` (for a unit: `{rel_path: text_or_null}`) or `overrides` (for a source: `["PATH=REPLACEMENT"]`) apply private overlays.
- `object_path` saves the compiled `.o`, `trace_path` saves the raw `.trace`, and `capture_path` (source form) writes a verified envelope (`compilation.check_status.status == "verified"`).
- `oracle.analyze` (`trace_path=... version=...`) re-analyzes a saved trace without recompiling.

## Registers and Scheduling

- `views.pcode=true`: Prints PCode given to the allocator, block by block (`%r60` is virtual register 60). Add `views.flags=true` to print each instruction's PCode flags (`fIsRead`, `fIsConst`, etc.).
- `views.exchange="r41,r42"`: Explains why two vregs of the same class were coloured in their observed order (push step, neighbour that freed it, degrees, spill costs, free colour mask, and with CSE enabled, what expression or local each holds).
- `views.schedule=true`: Shows pre-allocation and post-allocation list-scheduler picks per cycle and why every losing candidate lost (not ready / latency wait, busy unit, or tie-break: urgency, scheduled successors, height, opcode rank, program order).
- `oracle.regdiff`: Focuses only on registers that differ from the target (`project`, `unit`, `function`, `text=true`, `full=true`).
- **Reading register notes:** When `r0` is a neighbour, the report flags it because `r0` cannot be a base register (reads as 0 in address operands). Lowest free colour in mask is taken; when none is free, non-volatile registers are claimed from `r31` downward.

## Memory Order and Aliasing (`views.memory_order`)

GC 2.6 and 2.7 in-process only (requires `gc2` alias probes; automatically enables `streams.alias_queries` and scheduling).

```sh
mwcc-tools call oracle.trace project=P unit=U function=F views.memory_order=true views.text=true
```

Use when `trace.verify` is exact and no colouring edit fixes the registers: if the alias analysis says a load and store cannot alias, the scheduler moves the store into the load's latency shadow, changing live ranges and therefore the interference graph.

- **Read-only memory rule (`CParser_IsReadOnly`):** Pointer arguments (including `this` in a `const` method) get a distinct virtual alias if `restrict` or pointing to `const` memory of a class with no `mutable` member in itself, its bases, or its member classes.
- **How to force may-alias:** Add a `mutable` member (affects all `const` methods of that class and classes holding/deriving from it, so check project-wide impact with `tu.header_impact`), make the method/pointer non-const, or remove `restrict`.

## Locals, Scalarization, and Stack Frame (`views.locals`)

Use with `function`. Produces five sections (parts 3-5 require target asm):

1. **Scalarizer (`IRO_ScalarizeClassDataMembers`):** Shows each local aggregate or temporary as `split into scalars` or `KEPT IN MEMORY` with the exact reason:
   - Whole-aggregate use (by-value arg, return, assignment).
   - Non-constant offset index.
   - Overlapping uses at different sizes/types.
   - Address taken (pointer analysis off, or reachable by a call).
2. **Copy rules (verified on GC 2.7):**
   - POD assignment (`g = f`) is member-by-member (allows splitting).
   - Copy construction with no user copy constructor is a whole copy (keeps both in memory).
   - Compiler-generated `operator=` copies each member whose class lacks a **user** `operator=` whole, even if it has a user copy constructor. Fix by adding an inline user `operator=` (for assignment) or inline user copy constructor (for construction).
3. **Formals of inlined calls:** `substituted` (aliased lvalue/const-ref/`this`), `reference` (temporary; labelled `BY VALUE, a class of N` when callee takes a class by value), `local` (fresh local or address-holder), `unused`.
4. **Target frame & slot shifts:** Groups paired `r1` accesses by offset delta (`target - ours`); a singleton group pinpoints a temporary constructed in a different order.
5. **One-sided objects & identical copies:** Detects target-only runs of repeated stores of the same registers where only one copy is read back (often a macro evaluating an argument multiple times).

## Inlining (`views.inline_cost`, `views.near`, `views.instantiation`)

The inliner makes one pass per inline depth (default max depth 8).

- `views.inline_cost=CALLEE` with `streams.full_cost=true`: Breaks down statement-by-statement cost of `CALLEE` and nested inline bodies. Always add `streams.full_cost=true` when a call was kept, because the compiler stops counting once it exceeds the threshold (reporting 126-128 for threshold 125).
- `[limit +1: LINK ...]`: A call hit the inline depth limit, which forces cost to `threshold + 1` regardless of size. `full_cost` reports `limit_paths` trees and `sensitivity` (`body` vs `no body` flips).
- `views.near=N`: Lists every automatic inline decision within `N` of the threshold across all functions.
- `views.instantiation=TEXT`: Chronological timeline of when matching functions were queued, requested by inliner, parsed (`NO BODY yet`), compiled, and marked for emission (and why: remaining call/address, destructor in exception actions, or vtable/initializer).

## CSE, IR, and Value Numbering

- `views.cse=true`: Lists temporaries made by `IRO_CommonSubs` in creation order. Temporaries are created in order of their **first repeat** in flattened linear IR (which can flatten binary operands right-first), not first occurrence. Reports `occurs before ... but repeats after it` pairs.
- `views.ir="LINE"` (or `"all"`): Shows linear IR for that line per pass (enables `views.cse`) plus copy propagation, expression propagation, and dead-assignment removals (explains why a named local disappeared into a `@T` temporary).
- `views.value_numbering=true` and `views.why_not_cse="A,B"` (GC 2.6/2.7 in-process only): Explains why a load or candidate op on line `B` reused, forwarded, or failed to reuse line `A` (different extended basic block, `killed_by` store/call, different PCode flags such as `fIsConst`, or register value changed).
- `views.alias=true`: Prints `gather_alias_info` tables (add `streams.alias_queries=true` for every query).
- `views.objects=true`: Lists compiler-made static objects (`@N`: literals, writable const-ref copies in `.data`/`.sdata` vs `.sdata2`, strings) with sections and decoded float/string values. Works on any version.
- `views.stages="value numbering,copy propagation"`: Prints PCode after matching debug-listing stages (`listing` for all).

## Basic Blocks (`views.blocks`)

Shows raw -> optimized -> merged -> merged2 block counts and why cuts/merges occurred.

- Codegen cuts a new block at statement start once raw PCode exceeds 100 instructions; `Peephole_MergeAdjacentBlocks` merges adjacent blocks only if combined optimized size is <= 100.
- To test whether target blocks were cut at a different size (source compile form only, GC 1.3/1.3.2/2.7), pass `cut_limit="N"` and `merge_limit="N"` (`0`..`127` or `"none"`).
