# Building

On Windows, install [WSL](https://learn.microsoft.com/windows/wsl/install) with Ubuntu and run everything below inside it
(outside WSL only the `tools/mm` wrapper is used; it needs a bash such as Git Bash).

1. Install the dependencies:

   ```
   sudo apt update
   sudo apt install git build-essential binutils-mips-linux-gnu curl rsync python3 python3-pip python3-venv
   ```

2. Clone the repository and enter it.

3. Put your ROM at `baserom/The Legend of Zelda Majora's Mask (Europe).z64` (big-endian `.z64`).

4. Extract the files and set up the toolchain:

   ```
   python3 tools/split/extract.py
   make setup
   ```

   `make setup` downloads the compilers, `m2c`, `asm-differ`, `decomp-permuter` and `splat` (see
   [COMPILERS.md](COMPILERS.md)).

5. Split the code and check that it matches:

   ```
   make split
   make verify SEG=boot
   ```

   `make split` also disassembles the 616 overlays, which takes a while. `make verify` should report that every C
   function matches and that the rebuilt segment is identical to the ROM.

`make check` runs the full verification before a commit (`make fastcheck` is quicker under WSL). The scripts in `tools/`
are described in [TOOLS.md](TOOLS.md).
