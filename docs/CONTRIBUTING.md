# Contributing

Goal: C code that the original compiler (IDO 7.1) turns into the **exact bytes** of the retail ROM, readable enough
to modify the game. All checks run inside WSL / Linux (`make setup` first, see [BUILDING.md](BUILDING.md)).

The ROM is the European release, revision 1 (`NZSP`), SHA-1 `bb4e4757d10727c7584c59c1f2e5f44196e9c293`.

## Adding or fixing a function

1. Look at the original: `tools/mm asm boot func_XXXXXXXX`. `tools/mm m2c boot func_XXXXXXXX` gives a first draft;
   it is frequently wrong (argument order, types), so read the assembly.
2. Write `src/boot/func_XXXXXXXX.c` (same flat form for `code`; `python3 tools/layout/srcsort.py`,
   which `tools/search/wave_finish.sh` runs, then files it into its source-file folder from `config/<segment>/layout.txt`). The optional first line `// FLAGS: ...` sets the compiler flags when the
   default (`-O2 -g3 -mips2`) is not what the function was built with.
3. `tools/mm match boot func_XXXXXXXX src/boot/func_XXXXXXXX.c` must print `MATCH`. `tools/mm diff ...` shows the
   original and the compiled instructions side by side. Unfinished attempts go to `src/boot/wip/`.
   On Linux, without the Windows wrapper, run the underlying tools directly (after `. ~/mm-venv/bin/activate`):
   `awk '/^glabel FN$/{p=1} p{print} /^endlabel FN$/{exit}' asm/boot/text.s` (assembly),
   `python3 tools/vendor/m2c/m2c.py -t mips-ido-c -f FN asm/boot/text.s` (draft),
   `python3 tools/lib/match.py boot FN src/boot/FN.c` and `python3 tools/research/disasm_diff.py boot FN src/boot/FN.c`.
4. Call functions that have a name in `config/boot/names.txt` by that name, and every other function by its `func_`
   address name; never invent a name. `make names SEG=boot` rewrites the sources with the registered names, and
   `tools/lib/match.py` ignores `jal` targets, so a wrong callee is only caught by step 5.
5. `make check` must pass before any commit. It runs `make verify` for `boot` and for `code` (every C function equals
   the ROM bytes, and the segment rebuilt from the C plus the remaining assembly is byte-identical to the ROM), checks
   the overlays function by function, then the source style rules of `tools/check/check_style.sh`. While working on one segment, `make verify SEG=boot` or
   `SEG=code` alone is enough; compiled objects are cached, so only the files you changed are compiled again.

Compiler: IDO 7.1 by default. A function that only differs by the scratch register of struct copies (`$at` in the ROM,
`t`-registers in ours), or that no source form can match with 7.1, may have been built with IDO 5.3: add
`// COMPILER: ido53` in the first three lines (after the `// FLAGS:` line) and run `tools/lib/match.py` again. See
[COMPILERS.md](COMPILERS.md). Do not use 5.3 just to get a match: it must match as plain, natural C.

Techniques that make the compiler produce the original code are collected in `tools/agents/AGENT_BRIEF.md`. For register
allocation and stack layout problems, use the automated tools: `tools/search/permute_list.py` (decomp-permuter) and
`tools/search/flag_sweep.py` (compiler flag combinations).

## Symbol names (`config/<segment>/names.txt`)

One line per renamed symbol: `old_name new_name   # sdk|inferred: evidence`.

* `sdk:` the function is a known N64 SDK / libc / libm routine and the code proves it (structure, constants, hardware
  registers). Use the official name (`osCreateMesgQueue`, `__osDisableInt`, `sinf`).
* `inferred:` a project name chosen from the behaviour (`Module_Verb`, e.g. `Arena_Free`). State the evidence. Never
  present a guess as an SDK name.
* A wrong name is worse than the address name. When unsure, keep `func_XXXXXXXX` and describe the behaviour in a
  comment.

`tools/lib/names.py` and `tools/lib/build_seg.py` apply the names to the C, the assembly, the data and the link. File names keep
the address.

## Code style

* Use the types of `include/types.h` (`s32`, `u32`, `f32`, ...). No inline assembly and no `#pragma intrinsic`, except
  the documented `sqrtf` idiom.
* Anything that exists only to make the compiler match (padding locals, `volatile`, an unusual declaration order, an
  alias symbol from `config/<segment>/aliases.txt`) gets a one-line comment saying why.
* Structures keep their exact offsets. Name the fields you understand; keep `unkXX` / `padXX` for the others.
* A type used by more than one function lives in a header of `include/` (`sdk/ultra64.h`: threads, message queues, timers, the
  Pi, `libc.h`: the heap and the string functions), never as a local copy in each source file. A signature uses those types
  and real parameter names (`OSMesgQueue *mq`, not `s32 arg0`); a pointer is not declared `s32`, and a function whose callee
  returns a value does not return `void`. Add the prototype to the header and delete it from the sources. Function and data
  names without proof stay `func_XXXXXXXX` / `D_XXXXXXXX` in the header. Constants and hardware registers are macros of the
  header, not literals. The "Typed signatures" column of [PROGRESS.md](PROGRESS.md) counts the functions that follow this rule.
  Rewriting a signature must keep `tools/mm match` at `MATCH`: when it no longer does, the previous
  form was compensating for a wrong type, so look at the difference before going back.
