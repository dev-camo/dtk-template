# Ghidra

`tools/ghidra_dtk.py` drives Ghidra without the GUI through [PyGhidra](https://github.com/NationalSecurityAgency/ghidra/tree/master/Ghidra/Features/PyGhidra). For each game version it keeps a Ghidra project in `ghidra_project/` that holds that version's `main.dol` with the names from its `symbols.txt`, and it answers the questions that come up while matching: what a function looks like in Ghidra's decompiler, who calls it, and which code uses a string.

The same projects open in the Ghidra GUI, so work done in either place is shared.

## Setup

Install Ghidra 12.0 or newer and its JDK, then tell the script where Ghidra lives:

```sh
export GHIDRA_INSTALL_DIR=/path/to/ghidra
```

`--ghidra-dir` does the same per command. If neither is set, the script tries a few common locations such as `/opt/ghidra`.

Stock Ghidra has no Gekko/Broadway processor, so it cannot disassemble paired-single instructions (`psq_l`, `ps_madd` and so on). Install the [Ghidra-GameCube-Loader](https://github.com/Cuyler36/Ghidra-GameCube-Loader) extension to get one. The script uses `PowerPC:BE:32:Gekko_Broadway` when it is installed and falls back to `PowerPC:BE:32:default` with a warning when it is not. The fallback is fine for integer code. Functions that use paired singles will have gaps.

## Game versions

Each directory in `config/` is a game version with its own DOL, `symbols.txt` and `splits.txt`. The script keeps them apart: version `GAMEID` lives in `ghidra_project/GAMEID.gpr`, and every command reads the configuration of the version it works on.

The version is chosen in this order:

1. `-v GAMEID` on the command line. Case does not matter.
2. The `DTK_VERSION` environment variable.
3. The only directory in `config/`, if there is just one.
4. The default version in `configure.py`, with a note on stderr saying which one was picked.

[`tools/decomp.py`](m2c.md) follows the same order.

```sh
uv run tools/ghidra_dtk.py import -v GAMEID
uv run tools/ghidra_dtk.py import -v GAMEID2
uv run tools/ghidra_dtk.py strings 'error' -v GAMEID2
uv run tools/ghidra_dtk.py status
```

`status` lists the versions, where each one's binary is, and what has been imported:

```
Ghidra projects: ghidra_project
GAMEID
  binary   orig/GAMEID/sys/main.dol
  project  ghidra_project/GAMEID.gpr
  program  main
GAMEID2
  binary   orig/GAMEID2/sys/main.dol
  project  not imported
```

Addresses and names differ between versions, so a name or address taken from one version's output may not exist in another.

## Importing

Run the build first so `symbols.txt` is filled in, then:

```sh
uv run tools/ghidra_dtk.py import
```

This reads the DOL named by `object` in `config/[GAMEID]/config.yml` for the chosen version and does the following:

1. Creates one memory block per DOL section, named after the sections in `symbols.txt` (`.init`, `.text`, `.sdata2` and so on). The bss range from the DOL header is split around the small data sections it overlaps.
2. Sets `r13` and `r2` to the small data bases found in `__init_registers`. The decompiler needs them to resolve `@sda21` accesses to real symbols.
3. Applies `symbols.txt`: function boundaries, names, and data types for the entries marked `data:float`, `data:string` and the like.
4. Runs Ghidra's auto-analysis and saves the result to `ghidra_project/[GAMEID].gpr`.

A DOL of about 1 MB takes around 20 seconds. Larger games take longer.

Importing does not need a built project. If `symbols.txt` is still empty, the sections get generic names and Ghidra's analysis finds the functions by itself.

`--binary FILE` imports another file, and `-p NAME` picks its name inside the Ghidra project. ELF files go through Ghidra's own ELF loader and bring their own symbols:

```sh
uv run tools/ghidra_dtk.py import --binary build/GAMEID/main.elf -p main_elf
```

The DOL loader does not handle RELs.

Every other command works on the program called `main` unless `-p` says otherwise.

## Decompiling

```sh
uv run tools/ghidra_dtk.py decompile fn_80001300
uv run tools/ghidra_dtk.py decompile 0x80001300 fn_80001400 -o draft.c
```

A target is a symbol name or an address. An address inside a function selects that function.

`--unit` decompiles every function of a unit in `splits.txt`. The full path or the file name both work:

```sh
uv run tools/ghidra_dtk.py decompile --unit Runtime.PPCEABI.H/global_destructor_chain.c -o draft.c
```

Ghidra and [m2c](m2c.md) make different mistakes, so the two drafts are worth reading side by side. m2c stays closer to the instructions and Ghidra is better at types that flow across functions.

## Cross-references and strings

```sh
uv run tools/ghidra_dtk.py xrefs fn_80001234
```

```
fn_80001234 @ 0x80001234: 2 references
  UNCONDITIONAL_CALL     0x80002028  fn_80002000+0x28
  UNCONDITIONAL_CALL     0x800025d8  fn_80002400+0x1D8
calls 1 functions
  0x80003000  fn_80003000
```

For data, the list shows the reads, writes and address-of references that Ghidra found.

`strings` takes a case-insensitive regular expression and prints each match with the functions that use it. Assert messages and file names in strings are often the quickest way to work out which source file a group of functions came from.

```sh
uv run tools/ghidra_dtk.py strings 'error'
```

```
0x80100000  'Error: cannot allocate %d bytes, %d available.\n'  <- fn_80001300
0x80100040  'heap.cpp: error, block %p is corrupt\n'  <- fn_80001300, fn_80001400
```

## Keeping names in step with `symbols.txt`

`symbols.txt` stays the source of truth. Two commands move names between it and Ghidra.

After editing `symbols.txt`, or after decomp-toolkit rewrites it:

```sh
uv run tools/ghidra_dtk.py sync
```

`sync` applies new and changed names and creates functions that were added. It leaves alone any name that was changed by hand in Ghidra, unless `--force` is given.

After renaming things in the Ghidra GUI:

```sh
uv run tools/ghidra_dtk.py renames
uv run tools/ghidra_dtk.py renames --apply
```

The first form lists the names that differ. `--apply` writes them into `symbols.txt` and keeps the rest of each line as it was. Check the result with `git diff` before building, because the names have to be valid for the linker.

When `symbols.txt` gives one address several names, the function's name is the main one in Ghidra and the others become extra labels.

## Running your own scripts

`run` executes a Python file with the program already open:

```sh
uv run tools/ghidra_dtk.py run my_script.py arg1 arg2
uv run tools/ghidra_dtk.py run my_script.py --save
```

The script starts with these names defined:

| Name | Value |
| --- | --- |
| `program`, `currentProgram` | The Ghidra `Program` |
| `flat_api` | A `FlatProgramAPI` for the program |
| `monitor` | A task monitor |
| `project` | The Ghidra `Project` with `--save`, otherwise `None` |
| `session` | The helper's session object. `session.addr(0x80001234)` makes an `Address` |

`ghidra.*` imports work as in any PyGhidra script, and arguments arrive in `sys.argv`. The script runs inside a transaction, so it can change the program. Without `--save` it works on an in-memory copy, and its changes are thrown away.

```python
# Print the ten largest functions.
functions = sorted(
    program.getFunctionManager().getFunctions(True),
    key=lambda f: f.getBody().getNumAddresses(),
    reverse=True,
)
for f in functions[:10]:
    print(f.getEntryPoint(), f.getBody().getNumAddresses(), f.getName())
```

Addresses at `0x80000000` and above do not fit in a Java `int`, so `flat_api.toAddr(0x80001234)` raises `OverflowError`. Use `session.addr(0x80001234)` or `flat_api.toAddr("0x80001234")`.

## Several agents or people on one machine

Every command starts its own Ghidra in its own process, so any number of them can run at once. They only meet at the project files, and Ghidra allows one process at a time to hold a project open for writing. The script works within that rule as follows.

Commands that only read never take the lock. `decompile`, `xrefs`, `strings`, `renames`, `status` and `run` without `--save` open the project data read-only. They run next to each other, next to a command that is writing, and while the project is open in the GUI.

Commands that write wait their turn. `import`, `sync` and `run --save` need the lock. If another process holds it, they print a note and retry until it is free, for up to `--lock-timeout` seconds (600 by default), and then fail with a message.

When several agents start `import` for the same version at once, one of them does the work. The others wait, find the program already there and stop with "already imported", which is safe to ignore.

A read that starts in the middle of another process's save can fail or see the older state. Run it again.

The shared project suits agents that mostly query. An agent that writes a lot, or that should not see the others' renames, can have a project directory of its own:

```sh
export GHIDRA_DTK_PROJECT_DIR=/path/to/agent1/ghidra_project
uv run tools/ghidra_dtk.py import
```

`--project-dir` does the same per command. Agents in separate Git worktrees need none of this, because each worktree has its own `ghidra_project/`.

Each agent can also use its own Ghidra install by setting `GHIDRA_INSTALL_DIR` in its environment.

## Using the GUI

Open `ghidra_project/[GAMEID].gpr` from Ghidra's project window. While it is open there, the commands that read keep working and the commands that write wait until the project is closed.

To start over, run `import --overwrite`. That discards everything done to the program in Ghidra, including renames that were not written back with `renames --apply`. Deleting `ghidra_project/` removes all imported programs of all versions.
