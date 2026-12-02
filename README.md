# mm-eu

Matching decompilation of Majora's Mask, N64 Europe rev 1 (`NZSP`, SHA-1 `bb4e4757d10727c7584c59c1f2e5f44196e9c293`).
Built with IDO 7.1 / 5.3, every function checked byte for byte against the ROM.

<!-- progress:start -->
Matching C verified byte-for-byte against the ROM (refreshed by `make progress`, last update 2026-11-18):

```
boot     ████████████████████████████░░  93.8 %  (394 / 420)
code     █████████████████████████░░░░░  82.3 %  (2933 / 3565)
overlays ██████████████████░░░░░░░░░░░░  59.1 %  (7696 / 13011)
```
<!-- progress:end -->

No game data in the repo, bring your own ROM. Build steps: [docs/BUILDING.md](docs/BUILDING.md).
Code mostly written with an AI assistant, accepted only when it matches.

Inspired by [zeldaret/mm](https://github.com/zeldaret/mm). Credits: [docs/CREDITS.md](docs/CREDITS.md). License: [LICENSE](LICENSE).
Not affiliated with Nintendo.
