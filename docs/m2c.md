# m2c

[m2c](https://github.com/matt-kempster/m2c) turns assembly into a rough C draft. `uv sync` installs it, and `tools/decomp.py` runs it on the assembly that decomp-toolkit writes to `build/[GAMEID]/asm` during the build.

The advice on this page applies to CodeWarrior PowerPC code in general. Compiler versions differ in the details, so check anything that depends on code generation against your own build.

## When to use it

Use m2c when a function or a whole file has no source yet. Cleaning up the draft with the project's real fields and inline helpers usually gets a function close to matching.

Skip it for a function that is already written and nearly matches. There the objdiff view of the remaining differences tells you more than a new draft.

If a file has no headers, classes or declarations at all, recover that structure before decompiling function bodies. A linker map, when the game has one, names the source files and lists every symbol in each of them.

## Decompiling a function

Build the project once so the assembly exists, then pass a function name from `symbols.txt`:

```sh
uv run tools/decomp.py fn_80001234
```

Done by hand, this means finding the unit's `.s` file, copying the mangled name from the `.fn` line, and running m2c with `-t ppc` and `-f`. The script does the same: it finds the file that defines the function and passes it to m2c with `-f`. m2c then prints the function along with declarations and initial values for the globals it uses (`--globals=used`, its default).

The script also adds the files that define the data the function refers to, so m2c can print string literals, float constants, jump tables and initial values. Without them those show up as `extern` declarations. This matters most before `splits.txt` is filled in, when code and data still sit in separate `auto_*.s` files. Pass `--no-data` to leave the extra files out.

Several functions can go in one call, which lets m2c share inferred struct layouts between them:

```sh
uv run tools/decomp.py fn_80001234 fn_80001300 -o draft.c
```

Mangled C++ names with `<` or `>` in them need quotes:

```sh
uv run tools/decomp.py "update__10TContainerFP11TList<4TObj>"
```

## Decompiling a whole unit

`--unit` takes the path of an assembly file below `build/[GAMEID]/asm`, without the extension, and decompiles every function in it:

```sh
uv run tools/decomp.py --unit path/to/file -o build/file_draft.c
```

Write large drafts to a file and read the functions you need from it. A scratch location such as `build/` keeps them out of the repository.

## Options

| Option | Meaning |
| --- | --- |
| `-v GAMEID` | Game version. See [Game versions](ghidra.md#game-versions) for the default. |
| `-u NAME` | Decompile a whole assembly file. |
| `-t TARGET` | m2c target. The default is `ppc-mwcc-c++`, which is what `-t ppc` expands to. Use `ppc-mwcc-c` for C code. |
| `-c FILE` | Context file, repeatable. See below. |
| `--no-data` | Pass only the file that holds the function. |
| `-o FILE` | Write the draft to a file. |

Everything after `--` goes to m2c unchanged:

```sh
uv run tools/decomp.py fn_80001234 -- --gotos-only
uv run tools/decomp.py fn_80001234 -- --stack-structs
```

`uv run m2c --help` lists what m2c accepts. `uv run m2c` also works by itself for anything the wrapper does not cover.

## What the draft is good for

- The output is rough. Placeholder structs, wrong field names, missing types and the occasional broken expression are normal.
- m2c cannot use C++ context, so it will not know a C++ project's classes. See [Context files](#context-files).
- The draft is for orientation. When it disagrees with the assembly or with the diff, the draft is wrong.

Read it for the control flow, the order of calls, the stack layout and the data a function touches. Then write the function with the project's own types and check every change in objdiff.

## Reading the draft

Some shapes in m2c output point at a specific piece of original source.

The same getter assigned to one pointer local before every operation is usually an inlined wrapper. m2c prints this:

```cpp
handle = Manager::getHandle(channel->unk0);
handle->setPauseFlag(1);
handle = Manager::getHandle(channel->unk0);
handle->flush();
```

The original most likely called a wrapper each time:

```cpp
Manager::setPauseFlag(channel->unk0, 1);
Manager::flush(channel->unk0);
```

An expression of the form `-(a * b - c * d)` comes from the `fnmsubs` instruction. CodeWarrior emits it for `c * d - a * b`, so write it that way.

A jump that fits no `if`, loop or `switch` and looks like a `goto` is almost always a `return` inside an inlined function. The jump target is the end of the inline expansion. Write a helper with early returns and mark it `inline`. A plain `static` helper would stay in the object file as a symbol of its own.

Functions that are mostly field assignments, such as constructors and `init()` methods, are often quicker to read straight from the `.s` file than from a draft. Each store is one statement, and the constants are the `.obj` blocks in the data sections of the same file.

m2c's own temporaries, casts and placeholder structs are artifacts of the tool. Replace them with real locals and fields. Code that only matches because it keeps them is a fake match: it produces the right bytes without being what the original developers wrote.

## From draft to match

Work through the remaining differences in this order:

1. Control flow and the order of calls.
2. The order of loads and stores.
3. Instruction selection.
4. Registers.
5. The stack frame.

The draft helps with the first two. Registers and the frame often fall into place once the first three are right, so leave them for last.

Make one source change at a time, rebuild, and look at the diff before the next change. Even a small change can move registers and reorder instructions elsewhere in the function.

## Context files

A context file gives m2c the project's types and prototypes, which improves the output a lot. For each source file the build can write one with `ninja build/[GAMEID]/src/path/to/file.ctx`.

m2c parses context as C. It cannot read classes, namespaces, templates or references, so a context file made from C++ headers will fail. For C++ code, run without `--context`, or write a small C file with plain `struct` layouts and prototypes for the function at hand.

m2c caches each parsed context next to it as `*.m2c`. `.gitignore` covers those files.

## Updating m2c

uv installs m2c from its Git repository into `.venv`, and `uv.lock` pins the commit. To move to the newest one:

```sh
uv lock --upgrade-package m2c
uv sync
```