* `config/code/bases.txt` is not debt: it names the start of an array that imported code reaches with an offset, and the symbols the compiler calls itself, so that the link finds them (written by `tools/search/ref_import.py`).
* `config/<segment>/aliases.txt` (an extra symbol at a known address, only to steer IDO) is technical debt: each entry
  has a comment saying why and is removed once the real expression is found.
* Keep generated and ROM-derived content out of git (`baserom/`, `extracted/`, `asm/`, `decomp/`, `build/`).

## Legal

This project is built only from the analysis of a legally owned copy of the game. Do not contribute material derived
from leaked source code (Nintendo 64 SDK, libultra, or any game sharing significant code with this one).

## Overlays

Overlays (actors, scenes, menus) are worked on function by function; the steps are in [OVERLAYS.md](OVERLAYS.md). The
overlay build does not exist yet, so a function is only checked on its own, with relocated fields masked: the
relocation-aware builder and its verification are the most useful contribution. The rules of the other segments apply
unchanged: English only, no inline
assembly.

## Per segment

[BOOT.md](BOOT.md), [CODE.md](CODE.md) and [OVERLAYS.md](OVERLAYS.md) explain each segment: where the sources are, the
commands to write and check a function, and what stays assembly.

## Faster checks on Windows

When the repository is on the Windows disk (`/mnt/c/...` in WSL), every file access goes through a slow layer and
`make check` takes several times longer than on the native Linux disk. `make fastcheck` (`tools/check/fastcheck.sh`) mirrors
what the checks read to `~/.cache/mm-eu-work` (only changed files are copied) and runs `make check` there; nothing is
copied back. On a native checkout it simply runs `make check`. The checks only look again at what changed since the last green
run (see docs/TOOLS.md); `MM_FULL=1 make fastcheck` checks everything again, and `make selfcheck` proves both agree. The object
cache is shared by all checkouts and capped (`MM_CACHE_MAX`, 8 GB by default): do not set a private `MM_CACHE`.
Push with `make push` (`tools/check/push.sh`): selftest and fastcheck, then `git push origin HEAD:main`, and nothing is pushed if either fails.
Heavy commands refuse to start with under 15 GB free on the drive (`MM_MIN_FREE_GB`). `tools/check/check_style.py` keeps a cache of the files it has
already checked (`build/style_cache.json`), and the permuter tools run at the lowest priority so that the checks keep
the processor.

## Comments in the sources

- English, one line, factual. No first person, no jokes, and nothing about how the code was found (no attempts, agents or tools).
- Anything that exists only to make the output match the ROM gets a one-line comment saying so and why, for example
  `// matching: keeps the ROM store order` or `// matching: unused, pads the frame to the ROM size`.
- Describe what is known. A guess is written as one (`likely`, `not confirmed`), and a name that is not proven is not used.
- Remove a comment that has become false (for example a note about a difference once the function matches).

## Where a file goes: module folder, `unknown/` or `wip/`

| Folder | Content | Matches the ROM | Counted in the progress | Tracked by git |
|---|---|---|---|---|
| `src/<segment>/<Module>/` | a verified function whose original source file is known (`Camera/`, `Actor/`, `libultra/os/`, ...) | yes | yes | yes |
| `src/<segment>/unknown/` | a verified function whose original source file is not known yet | yes | yes | yes |
| `src/<segment>/wip/` | an unfinished attempt (a draft that still differs from the ROM) | no | no | yes |

- `unknown/` is about the **organisation**, not the quality: its functions are finished. A function moves from `unknown/` to a
  module folder when its module is known (`tools/layout/layout_callers.py` does it when a single module calls it, and the
  table `config/<segment>/layout.txt` is updated for the others).
- `wip/` is about the **state of the work**: a function leaves it, flat into `src/<segment>/`, when it matches, and
  `tools/layout/srcsort.py` then files it into its module folder or `unknown/`.
- Overlays have no `unknown/`: each overlay is its own source file, so its verified functions are in
  `src/overlays/<file index>[_<name>]/` and its unfinished attempts in `src/overlays/<file index>/wip/`.

## Where the code comes from

Whatever its source, a function is accepted only if it recompiles to the exact bytes of this ROM (`make check`). The projects
this one draws inspiration from are listed in the credits of the README, which is where they are named: the sources carry no web
address and no project name (`tools/check/check_style.sh` checks it).

Functions of `code` that the reference compiles to the bytes of this ROM are imported by `tools/search/ref_import.py` with the headers of `include/mm/`. They keep the code of the reference (macros included) and are checked like any other function; the unfinished attempts of the permuter and of the agents stay in `wip/`.
