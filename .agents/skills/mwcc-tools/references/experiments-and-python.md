# Experiments, Mutations, and the `mwcc_tools` Python Package

Load this reference when running `experiment.run`, `source.variants`, standard source mutation sweeps, or writing Python scripts with `mwcc_tools`.

## `mwcc_tools` Python Session Basics

```python
from mwcc_tools import Engine, Unit

with Engine(project='/path/to/project') as engine:
    unit = Unit(engine, 'main/MetroidPrime/CControlMapper')
    src_path = unit.info['source']
    src_text = open('/path/to/project/' + src_path, encoding='utf-8').read()

    # In-memory compile and score (working tree untouched)
    edited = src_text.replace('int i = 0;', 's32 i = 0;')
    score = unit.score({src_path: edited}, symbols=['GetMapping__14CControlMapperCF...'])
    print(score['score']['fuzzy'])
```

- `Engine(project=..., binary=..., env=...)` starts `mwcc-tools serve`. Thread-safe across concurrent calls; `engine.last_timing` shows per-stage milliseconds.
- `engine.call(method, **params)` streams results; stopping early cancels the request. `engine.call_one(method, **params)` returns the single result.
- `Unit(engine, name)` loads build metadata (`unit.handle`, `unit.info`, `unit.report`).
- `unit.score(files=None, built=False, symbols=None, rows=False, **options)` matches `objdiff-cli 3.8.2` scoring plus `mwdec`'s `strict` verdict (`exact`, or mismatch classes: `size`, `code`, `reloc-layout`, `target-name`, `unresolved`, `literal`).

## Experiment Plans (`experiment.run` / `Unit.experiment`)

```python
for row in unit.experiment(
    'build/experiments/run-1',
    space={'variants': {'path': 'mapper.variants'}},
    symbols=['GetDigitalInput__...'],
    budget={'candidates': 200, 'compiles': 100, 'seconds': 300},
    jobs=8,
):
    print(row['name'], row['status'], row['fuzzy'], row['scores'])
print(unit.last_summary['control'])  # verify identical_to_build and deterministic
```

### Space Types

- `{"list": [{"name": ..., "files": {...}, "edits": {path: [[old, new], ...]}, "inline_max_size": N, "inject": {...}, "suggested": ...}]}`
- `{"variants": {"text": "..."}}` or `{"variants": {"path": "file.variants"}}` (optional `"file": rel_path`, defaults to unit's source).
- `{"axes": [[SET, ...], ...]}`: Cartesian product of named edit sets `{name, edits}`; names join with ` + `.
- `{"combinations": {"k": K, "up_to": True, "sets": [SET, ...]}}`: subsets of size `K` (or `1..K`).
- `{"inline_max_size": [16, 32, 64, 125]}`: sweeps `inline_max_size(N)`.
- `{"mutations": {"function": F, "families": [...], "depth": 1}}`: standard C++98 source mutations.
- `{"inject": {"function": LINK, "stage": "raw", "sweep": ["copy", "dest"]}}`: PCode edits.

### Variants File Format

Each replacement's `old` block must occur exactly once in the target file (whitespace-sensitive):

```text
### hoist the load
@@@ old
    f32 x = mInput->GetAxis(0);
@@@ new
    const f32 x = mInput->GetAxis(0);
```

### Resume, Deduplication, and Caching

- Passing an existing `output` directory resumes without re-running completed rows (verifies plan compatibility; `budget` and `jobs` may change).
- Duplicate rendered candidates reuse the earlier row (`duplicate_of`) without consuming `budget.compiles`.
- **Persistent compiles:** After 3 requests sharing a prefix before the first edit, the server snapshots the compiler state at the last top-level line before the diff (up to 8 snapshots/session). Disable with `MWCC_PERSIST=0`; cross-check with `MWCC_PERSIST_VERIFY=1`.
- **Pruning stages:** `stages=["compile", {"score": {"prune_if_fuzzy_below": 90.0}}]` marks low-scoring rows as `pruned`.

## Standard Source Mutations

Available via `unit.source_variants(mutations=...)`, `unit.mutation_sweep(output, function, families=..., depth=1)`, or `space={"mutations": ...}`.

Select `function` by unique short name, qualified name (`CSamusHud::UpdateHudDynamicLights`), or C++ signature.

| Family | Transformation |
| --- | --- |
| `reread` | Keep local and substitute its initializer at one later use (supports member/deref/subscript/0-arg call chains; set `alternate_spellings=True` for `(*ptr).F()`) |
| `reuse` | Replace a later occurrence of the initializer's tokens with the local |
| `declaration_variants` | Toggle `const` or swap signedness of recognized types |
| `split_initializer` | Split `T x = expr;` into `T x; x = expr;` |
| `inline_local` | Inline a single-use local into the next statement and drop the declaration |
| `declaration_order` | Swap adjacent independent declarations |

- `depth=1` tries singles; `depth=2` adds non-overlapping pairs (`reread` pairs first; `source.variants` defaults to `mutation_limit=256` at depth 2).
- Check `row['mutation']` for `may_change_meaning` before applying any match (`apply=name` writes to disk in the file's original newline style and refuses if the file changed since start).
- Skips written/address-taken uses, macros, redeclarations/shadowing, initializers with side effects (`=`, `++`, `--`, `new`), functions containing `#if`/`#ifdef`, and C++11 lambdas.

## High-Level Python Helpers (`run_variants`, `run_matrix`)

For programmatic Python-rendered candidates (also exposed in decomp kits as `decomp_experiment` and `decomp_matrix`):

```python
from pathlib import Path
from mwcc_tools import run_variants, run_matrix, checked_replace, score_symbols

root = Path('/path/to/project')
src = 'src/Game/Foo.cpp'
text = (root / src).read_text(encoding='utf-8')

coverage = run_matrix(
    {'scheme': ['1', '2'], 'const': [False, True]},
    lambda c: {src: checked_replace(text, 'int s = 1;', f'{"const " if c["const"] else ""}int s = {c["scheme"]};')},
    files=[src],
    build=['ninja', 'build/G2ME01/src/Game/Foo.o'],
    output_dir='build/experiments/foo-matrix',
    root=root,
    symbols=['Update__4CFooFv'],
)
```

- `checked_replace(text, old, new, count=1)` raises if `old` does not appear `count` times.
- `evaluate(candidate)` lets you attach custom scoring; results persist to `evaluations.jsonl` and `coverage.json`.

## Decomp-Kit Wrapper Scripts

When working inside a game checkout that installed the `integrations/decomp-kits/overlay` scripts, these wrap the same methods:

- `scripts/residual-scan.py -u UNIT... [--below N] [--only VERDICT]` -> `unit.residuals`
- `scripts/try-variants.py -u UNIT [-f FN] --variants v.txt [--apply NAME]` -> `source.variants`
- `scripts/inline-sweep.py N -u UNIT...` -> `unit.inline_sweep`
- `scripts/sinit-profile.py KEEPDIR [TARGET.o]` -> `unit.sinit_profile`
- `scripts/oracle-run.py -u UNIT [-f FN] [--locals] [--schedule] [--blocks] [--cse]` -> `oracle.trace`
- `scripts/oracle-regdiff.py -u UNIT -f FN [--pcode]` -> `oracle.regdiff`
- `scripts/oracle-colouring.py {verify,target,force,search,replay,remap} -u UNIT -f FN` -> `trace.*`
- `scripts/inline-calibrate.py --callee FN [-u UNIT] [--breakdown]` -> `inline.calibrate`

Prefer `mwcc_tools` or `mwcc-tools call` directly for new automation so you read structured JSON rather than parsing text reports.
