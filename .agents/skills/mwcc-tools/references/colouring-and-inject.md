# What-If Register Colouring and PCode Injection

Load this reference when diagnosing non-volatile register permutations with `trace.*` or running what-if PCode edits with `run --inject` / `experiment.run`.

## What-If Colouring (`trace.*`)

Use when a function matches structurally and only register assignments differ (especially `r14..r31` or `f14..f31`). Works on GPR (default), FPR (`class_='FPR'`), VR, and CR.

### Recommended Pipeline

1. **Load trace (`trace.load` / `Trace`):**
   - Unit in process (GC 1.3.2, 2.6, 2.7): `Trace(engine, unit, function='FnName', evidence=True)`.
   - Saved trace (or GC 1.3 native oracle): save via `oracle.trace` (`trace_path=P.trace`, `object_path=P.o`) and load with `Trace(engine, load='P', version='GC_1_3', target_asm=...)`.
2. **Verify replay (`trace.verify`):** Always run first. Confirms simplification order, select colours, and non-volatile claims match the traced compile (`result['ok'] == True`).
3. **Derive target registers (`trace.target`):** Pairs our object with post-alloc PCode and target asm by instruction shape. Check for `CONFLICT` (bad pairing or bad `wants`) or `WARNING` (spilled class cannot be trusted). Override ambiguous vregs with `wants={"165": 26}`.
4. **Test order-only feasibility (`trace.force`):** Reorders non-volatile claimers by target register.
   - `EXACT`: The interference graph already supports the target's registers; only colouring order (vreg numbering / degrees) is wrong.
   - Not exact: Still try numbering search first (force is conservative and only reorders non-volatile targets); if numbering search fails, graph edges or nodes must change.
5. **Search edits (`trace.search`):** Runs single-change sweep, then simulated annealing (`iterations=20000`, `restarts=10`), then tightening.
   - `kinds`: default `["drop", "degree", "unlink"]`; pass `[]` for renumbering-only, or add `"link"` to allow adding interference edges.
   - Use `fixed=[...]` for vregs the source cannot rename/move, `nodes=[...]` to restrict search, and vary `seed` if no solution is found.
6. **Check hypotheses (`trace.replay`, `trace.replay_many`):** Test edit lists directly before touching source.
7. **Map back to C++ (`trace.realize`):** Generates candidate source patches (`result['candidates']`, labelled `suggested`) and optionally compiles/evaluates them (`evaluate=unit`). On GC 2.7 with `evidence=True`, follows register births and reaching definitions through backend passes (default limit 8, max 32); other versions use source heuristics (default limit 32).
8. **Compare before/after graphs (`trace.remap`):** Pairs two traces' pre-alloc PCode (`first`, `second`) to verify how a source edit actually changed node numbering, presence, and edges.

### Edit List Syntax

Edits apply in order:

- `["order", [35, 36, 37]]` - renumber nodes into that relative order.
- `["move", 40, "after", 37]` or `["move", 40, "before", 37]` - shift intermediate nodes by one (mirrors moving a declaration).
- `["drop", 35]` - remove a node (e.g. eliminating a coalesced temp like `x != 0` -> `x ? GX_TRUE : GX_FALSE`).
- `["degree", 35, 1]` or `["degree", 35, -1]` - adjust degree (and `["neighbours", 35, 1]`).
- `["link", 35, 40]` / `["unlink", 35, 40]` - add or remove an interference edge.

### Numbering Intuition

Named locals are numbered in reverse declaration order (inner scopes lower), followed by `@`/`$` temporaries, then codegen temporaries. Common source realizations:

- `move`/`order` of a local: toggle `const`, swap signedness (`s32`/`u32`), move declaration, split initializer, or inline into a temp.
- `move`/`order` of a temporary: bind it to a named local (`const T tmp = expr;`).
- `degree +` / `link`: extend a live range (swap independent statements or reread a local belonging to an interfering neighbour).
- `degree -` / `unlink`: split a definition (`x = a; x += b;`) or start it later.

### Limits of Colouring Replay

- Spills are not modelled; edits leaving a node uncoloured are rejected.
- If `verify` is exact and no colouring edit works, check `views.memory_order=true` (scheduler reordering) or run PCode injection.

## What-If PCode Injection (`run --inject` and `inject` Space)

Edits a single function's PCode inside the in-process WebAssembly compiler (GC 1.3.2, 2.6, 2.7) and lets the rest of the compiler run. Cannot be combined with a trace.

### CLI Usage

```sh
# 1. List instruction indices at stage
mwcc-tools run --inject "Think__7CEntityFfR13CStateManager raw list" mwcceppc.exe ... -c a.cpp -o a.o

# 2. Apply an edit
mwcc-tools run --inject "Think__7CEntityFfR13CStateManager raw copy 1200 r33" mwcceppc.exe ... -c a.cpp -o a.o
```

Stages (prefer `raw`, because `presched`/`precolor` edits may be impossible to express in source if the optimizer would fold them):

- `raw`: Before global optimizer.
- `presched`: Before first scheduling (requires scheduling enabled).
- `precolor`: Before register allocation.

Edit operations (stay within one basic block; semicolon-separated for multiple edits):

| Edit | Effect |
| --- | --- |
| `list` | Prints `inject.i INDEX block=B op=OP args=... flags=F` |
| `copy N rR [before M]` | Instruction `N` reads `rR` via a fresh register copied before `N` (or `M`) |
| `dest N [before M]` | Instruction `N` writes its GPR to a fresh register copied after `N` (or before `M`) |
| `move N before M` | Moves `N` past independent instructions (never moves branches/calls or across aliasing memory) |
| `pass N rR\|fR S` | Call `N` also takes arg reg `R` (`r3..r10`, `f1..f8`) copied from `S` (`-1` for as-is) |

### Automated Sweep via `experiment.run`

Prefer an experiment sweep over manual CLI invocations:

```python
rows = unit.experiment(
    'build/experiments/inject-1',
    symbols=['Think__7CEntityFfR13CStateManager'],
    space={
        'inject': {
            'function': 'Think__7CEntityFfR13CStateManager',
            'stage': 'raw',
            'sweep': ['copy', 'dest'],  # or explicit 'edits': ['copy 12 r33', ...]
        }
    },
)
exact = [
    r['name'] for r in rows
    if r['status'] == 'ok' and not r.get('unchanged')
    and r['scores']['Think__7CEntityFfR13CStateManager']['exact_instructions']
]
```

Reading results:

- `unchanged: true` means the optimizer/allocator folded the edit back to the control object.
- Multiple edits with the same `object_sha1` produced identical code.
- A hit on a string address can usually be reproduced by binding the string to a plain local (`const char* s = "...";`), because expression propagation never forwards string constants.
