# mm-eu

Matching decompilation of *The Legend of Zelda: Majora's Mask* (Nintendo 64, Europe, revision 1, `NZSP` v1,
SHA-1 `bb4e4757d10727c7584c59c1f2e5f44196e9c293`).

The aim is C that the original compiler (SGI IDO 7.1, and 5.3 for part of libultra) turns into the exact machine code
of the ROM. A function that does not recompile to the same bytes is not accepted.

No assets, ROM data or game assembly are in the repository: you need your own copy of the game to build anything.
Most of the code and the tooling were written with an AI assistant; everything goes through the same byte-for-byte check.

## Progress

<!-- progress:start -->
Matching C verified byte-for-byte against the ROM (refreshed by `make progress`, last update 2026-11-18):

```
boot     ████████████████████████████░░  93.8 %  (394 / 420)
code     █████████████████████████░░░░░  82.3 %  (2933 / 3565)
overlays ██████████████████░░░░░░░░░░░░  59.1 %  (7696 / 13011)
```
<!-- progress:end -->

`boot` and `code` are rebuilt whole and compared with the ROM. Overlays are checked function by function for now.
Details: [PROGRESS.md](docs/PROGRESS.md), plan: [ROADMAP.md](docs/ROADMAP.md).

## Build

Needs Linux or WSL, and your ROM at `baserom/The Legend of Zelda Majora's Mask (Europe).z64`.

```
python3 tools/split/extract.py
make setup
make split
make verify SEG=boot
```

Full instructions: [docs/BUILDING.md](docs/BUILDING.md).

## Layout

```
config/     per-segment configuration, names, hand-written assembly list
docs/       guides
include/    headers
src/        decompiled C, one file per function
tools/      scripts (check, search, split, signatures, ...)
```

`asm/`, `extracted/` and `build/` are generated. Unfinished attempts are in `src/<segment>/wip/` and do not count.

## Docs

[Building](docs/BUILDING.md) · [Contributing](docs/CONTRIBUTING.md) · [Tools](docs/TOOLS.md) · [Compilers](docs/COMPILERS.md) ·
[Boot](docs/BOOT.md) · [Code](docs/CODE.md) · [Overlays](docs/OVERLAYS.md) · [Credits](docs/CREDITS.md)

## License

Tooling and documentation: MIT. The game code in `src/` describes a work that belongs to Nintendo and no right on it is
granted, see [LICENSE](LICENSE). Not affiliated with or endorsed by Nintendo.

Inspired by [zeldaret/mm](https://github.com/zeldaret/mm). Full credits: [docs/CREDITS.md](docs/CREDITS.md).
