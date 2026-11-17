# Roadmap

Current numbers: [PROGRESS.md](PROGRESS.md) (`make progress`). Verification: `make verify`.

## 1. `boot` segment (in progress)

How to work on it: [BOOT.md](BOOT.md).

- [x] ROM extraction, segment split, lossless reassembly, IDO matching tool, automated search tools.
- [x] Source organised by module (`src/boot/Fault`, `src/boot/libultra/{os,io,gu,libc}`, ...), see `config/boot/layout.txt`.
- [x] The segment rebuilt from the C and the remaining assembly is identical to the ROM (`make check`, run at every commit).
- [ ] Every function that can be written in C is written in C and verified. What is left are the hard cases:
      near misses (register order, stack slot, branch operand order; candidates for the permuter) and large functions
      whose drafts are far from the ROM.
- [ ] Functions that were hand-written assembly in the original or that no C can express (`config/boot/asm_only.txt`
      and the `Handwritten function` marks: `floor`/`ceil`/`round`/`trunc`, `__osSetFpcCsr`/`__osGetFpcCsr`, `bcopy`, ...) stay as assembly and are
      excluded from the C count; the list is final only when the maintainer agrees.
- [ ] Symbol names: official SDK / libc / libm names where the code proves them, evidence-backed project names otherwise
      (`config/boot/names.txt`).
