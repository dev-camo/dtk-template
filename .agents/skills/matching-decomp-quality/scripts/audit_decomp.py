#!/usr/bin/env python3
"""Static quality auditor for byte-matching C/C++ decompilation code.

Scans source files or directories for high-signal decompilation anti-patterns
(raw byte-offset casts, raw vtable dispatch, synthetic offset-view or pad shims,
function-island namespaces, duplicate struct/class definitions, decompiler
residue, pragma/asm hacks, and 32-bit pointer truncation).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
from typing import Any

HEADER_EXTS = {".h", ".hh", ".hpp", ".hxx"}
SOURCE_EXTS = {".c", ".cc", ".cpp", ".cxx"}
EXTENSIONS = HEADER_EXTS | SOURCE_EXTS

# GCC symbol-alias syntax like `extern int foo __asm__("bar");` is a linker
# naming directive, not an inline assembly block.
GCC_ASM_LABEL_RE = re.compile(r'__asm__\s*\(\s*"[^"]*"\s*\)\s*(?:;|=)')

# Rules split into high severity (almost always anti-patterns in game code)
# and medium severity (legitimate in narrow cases, worth reviewing in diffs).
RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "raw_byte_offset_cast",
        "high",
        re.compile(
            r"\*\s*\([^)]+\*\)\s*\(\s*\(\s*"
            r"(?:const\s+)?(?:char|u8|s8|unsigned\s+char|signed\s+char|BYTE|uint8_t|int8_t)\s*\*\s*\)"
            r"\s*[^;)\n]+\+\s*(?:0x[0-9A-Fa-f]+|\d+)\b"
        ),
        "Use typed struct/class members in a shared header instead of raw byte-offset casts.",
    ),
    (
        "raw_ptr_plus_hex_offset",
        "high",
        re.compile(
            r"\(\s*(?:const\s+)?(?:char|u8|s8|unsigned\s+char|BYTE|uint8_t|int8_t)\s*\*\s*\)"
            r"\s*[^;)\n]+\+\s*0x[0-9A-Fa-f]+"
        ),
        "Replace raw pointer + hex offset arithmetic with typed struct fields or sub-structs.",
    ),
    (
        "raw_vtable_dispatch",
        "high",
        re.compile(
            r"\(\s*\*\s*\(\s*\(\s*(?:void|int|DWORD|uint32_t|uintptr_t)\s*\*\*\s*\)"
        ),
        "Declare real virtual methods on the class instead of raw vtable slot indexing.",
    ),
    (
        "synthetic_offset_or_hack_shim",
        "high",
        re.compile(
            r"\b(?:struct|class)\s+(?:[A-Za-z_]\w*Offset[0-9A-Fa-f]+View|Hack\b|VBase[0-9A-Fa-f]+)\b"
            r"|:\s*(?:public\s+)?Pad<\s*\d+\s*>"
        ),
        "Avoid synthetic offset-view or fake vtable-pad shims; reconstruct the real class layout.",
    ),
    (
        "function_island_namespace",
        "high",
        re.compile(r"^\s*namespace\s+(?:fn|fnv|func|sub)_[0-9A-Fa-f]{5,}\b"),
        "Avoid per-function isolated namespaces with shadow types; define real classes once in shared headers.",
    ),
    (
        "decompiler_residue",
        "high",
        re.compile(
            r"\b(?:temp_[a-z]\d+|var_[a-z]\d+|phi_[a-z]\d+|SLOBYTE|SHIBYTE|LODWORD|HIDWORD|BYTE1|BYTE2|WORD1)\b"
            r"|\bgoto\s+block_\d+\s*;"
        ),
        "Strip decompiler temporary names, block_N labels, and Hex-Rays macros during the cleanup pass.",
    ),
    (
        "pragma_optimize_or_inline_hack",
        "high",
        re.compile(r"^\s*#\s*pragma\s+(?:optimize|dont_inline)\b"),
        "Avoid #pragma optimize/dont_inline hacks on normal code; fix types, control flow, or build flags instead.",
    ),
    (
        "pragma_pack",
        "medium",
        re.compile(r"^\s*#\s*pragma\s+pack\b"),
        "Verify #pragma pack reflects a genuine packed wire/file/ABI format rather than hiding wrong field types.",
    ),
    (
        "inline_asm",
        "medium",
        re.compile(r"\b(?:__asm\b|_asm\b|__asm__\b|__declspec\s*\(\s*naked\s*\))"),
        "Verify inline assembly is genuinely required (e.g. hardware/SDK code) and not a fake match.",
    ),
    (
        "pointer_to_u32_cast",
        "medium",
        re.compile(
            r"\breinterpret_cast\s*<\s*(?:unsigned\s+int|int|u32|s32|uint32_t|int32_t|DWORD)\s*>"
        ),
        "Casting a pointer to a 32-bit integer breaks 64-bit portability; use uintptr_t or typed pointers.",
    ),
    (
        "volatile_pointer_cast",
        "medium",
        re.compile(r"\(\s*\*\s*\(\s*[A-Za-z_]\w*\s*\*\s*volatile\s*\*\)"),
        "Check whether this volatile cast is genuine MMIO/concurrency or a fake-match load hack.",
    ),
    (
        "goto_statement",
        "medium",
        re.compile(r"\bgoto\s+[A-Za-z_]\w*\s*;"),
        "Check if structured control flow or an inlined bool helper eliminates this goto.",
    ),
]

# Anchor to column 0 to avoid false positives on identically named nested
# structs/classes (e.g. `struct Node {` inside two unrelated outer classes).
STRUCT_DEF_RE = re.compile(r"^(?:struct|class)\s+([A-Za-z_]\w*)\s*(?::[^{;]+)?\{")
NAMESPACE_OPEN_RE = re.compile(r"^\s*namespace\s+([A-Za-z_]\w*)\s*\{")
PP_IF_RE = re.compile(r"^\s*#\s*(?:if|ifdef|ifndef)\b")
PP_ELSE_RE = re.compile(r"^\s*#\s*(?:else|elif)\b")
PP_ENDIF_RE = re.compile(r"^\s*#\s*endif\b")


def collect_files(paths: list[Path], excludes: list[str]) -> list[Path]:
    found: set[Path] = set()
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"Path does not exist: {p}")
        if p.is_file():
            if p.suffix in EXTENSIONS:
                found.add(p.resolve())
            continue
        for item in p.rglob("*"):
            if not item.is_file() or item.suffix not in EXTENSIONS:
                continue
            if ".git" in item.parts:
                continue
            posix = item.as_posix()
            if any(ex in posix for ex in excludes):
                continue
            found.add(item.resolve())
    return sorted(found)


def audit_paths(
    paths: list[Path],
    excludes: list[str],
    max_samples: int,
) -> dict[str, Any]:
    files = collect_files(paths, excludes)
    counts: dict[str, int] = {name: 0 for name, _, _, _ in RULES}
    samples: dict[str, list[str]] = {name: [] for name, _, _, _ in RULES}

    # Track duplicate type definitions in headers (qualified by namespace and
    # deduplicated across mutually exclusive #if/#else branches in one file)
    # and same-file duplicate definitions in .c/.cpp.
    header_struct_defs: Counter[str] = Counter()
    header_struct_locs: dict[str, list[str]] = defaultdict(list)
    same_file_dupes: list[str] = []

    base = Path.cwd().resolve()
    for f in files:
        try:
            rel = f.relative_to(base).as_posix()
        except ValueError:
            rel = f.as_posix()
        text = f.read_text(encoding="utf-8", errors="ignore")
        # Track (qualified_type, pp_branch_key) to avoid flagging #if/#else
        # mutually exclusive definitions of the same type in one file.
        local_defs: Counter[tuple[str, tuple[int, ...]]] = Counter()
        local_locs: dict[tuple[str, tuple[int, ...]], list[int]] = defaultdict(list)
        file_header_types: set[str] = set()

        brace_depth = 0
        ns_stack: list[tuple[str, int]] = []
        pp_stack: list[int] = []

        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue

            if PP_IF_RE.match(line):
                pp_stack.append(0)
            elif PP_ELSE_RE.match(line) and pp_stack:
                pp_stack[-1] += 1
            elif PP_ENDIF_RE.match(line) and pp_stack:
                pp_stack.pop()

            ns_match = NAMESPACE_OPEN_RE.match(line)
            if ns_match:
                ns_stack.append((ns_match.group(1), brace_depth + 1))

            for name, _, pat, _ in RULES:
                if name == "inline_asm" and GCC_ASM_LABEL_RE.search(line):
                    continue
                if pat.search(line):
                    counts[name] += 1
                    if len(samples[name]) < max_samples:
                        samples[name].append(f"{rel}:{lineno}: {stripped[:120]}")

            m = STRUCT_DEF_RE.match(line)
            if m:
                type_name = m.group(1)
                qual_name = (
                    "::".join(n for n, _ in ns_stack) + "::" + type_name
                    if ns_stack
                    else type_name
                )
                branch_key = tuple(pp_stack)
                local_defs[(qual_name, branch_key)] += 1
                local_locs[(qual_name, branch_key)].append(lineno)
                if f.suffix in HEADER_EXTS and qual_name not in file_header_types:
                    file_header_types.add(qual_name)
                    header_struct_defs[qual_name] += 1
                    if len(header_struct_locs[qual_name]) < 3:
                        header_struct_locs[qual_name].append(f"{rel}:{lineno}")

            brace_depth += line.count("{") - line.count("}")
            if brace_depth < 0:
                brace_depth = 0
            while ns_stack and brace_depth < ns_stack[-1][1]:
                ns_stack.pop()

        for (qual_name, branch_key), c in local_defs.items():
            if c > 1:
                lines_str = ", ".join(
                    str(n) for n in local_locs[(qual_name, branch_key)][:3]
                )
                same_file_dupes.append(f"{qual_name} (defined {c}x in {rel}:{lines_str})")

    dup_header_types = [
        f"{t} (defined {c}x across headers, e.g. {', '.join(header_struct_locs[t])})"
        for t, c in header_struct_defs.most_common(max_samples)
        if c > 1
    ]
    dup_header_total = sum(1 for _, c in header_struct_defs.items() if c > 1)
    dup_total = dup_header_total + len(same_file_dupes)
    dup_samples = (dup_header_types + same_file_dupes)[:max_samples]

    high_total = sum(counts[name] for name, sev, _, _ in RULES if sev == "high")
    high_total += dup_total
    medium_total = sum(counts[name] for name, sev, _, _ in RULES if sev == "medium")

    findings = []
    for name, sev, _, msg in RULES:
        if counts[name] > 0:
            findings.append(
                {
                    "rule": name,
                    "severity": sev,
                    "count": counts[name],
                    "advice": msg,
                    "samples": samples[name],
                }
            )
    if dup_total > 0:
        findings.append(
            {
                "rule": "duplicate_struct_or_class_definitions",
                "severity": "high",
                "count": dup_total,
                "advice": "Define each struct/class once in a shared header and forward-declare elsewhere.",
                "samples": dup_samples,
            }
        )

    return {
        "files_scanned": len(files),
        "high_severity_total": high_total,
        "medium_severity_total": medium_total,
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="audit_decomp.py",
        description="Audit C/C++ matching decompilation files for common anti-patterns.",
        epilog=(
            "Exit codes:\n"
            "  0  No high-severity findings\n"
            "  1  One or more high-severity findings detected\n"
            "  2  Invalid arguments or missing path"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="C/C++ source files or directories to audit",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Substring path filter to exclude (repeatable, e.g. --exclude third_party)",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=5,
        help="Maximum sample locations to display per rule (default: 5)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON report to stdout",
    )
    args = parser.parse_args()

    try:
        report = audit_paths(args.paths, args.exclude, max(1, args.max_samples))
    except (FileNotFoundError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Scanned {report['files_scanned']} file(s): "
            f"{report['high_severity_total']} high-severity, "
            f"{report['medium_severity_total']} medium-severity finding(s)."
        )
        for item in report["findings"]:
            print(f"\n[{item['severity'].upper()}] {item['rule']} ({item['count']})")
            print(f"  Advice: {item['advice']}")
            for s in item["samples"]:
                print(f"  - {s}")

    return 1 if report["high_severity_total"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
