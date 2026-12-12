# TU Tools, Project Scans, Corpus Verification, and Advanced APIs

Load this reference when comparing translation units, auditing header changes, scanning whole projects, testing alternate compiler versions, running `corpus` parity checks, or using development provenance/source-search methods.

## Whole-Project Pattern Scan (`project.scan`)

Scans every unit's built object against its target object (takes a few seconds for a full game; build the project first):

```sh
mwcc-tools call project.scan project=PROJECT differing=true
mwcc-tools call project.scan project=PROJECT patterns=literal_reload units=Enemies/CDarkSamus
mwcc-tools call project.scan project=PROJECT function=Think__ instructions=true
```

Built-in patterns:

- `literal_reload`: A constant-pool literal or global loaded more than once in a function (indicates a value-numbering kill or writable literal copy).
- `repeated_load`: Same base+offset or symbol load repeated with no intervening store, call, or base write.

Use `instructions=true` to inspect disassembled instructions (`offset`, `text`, relocation `symbol`) on both sides for custom scans.

## Translation-Unit Comparison Tools

All take `text=true` for a readable report.

### `inline.diff`

Compiles two TUs (or one TU with and without `files` overlay, since `b` defaults to `a`'s on-disk unit) with `full_cost` and compares inline decisions per callee:

```sh
mwcc-tools call inline.diff a.unit=main/UnitA b.unit=mod/UnitB target=true text=true --project ../project
```

With `target=true`, compares emitted functions against `.fn` entries in target asm and outputs verdicts (e.g., `"not inline as written"` when a call was inlined in pass 0 well under threshold). Inspect outermost mispredictions first; remember the linker deduplicates/strips weak functions.

### `inline.window` and `inline.calibrate`

- `inline.window`: Computes the range of `inline_max_size` values consistent with all target inlining decisions in a unit. If the current limit is outside the window, fix the build flag rather than the source. An empty window indicates source differences or per-function limits.
- `inline.calibrate`: Lists our inline cost of each instance of `callee` beside whether the target inlined it (`binary=true` covers the whole binary).

```sh
mwcc-tools call inline.window project=../project unit=main/Collision/CollisionUtil text=true
mwcc-tools call inline.calibrate project=../project callee=rstl::vector text=true
```

### `tu.data_diff`

Compares data sections (`.data`, `.sdata`, `.sdata2`, `.rodata`, etc.) against `.obj` blocks in target asm, pairing by contents and flagging missing, extra, relocated, or wrong-section objects:

```sh
mwcc-tools call tu.data_diff project=../project unit=main/Kyoto/Particles/CElementGen text=true
```

Float literals are emitted in first-use compile order; out-of-order float literals point to function ordering or a missing/extra function that used the literal first.

### `tu.header_impact`

Finds every unit including a changed header (via ninja's deps log) and compiles each before and after with the oracle:

```sh
mwcc-tools call tu.header_impact project=../project git=HEAD units='["Kyoto"]' jobs=4 text=true
```

Reports per-function similarity changes (`WORSE` / `better`), inline decision flips, and frame/slot shifts. Use `units` to scope large headers and `jobs` for concurrency.

## Testing Alternate Compiler Versions

Pass `compiler` to `unit.score` or `unit.compile` (directory under `build/compilers`, e.g. `GC/2.0p1`, `GC/2.5`, `GC/1.3.2`, or relative exe path):

```sh
mwcc-tools call unit.score project=PROJECT unit=UNIT compiler=GC/2.0p1
```

Versions without Wasm modules run as a process (slower, source-only overlay, uncached). Not applicable to `oracle.trace`.

## Corpus Verification (`mwcc-tools corpus`)

Verifies oracle/stock or native/Wasm byte equality over canaries or project build graphs:

```sh
mwcc-tools corpus --version GC_1_3_2 --canaries path/to/canaries --jobs 8
mwcc-tools corpus --version GC_2_7 --project path/to/project --keep out-dir
```

For pinned, reproducible multi-project replay:

- `--write-manifest FILE` freezes graph hashes, flags, and compiler hashes; replay with `--manifest FILE --cache DIR`.
- `--strict` compares exit codes, raw console bytes, and all output files byte-for-byte.
- `--details` clusters differences and pinpoints the first changed instruction byte and function.
- `--trace-reference OTHER --trace-only PREFIX` or `--iro-phases all` locates the first trace or optimizer-phase divergence.

## Development APIs (Provenance, Source Search, Reduction, Indexing)

Require a locally built `mwcc-tools` checkout (`MWCC_ORACLE_ROOT`) with the Rust producer (`mwcc-tools configure --version V --oracle`). Set `MWCC_IN_PROCESS=0` when an objective needs expression, dispatch, coalescing, or call-argument context streams (partial in Wasm).

| Method | Purpose |
| --- | --- |
| `provenance.inspect`, `provenance.compare` | Inspect/compare backend value births, coalescing decisions (`pv.coalesce.*`), and pre-simplify graphs from a `streams.backend=true` trace or `capture_path`. |
| `source_search.run`, `source_search.replay`, `source_search.state`, `source_search.evaluate` | Search guarded C++ edits against an explicit compiler-behavior objective (`verified_success` requires fresh independent verification). |
| `source_reduce.run`, `source_reduce.replay` | Shrink a reproducer while preserving a compiler mechanism. |
| `source_repro.export`, `source_repro.verify`, `source_repro.replay` | Export and independently replay retained reproducer bundles. |
| `source_index.ingest`, `source_index.origins`, `source_index.query`, `source_index.verify` | Index matched source and query for matching compiler mechanisms. |
| `source_arenas.*`, `source_nodes.*` | Inspect guarded frontend arena allocations and expression-node snapshots. |