- [ ] Professional signatures for every function: shared headers (`OSThread`, `OSMesgQueue`, hardware registers) instead of
      local placeholder structures, real parameter names, one prototype per function in a header, each kept at `MATCH`
      (rule in [CONTRIBUTING.md](CONTRIBUTING.md#code-style)). Started with `libultra/os`, the Pi, the heap and the string
      functions (`include/sdk/ultra64.h`, `include/sdk/libc.h`); the column "Typed signatures" of [PROGRESS.md](PROGRESS.md) counts them.
- [ ] Data (`.data`, `.rodata`, jump tables, strings) expressed in C with proper types.
- [ ] Segment rebuilt without any assembly other than the original hand-written functions, identical to the ROM.

## 2. `code` segment (in progress)

How to work on it: [CODE.md](CODE.md). About 3,580 functions.

- [x] Extraction, split, matching and verification tools, the wave method with agents, the permuter queue (`make auto`).
- [x] Source organised by original source file (`src/code/<module>/`, `config/code/layout.txt`); the functions of
      source files with no known name are in `src/code/unknown/` unless a single module calls them.
- [x] The segment rebuilt from the C and the remaining assembly is identical to the ROM (`make check`).
- [ ] Every function that can be written in C is written in C and verified. The functions left are larger and harder
      than the first ones: near misses for the permuter, drafts of a different size, and many that differ by register
      allocation or stack layout.
- [ ] Symbol names: functions without evidence keep their address name.
- [ ] Verified drafts that still use raw field offsets (`M2C_FIELD`) are rewritten with real structures once the types
      are known.
- [ ] Professional signatures for every function (same rule as `boot`, counted in "Typed signatures" of
      [PROGRESS.md](PROGRESS.md)). Most `code` functions take `arg0`/`void *` today; this needs the shared structures first
      (`Actor`, `PlayState`, `Camera`, the audio and graphics contexts), so it follows the structure work below.
- [ ] Data, jump tables and strings expressed in C with proper types; the segment rebuilt without assembly other than
      the hand-written functions.

## 3. Overlays

About 600 files of the ROM file table are overlays (actors, scenes, menus): code that the game loads on demand.
Each one is a small relocatable program: `text | data | rodata | header | relocations | footer`.

- [x] Inventory: `tools/split/overlays.py` finds them in `extracted/` and writes `config/overlays/list.txt`
      (file index, start in the virtual ROM, section sizes, relocation count). 616 found, about 3.5 MB of code.
- [x] Disassembly: `tools/split/overlay_split.py` generates one splat configuration per overlay, writes the assembly to
      `asm/overlays/<index>/` and checks that it rebuilds the file: 595 of 616 overlays are byte-identical (13,011
      functions). The other 21 differ in the read-only data (strings, alignment); the overlay build below writes
      those strings and words as their ROM bytes, and none of its remaining failures is of that kind.
- [x] Per-function matching and verification (`make check`), with relocated fields masked, and automatic passes
      (`tools/search/overlay_auto.py`).
- [x] Build: `tools/lib/build_ovl.py` rebuilds every overlay file (text, data, rodata, header, relocation table rebuilt
      from the objects, footer) at its link address with the verified C and the assembly, and compares it byte for byte
      with its file: 613 of 616 IDENTICAL (6,828 C functions linked). Run by `make check`. It found a C function of 0254
      that compared `actionFunc` with the wrong function (the context header is shared with overlay 0256, whose alias
      pointed 0x9C too far for 0254; the file now redefines the alias, as its neighbour `func_80000958.c` does), which the
      per-function check cannot see. The 3 left: 0370 and 0489 (a C function with the ROM's bytes whose relocations IDO
      writes in another order: its source differs from the original), 0056 (splat printed a `lui`/`lh` pair as numbers,
      so the assembly lacks 2 of the 4,346 relocations).
- [x] A regression of the overlay build fails `make check`: `config/overlays/identical.txt` lists the identical overlays,
      and the quarantine of the daily rounds moves the C function where such a regression starts back to wip.
- [ ] Link the C functions that have their own constants or data (835, linked from the assembly for now) and the 33 that
      name a symbol no table gives an address; then the bss size from the objects instead of the header.
- [ ] Relocations: use the relocation table to name the symbols that point into the same overlay (`D_`/`func_`
      with the overlay index); with it splat would also see the pair of 0056.
- [ ] Order of work: the smallest overlays first (they match fastest), then the large ones; one folder per
      overlay under `src/overlays/`.
- [ ] Layout: `src/overlays/<kind>/<name>/` with one folder per overlay and the kinds `actors`, `effects`,
      `fbdemos`, `gamestates` and `kaleido_scope` (the usual layout of decompilation projects of this game). Until an
      overlay has a name its folder is its file index (`src/overlays/0050/`).
- [ ] Professional signatures: the thousands of overlay functions follow a few patterns (actor `Init`/`Update`/`Draw`,
      scene and menu callbacks), so one shared set of headers (`Actor`, `PlayState`, ...) types most of them with a scripted
      rewrite that `make check` still has to confirm function by function. Counted in "Typed signatures" of
      [PROGRESS.md](PROGRESS.md); done after the structures are known.
- [ ] Names: `config/overlays/names.txt` (`<file index> <name>  # <evidence>`), checked like the other name files. A name
      is added only with evidence (the order of the file table, the number of overlays and the relocations of an
      overlay that points to a known function) or from another decompilation project (tag `ref:`).

## 4. Full ROM

Byte-identical recompression of the compressed files and rebuilding of the file table.

## Later: names, layout and readability (after all the C matches)

These are deliberately postponed until every function is written in C and verified: with the whole code base in
hand, how each variable and structure field is used across the game is visible, and the work is easier and more
reliable. Matching comes first.

- [ ] **Remaining function names.** About 750 functions still carry their address name (`func_8009XXXX`). Names are
      added only with evidence (`sdk:`, `ref:` or `inferred:` in `config/*/names.txt`).
- [ ] **Variable names.** No data symbol (`D_XXXXXXXX`) is named yet. They can be aligned with the reference
      research the same way functions were (`tools/research/ref_align.py`), then confirmed from their use in the code.
- [x] `src/boot` and `src/code` are already split into one folder per original source file (`config/<segment>/layout.txt`, boundaries
      inferred from the registered names, so approximate).
- [ ] **Source files named after their function** instead of their address, then merged into one file per module
      (in the original order of the code), checking the boundaries of `config/<segment>/layout.txt`.
- [ ] **Structure types.** Replace the local `typedef struct` with padding (`unk1C`, `pad0`) by shared types in
      `include/`, with named fields.
- [ ] **Signatures for all functions.** Every function gets the real types and parameter names of the shared headers
      (`boot` first, then `code`, then the overlays). It is long work, so it is tracked by the "Typed signatures" column
      of [PROGRESS.md](PROGRESS.md) and done group by group, each one verified.
- [ ] **Drafts to clean up.** Rewrite the verified drafts that still use raw field offsets (`M2C_FIELD`) once the
      structures are known (the count is in [PROGRESS.md](PROGRESS.md)).
- [ ] Data (`.data`, `.rodata`, strings, jump tables) expressed in C with proper types.
