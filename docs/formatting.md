# Formatting and linting

The C/C++ sources are checked by two tools:

- [clang-format](https://clang.llvm.org/docs/ClangFormat.html) for layout, configured in [`.clang-format`](/.clang-format).
- [cppcheck](https://cppcheck.sourceforge.io/) for bugs, with C checked as C89 and C++ as C++03.

`uv sync` installs both into `.venv`, at the versions pinned in `uv.lock`. [`tools/lint.py`](/tools/lint.py) runs them, and the [Lint workflow](github_actions.md#lint-workflow) runs the same script on every pull request.

- [Running the checks](#running-the-checks)
- [Style](#style)
- [Code clang-format must not touch](#code-clang-format-must-not-touch)
- [cppcheck](#cppcheck)
- [Settings](#settings)
- [Editors](#editors)
- [Adding the checks to an existing project](#adding-the-checks-to-an-existing-project)
- [Upgrading clang-format](#upgrading-clang-format)

## Running the checks

```sh
uv run tools/lint.py                 # check formatting, then run cppcheck
uv run tools/lint.py --fix           # reformat files in place, then run cppcheck
uv run tools/lint.py --format-only   # formatting only
uv run tools/lint.py --lint-only     # cppcheck only
uv run tools/lint.py src/game        # only these files or directories
```

By default the script checks `src/`, `include/` and `libs/`, skipping any that don't exist. In a git checkout it skips files matched by `.gitignore`, so generated headers under `build/` are left alone.

The script exits with status 1 if a file needs formatting or cppcheck reports a problem.

## Style

The style follows C and C++ written at console and PC studios in the early 2000s:

```cpp
namespace game
{
class Actor : public Base
{
public:
	Actor(int id, int flags)
	    : mId(id),
	      mFlags(flags)
	{
	}
	virtual ~Actor();
	int GetId() const { return mId; }

private:
	int mId;
	int mFlags;
	std::vector<std::vector<int> > mGrid;
};
} // namespace game

int Update(int state)
{
	switch (state)
	{
	case 0:
		return 1;
	default:
		break;
	}
	return 0;
}
```

- Braces go on their own line (Allman).
- Indentation is one tab, shown 4 columns wide. Alignment after the indent uses spaces, so code lines up at any tab width.
- Lines wrap at 100 columns.
- `case` labels and namespace contents are not indented.
- Pointers and references attach to the type: `char* name`.
- `Standard: c++03` keeps the space in `> >`, which pre-C++11 compilers need.
- `#include` order is never changed. Decompiled headers often depend on what was included before them.
- Comments are never rewrapped, so address and offset notes stay on their lines.

Change `.clang-format` if your game's code reads better another way, and then run `uv run tools/lint.py --fix` in the same commit.

## Code clang-format must not touch

Wrap code that clang-format would damage in `// clang-format off` and `// clang-format on`.

MWCC `asm` functions and blocks need this. Their instructions are one per line, and clang-format joins them into a single line that no longer assembles. The off comment can sit on the line after the opening brace, which keeps the function header formatted:

```c
asm void DCFlashInvalidate(void)
{
#ifdef __MWERKS__ // clang-format off
	nofralloc
	mfspr r3, HID0
	ori r3, r3, 0x400
	mtspr HID0, r3
	blr
#endif // clang-format on
}
```

The off comment can also go above the function. Comments and directives such as `#pragma unused` may come between the brace and the off comment.

`tools/lint.py` looks for asm bodies that are not wrapped. It reports them as errors, and `--fix` leaves those files unformatted until they are wrapped. GCC-style `asm("...")` statements and asm prototypes need no wrapping.

Hand-aligned data tables are the other common case:

```c
// clang-format off
static const u8 sStageTable[] = {
	0x00, 0x01, 0x02, 0x03,
	0x04, 0x05, 0x06, 0x06,
};
// clang-format on
```

## cppcheck

cppcheck reads the sources without compiling them, so it needs no game files, compiler or `compile_commands.json`. The script runs it with:

- `--std=c89` for `.c` files and `--std=c++03` for C++ files.
- `-D__MWERKS__ -D__PPCGEKKO__`, so it reads the same `#ifdef` branches as the real build. Only that one configuration is checked.
- `-I` for `include/` and each `libs/*/include/`.
- The `warning` and `portability` check groups, plus the errors cppcheck always reports. The `style` group is off: in decompiled code it mostly reports things that have to stay for the code to match.

Results are cached in `build/cppcheck/`, so later runs only recheck changed files.

### Suppressing a report

Decompiled code keeps the original game's bugs, and cppcheck will find some of them. Suppress a report on the line above it, saying why:

```c
// Original bug: reads one past the end. Needed to match.
// cppcheck-suppress arrayIndexOutOfBounds
value = table[count];
```

The ID is the word in brackets at the end of each report.

For a whole check, or for every file under a path, add a line to [`.cppcheck-suppressions`](/.cppcheck-suppressions):

```text
uninitvar:libs/Runtime/*
```

That file already turns off checks that don't fit matching decompilation, with the reason for each. Examples are constructors that leave members uninitialized because the original did, and classes with no copy constructor. Remove a line if your project wants that check.

## Settings

Add a `[tool.lint]` table to `pyproject.toml` to change the defaults. Every key is optional:

```toml
[tool.lint]
# Directories or files to check.
paths = ["src", "include", "libs"]
# Glob patterns to skip, relative to the project root. A directory skips
# everything under it.
exclude = ["libs/dolphin"]
# Include directories for cppcheck. Globs are expanded.
include_dirs = ["include", "libs/*/include"]
# Language standards for cppcheck.
c_std = "c89"
cxx_std = "c++03"
# Defines for cppcheck.
defines = ["__MWERKS__", "__PPCGEKKO__"]
# cppcheck check groups (--enable).
enable = ["warning", "portability"]
# Extra arguments passed to cppcheck.
cppcheck_args = []
```

Use `exclude` for SDK or library code you want to keep exactly as you found it. For the Wii, use `__PPCBROADWAY__` in `defines` in place of `__PPCGEKKO__`.

## Editors

VS Code with the recommended clangd extension formats with `.clang-format`. To format on save, add `"editor.formatOnSave": true` to `.vscode/settings.json`.

Other editors that support [EditorConfig](https://editorconfig.org/) pick up tabs, line endings and final newlines from [`.editorconfig`](/.editorconfig).

clangd and other editor plugins may use a different clang-format version from the one in `uv.lock`, and versions can disagree on small details. Point your editor at `.venv/bin/clang-format` (`.venv\Scripts\clang-format.exe` on Windows), or run `uv run tools/lint.py --fix` before committing.

## Adding the checks to an existing project

1. Copy `.clang-format`, `.cppcheck-suppressions`, `.editorconfig` and `tools/lint.py`, and add `clang-format` and `cppcheck` to the `dev` group in `pyproject.toml`.
2. Run `uv run tools/lint.py --fix` and commit only the reformatting.
3. Add that commit's hash to a `.git-blame-ignore-revs` file, so `git blame` and GitHub's blame view skip it.
4. Run `uv run tools/lint.py --lint-only`. Fix what cppcheck finds, or suppress it as described above. To turn the checks on before everything is fixed, suppress reports by file in `.cppcheck-suppressions` and remove those lines as files are cleaned up.
5. Rebuild and check that every object still matches. Most reformatting leaves the generated code alone, with two exceptions: asm blocks that were not wrapped, and code that uses `__LINE__`. Assert and panic macros often put the line number into the data, so if a wrapped line moves the `ASSERT` below it, that object stops matching. Keep such lines in place with `// clang-format off`.

## Upgrading clang-format

clang-format is pinned to an exact version in `pyproject.toml`, because other versions, minor releases included, can lay out the same code differently. To upgrade:

1. Change the version in `pyproject.toml` and run `uv lock`.
2. Run `uv run tools/lint.py --fix`.
3. Rebuild and check that every object still matches (see `__LINE__` above).
4. Commit the version change and the reformatting together, and add the commit to `.git-blame-ignore-revs`.
