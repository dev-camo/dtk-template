# C++ Matching Decompilation Guide

Load this reference when decompiling or reviewing C++ binaries (such as GameCube/Wii MWCC, PS2/PS3/Switch GCC/Clang, or Windows/Xbox MSVC targets).

## 1. Class Layout, Inheritance, and Vtables

- **Single canonical class header**: Define each class once in its own header with explicit hex offset comments (`/* 0x28 */`) on members and ABI-scoped `CHECK_SIZEOF` / `CHECK_OFFSETOF` assertions.
- **Let C++ emit vtables naturally**: Match vtable layouts by declaring `virtual` methods in the exact base-to-derived order. Never construct manual function-pointer tables, raw `(*((int **)obj))[N]` calls, or throwaway `struct Hack : Pad<N>` shims.
- **Preserve access and constness where evidence supports it**: Avoid sprinkling `const_cast` or `reinterpret_cast` around member calls just because a helper's parameter was hastily typed as non-`const` or `void *`.

## 2. Constructors, Destructors, and Special Members

LLMs frequently fake-match C++ object lifecycles by explicitly calling `Base::~Base()`, manually zeroing vtable pointers, or writing placement-new hacks.

- **Use member initializer lists**: Compilers emit base and member construction in declaration order; putting assignments inside the constructor body changes codegen and generates redundant default constructions.
- **Let destructors chain automatically**: A derived destructor automatically invokes member destructors in reverse declaration order followed by the base destructor. If the disassembly shows base teardown, model the real inheritance relationship instead of manual calls.
- **Check compiler-generated special members**: Small classes often have implicitly generated default constructors, copy constructors, copy assignment operators, or trivial destructors. Adding an explicit empty definition can change whether the compiler inlines or emits a weak out-of-line symbol.

## 3. RTTI, Anonymous Namespaces, and Source Provenance

- **Mirror RTTI and debug strings**: RTTI names like `@unnamed@ScatteringWeapon_cpp@::Impl` prove both the original filename (`ScatteringWeapon.cpp`) and that `Impl` lived in an anonymous `namespace { ... }`.
- **Keep provenance explicit in comments**: Separate names proven by RTTI, PDBs, linker maps, or assert strings from names inferred from behavior (for example, `/* Member and method names are inferred from the code. */`). Tag raw binary addresses with the specific region/revision (such as `USA (GUPE8P) 0x8022235C`) so multi-region builds stay unambiguous.

## 4. Inlining, Deferred Inlining, and Weak Symbols

Historical C++ compilers (especially MWCC and older MSVC/GCC) are sensitive to inline boundaries and translation-unit emission order:

- **Deferred inlining and reverse emission**: Some compilers (such as MWCC with deferred inlining) emit functions in reverse definition order or alter inline decisions based on whether a method is defined in-class vs. out-of-line.
- **Scoped compiler pragmas vs. pragma abuse**: If a verified compiler quirk genuinely forces a pragma (for example, `#pragma auto_inline on` / `#pragma auto_inline reset` around a specific destructor or `boost::checked_delete` instantiation), keep the scope as narrow as possible and document *why* in a `Matching workaround:` comment. Never use blanket `#pragma optimize("", off)` or `#pragma pack(push, 1)` to hide bad types or broken control flow.
- **Smart pointers and standard libraries**: Recognize STL, Boost (such as `boost::shared_ptr`, `boost::function`, `boost::bind`), and engine refcount templates (`RCPtr`, `NiPointer`). Reconstruct or adapt authentic library headers rather than expanding refcount manipulation into raw pointer math at every call site.

## 5. Static Initializers, Rodata Pooling, and Dead-Stripped Code

- **`.ctors` / dynamic startup initializers**: Floating-point constants or globals initialized via `.ctors` may require a small, clearly documented workaround until the exact original initializer expression is recovered. Label it `Matching workaround:` and note that it should be revisited once the original mechanism is identified.
- **Dead-stripped functions holding `.rodata` / `.sdata` / RTTI**: Linkers sometimes strip an unused function while leaving its string literals, float constants, or RTTI referenced in the object layout. Keep any required stand-in clearly separated and commented as a `Matching workaround: stand-in for stripped ...` rather than polluting live gameplay functions.
- **Prefer honest `Not matching:` over fake matches**: If two float registers or non-volatile registers are swapped because of a subtle inline or scheduling difference, document the exact mismatch cleanly (`Not matching: two float registers are swapped...`) instead of contorting the C++ into an unreadable fake match.
