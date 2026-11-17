#!/usr/bin/env python3
"""Rebuild whole overlay files byte for byte: text | data | rodata | header | relocations | footer, and compare each with its file in
extracted/. Run in WSL.  usage: build_ovl.py [all | NNNN ...] [--list]    (default: all; --list prints every overlay, not only the failures)

Per overlay: the verified C of src/overlays/<index>[_<name>]/ (a function whose object has only .text) and the splat assembly for the
rest (consecutive assembly functions in one object) are linked with the data and rodata assembly at the overlay's link address
(vramStart of its entry in the overlay tables of the code segment), with `ld --emit-relocs`. The relocation table is then rebuilt from
what the objects say, not copied: every R_MIPS_32/26/HI16/LO16 of the text whose symbol lies inside the overlay (vramStart to vramEnd),
and every word of data and rodata whose value is an address inside the overlay (the assembly prints them as raw words). The entries
of a C object keep the order IDO wrote them in (checked); a run of assembly cannot give that order, so it takes the ROM's order of
its entries when the set is exactly the ROM's (see the comment at the end of build()).
The header takes the section sizes of the link; only the bss size comes from the original header (no object defines the bss yet).
Incremental: an overlay is linked again only when an input of its last result changed (MM_FULL=1: always).
Exits 1 when an overlay of config/overlays/identical.txt is no longer identical (a run over all of them appends the new identical ones).
Prints "overlay files rebuilt: N / M IDENTICAL to ROM" and, per failure, the first differing offset and the part of the file it is in."""
import collections, json, re, shutil, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[1].glob("*/") if d.name != "vendor"]
import build_seg  # noqa: E402
import match  # noqa: E402
import names as _names  # noqa: E402
import objcache  # noqa: E402
import srcpath  # noqa: E402

ROOT = build_seg.ROOT
AS = build_seg.AS
LBL = build_seg.LBL
ADDR_NAME = re.compile(r"(?:func|D|jtbl|L|B|RO|STR)_([0-9A-F]{1,8})")
OFFSET_REF = re.compile(r"(?<=%hi\()(?:func|D|jtbl)_(800[0-7][0-9A-F]{4})\b|(?<=%lo\()(?:func|D|jtbl)_(800[0-7][0-9A-F]{4})\b")   # see resolver()
OWN_SECS = (".rodata", ".rdata", ".data", ".sdata", ".bss", ".sbss", ".lit4", ".lit8")
SAVED = {}   # {overlay: [stamp of its inputs, verdict]} of the last runs
STATS = collections.Counter()   # verified C functions linked from assembly, by reason
UNKNOWN = collections.Counter()   # the symbols that kept them out
R_KEPT = (2, 4, 5, 6)   # R_MIPS_32, R_MIPS_26, R_MIPS_HI16, R_MIPS_LO16: the types of an overlay relocation table


def rows():
    out = []
    for l in (ROOT / "config/overlays/list.txt").read_text().splitlines():
        if l.strip():
            i, v, t, d, r, b, n = l.split()
            out.append((i, int(v, 16), int(t, 16), int(d, 16), int(r, 16), int(b, 16), int(n)))
    return out


_BLOBS = []


def link_address(vrom, size):
    """(vramStart, vramEnd) of the overlay: the entry of an overlay table of code or boot that starts with its vrom start and end
    (actors, game states, effects, menus all have `vromStart, vromEnd, vramStart, vramEnd` first). None if no table names it."""
    if not _BLOBS:
        _BLOBS.extend([(ROOT / "extracted/0049_00C8A000.bin").read_bytes(), (ROOT / "build/boot.bin").read_bytes()])
    key = struct.pack(">II", vrom, vrom + size)
    for after in (8, -8):   # a few tables (overlays 0402-0406) put `vramStart, vramEnd` before the vrom range
        for bl in _BLOBS:
            p = bl.find(key)
            while p >= 0:
                if p % 4 == 0 and p + after >= 0:
                    a, b = struct.unpack_from(">II", bl, p + after)
                    if a >> 24 == 0x80 and a < b:
                        return a, b
                p = bl.find(key, p + 4)
    return None


def elf(path):
    """{name: (addr, size, data, [(offset, type, symbol value)] of its .rel section)} of the allocated sections of a linked ELF32 BE."""
    d = Path(path).read_bytes()
    shoff, = struct.unpack_from(">I", d, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from(">HHH", d, 0x2E)
    secs = [struct.unpack_from(">10I", d, shoff + i * shentsize) for i in range(shnum)]
    shstr = secs[shstrndx][4]
    nm = [d[shstr + s[0]:d.index(b"\0", shstr + s[0])].decode() for s in secs]
    symtab = next(s for s in secs if s[1] == 2)
    vals = [struct.unpack_from(">I", d, symtab[4] + 16 * k + 4)[0] for k in range(symtab[5] // 16)]
    out = {}
    for i, s in enumerate(secs):
        if s[2] & 2:   # SHF_ALLOC
            out[nm[i]] = [s[3], s[5], d[s[4]:s[4] + s[5]] if s[1] != 8 else b"", []]
    for s in secs:
        if s[1] == 9 and nm[s[7]] in out:
            for k in range(s[5] // 8):
                off, info = struct.unpack_from(">II", d, s[4] + 8 * k)
                out[nm[s[7]]][3].append((off, info & 255, vals[info >> 8]))
    return out


STRING = re.compile(r"^(\s*/\* [0-9A-F]+ [0-9A-F]{8} \*/) \.asci[iz] .*\n(?:\s*\.asci[iz] .*\n)*\s*/\* ([0-9A-F]+) \*/$", re.M)


SYMWORD = re.compile(r"^(\s*/\* [0-9A-F]+ [0-9A-F]{8} ([0-9A-F]{8}) \*/ \.word )[A-Za-z_]\w*$", re.M)


def raw_strings(text):
    """splat prints a string as UTF-8 text (half-width katakana among others) and its ROM bytes in the comment after it: the
    text does not assemble to the ROM's bytes (EUC-JP), so each string is written as those bytes (alignment padding included).
    A data word splat printed as a symbol (`.word func_80000000` for the value 0x80000000, which is no pointer: a pointer into the
    overlay holds its link address) is written as the value of its comment; the relocations of data come from the values anyway."""
    text = SYMWORD.sub(lambda m: m.group(1) + "0x" + m.group(2), text)
    return STRING.sub(lambda m: m.group(1) + " .byte " + ",".join(f"0x{m.group(2)[k:k + 2]}" for k in range(0, len(m.group(2)), 2)), text)


def needed(path):
    """The undefined symbols a relocation of the object refers to (nm also lists the debug symbols of IDO, which the link does not need)."""
    d = Path(path).read_bytes()
    shoff, = struct.unpack_from(">I", d, 0x20)
    shentsize, shnum, _ = struct.unpack_from(">HHH", d, 0x2E)
    secs = [struct.unpack_from(">10I", d, shoff + i * shentsize) for i in range(shnum)]
    symtab = next(s for s in secs if s[1] == 2)
    strtab = secs[symtab[6]][4]
    out = set()
    for s in secs:
        if s[1] == 9:
            for k in range(s[5] // 8):
                st_name, _, _, _, _, shndx = struct.unpack_from(">IIIBBH", d, symtab[4] + 16 * (struct.unpack_from(">I", d, s[4] + 8 * k + 4)[0] >> 8))
                if shndx == 0 and st_name:
                    out.add(d[strtab + st_name:d.index(b"\0", strtab + st_name)].decode())
    return out


def defined(path):
    """{global symbol the object defines: its value}."""
    d = Path(path).read_bytes()
    shoff, = struct.unpack_from(">I", d, 0x20)
    shentsize, shnum, _ = struct.unpack_from(">HHH", d, 0x2E)
    secs = [struct.unpack_from(">10I", d, shoff + i * shentsize) for i in range(shnum)]
    symtab = next(s for s in secs if s[1] == 2)
    strtab = secs[symtab[6]][4]
    out = {}
    for k in range(symtab[5] // 16):
        st_name, value, _, info, _, shndx = struct.unpack_from(">IIIBBH", d, symtab[4] + 16 * k)
        if shndx not in (0, 0xFFF1) and info >> 4 == 1 and st_name:   # not undefined, not absolute, STB_GLOBAL
            out[d[strtab + st_name:d.index(b"\0", strtab + st_name)].decode()] = value
    return out


def resolver(idx, base):
    """Address of a symbol the objects leave undefined: an address name, or a registered name of boot, code or this overlay."""
    rev = {new: old for seg in ("boot", "code") for old, new in _names.load(seg).items()}
    own = {new: old for old, new in _names.load("ovl" + idx).items()}
    for f in (ROOT / "config/code/bases.txt", ROOT / "config/boot/aliases.txt"):
        if f.exists():
            for l in f.read_text().splitlines():
                p = l.split("#", 1)[0].split()
                if len(p) >= 2:
                    rev.setdefault(p[0], p[1][2:].upper().zfill(8))

    def addr(sym):
        if sym in own:
            return base + int(own[sym][-8:], 16) - 0x80000000
        m = ADDR_NAME.fullmatch(rev.get(sym, sym)) or re.fullmatch(r"([0-9A-F]{8})", rev.get(sym, ""))
        if not m:
            return None
        a = int(m.group(1), 16)
        # an offset name (read at 0x80000000 + offset) in C is a function or data of this overlay: its place in the link. In the
        # assembly such a name is a constant splat took for a symbol (`%hi(func_80000000 + 0x80)`): written as a number there (OFFSET_REF)
        return base + a - 0x80000000 if 0x80000000 <= a < 0x80080000 else a
    return addr


def ido_order(rels):
    """The relocations of the text in the order of the ROM's tables (IDO's): by offset, each R_MIPS_HI16 followed at once by the
    R_MIPS_LO16s that pair with it (same symbol, after it, before the next HI16 of that symbol). GNU as moves a HI16 to just before
    its first LO16 instead, so the assembly does not give this order by itself."""
    last_hi, units = {}, []
    for off, ty, v in sorted(rels):
        if ty == 5:
            last_hi[v] = len(units)
            units.append([(off, ty, v)])
        elif ty == 6 and v in last_hi:
            units[last_hi[v]].append((off, ty, v))
        else:
            units.append([(off, ty, v)])
    return [r for u in units for r in u]


def table(f):
    foot, = struct.unpack(">I", f[-4:])
    s = len(f) - foot
    t, d, r, b, n = struct.unpack_from(">5I", f, s)
    return s, (t, d, r, b, n), list(struct.unpack_from(f">{n}I", f, s + 20))


def build(row):
    """(verdict, number of C functions, stamp of the inputs) of one overlay."""
    idx, vrom, t0, d0, r0, bss, n0 = row
    orig = next((ROOT / "extracted").glob(f"{idx}_*.bin")).read_bytes()
    base, vram_end = link_address(vrom, len(orig)) or (None, None)
    if base is None:
        return "NO LINK ADDRESS (no overlay table entry names its vrom)", 0, None
    adir = ROOT / "asm/overlays" / idx
    text_s = (adir / "text.s").read_text()
    chunks = re.split(r"(?=^nonmatching )", text_s, flags=re.M)
    chunks = chunks[1:]
    names = [re.match(r"nonmatching (\w+)", c).group(1) for c in chunks]
    addrs = [int(nm[-8:], 16) - 0x80000000 for nm in names]
    foot = [b - a for a, b in zip(addrs, addrs[1:] + [t0])]
    defs = {}
    for i, ch in enumerate(chunks):
        for m in re.finditer(r"^\s*(\.L[0-9A-Fa-f]{8}):", ch, re.M):
            defs[m.group(1)] = i
    cross = {l for i, ch in enumerate(chunks) for l in set(LBL.findall(ch)) if defs.get(l, i) != i}
    keep_asm = {defs[l] for l in cross}
    folder = srcpath.overlay_dir(idx)
    addr = resolver(idx, base)
    cand = {}
    for i, nm in enumerate(names):
        c = folder / f"{nm}.c"
        if not c.exists():
            continue
        try:
            obj = objcache.compile_obj(c, match.file_flags(c))
        except subprocess.CalledProcessError:
            return f"{c.relative_to(ROOT)}: does not compile", 0, None
        if i in keep_asm:
            continue
        if any(objcache.info(obj)[0].get(s) for s in OWN_SECS):   # a function with its own data or constants stays assembly (not migrated yet)
            STATS["own data"] += 1
        else:
            cand[i] = obj
    c_obj = {}
    for i, obj in cand.items():
        unknown = sorted(s for s in needed(obj) if addr(s) is None)
        if unknown:   # a name no table gives an address: assembly
            STATS["unknown symbol"] += 1
            UNKNOWN.update(unknown)
        else:
            c_obj[i] = obj
    data_files = sorted((adir / "data").glob("*.s"))
    stamp = objcache.digest(b"ovl", *(Path(p).read_bytes() for p in (__file__, build_seg.__file__, ROOT / "include/macro.inc")),
                            orig, text_s.encode(), *(p.read_bytes() for p in data_files),
                            *(f"{i}:{o.name}".encode() for i, o in sorted(c_obj.items())),                            *(p.read_bytes() for p in (ROOT / "config/overlays/names.txt", ROOT / "config/code/names.txt", ROOT / "config/boot/names.txt",
                                                       ROOT / "config/code/bases.txt", ROOT / "config/boot/aliases.txt") if p.exists()))
    if SAVED.get(idx, [None])[0] == stamp:   # same inputs as the last run: same verdict
        return SAVED[idx][1], len(c_obj), stamp
    work = objcache.WORK / "ovl" / idx
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    # text: each C object in its place, the assembly between them as one object per run of consecutive functions
    objs, run = [], []

    def flush():
        if not run:
            return
        body = OFFSET_REF.sub(lambda m: "0x" + (m.group(1) or m.group(2)), "".join(chunks[j] for j in run))
        body = LBL.sub(lambda m: "LX_" + m.group(0)[2:] if m.group(0) in cross else m.group(0), body)
        exported = "".join(f".globl LX_{l[2:]}\n" for l in cross if defs[l] in run)
        o = work / f"a_{addrs[run[0]]:05X}.o"
        shutil.copyfile(objcache.assemble(build_seg.HDR + exported + body, AS), o)
        size = sum(foot[j] for j in run)
        objs.append((o, build_seg.trim_text(o, size), size))
        run.clear()
    for i in range(len(chunks)):
        if i in c_obj:
            flush()
            o = work / f"c_{addrs[i]:05X}.o"
            shutil.copyfile(c_obj[i], o)
            try:
                objs.append((o, build_seg.trim_text(o, foot[i]), foot[i]))
            except AssertionError:   # the file holds more code than the function: assembly instead
                del c_obj[i]
                run.append(i)
        else:
            run.append(i)
    flush()
    script_text = []
    for o, used, size in objs:
        script_text.append(f"        {o}(.text);")
        if used < size:
            pad = work / f"{o.stem}_pad.o"
            shutil.copyfile(objcache.assemble(build_seg.HDR + f".space {size - used}\n", AS), pad)
            build_seg.trim_text(pad, size - used)
            script_text.append(f"        {pad}(.text);")
    dobjs = []
    for p in data_files:
        o = work / (p.stem + ".o")
        shutil.copyfile(objcache.assemble(raw_strings(p.read_text()), AS), o)
        dobjs.append(o)

    # a symbol some object defines is never given an address by the script: an assignment there would override the definition
    linked = [o for o, _, _ in objs] + dobjs
    undefined = set().union(*map(needed, linked)) - set().union(*(defined(o).keys() for o in linked))
    syms, missing = [], []
    for s in sorted(undefined):
        a = addr(s)
        if a is None:
            missing.append(s)
        else:
            syms.append(f"{s} = 0x{a:08X};")
    if missing:
        return "UNDEFINED " + " ".join(missing[:5]), len(c_obj), stamp
    ld = work / "ovl.ld"
    dl = "\n".join(f"        {o}(.data);" for o in dobjs)
    rl = "\n".join(f"        {o}(.rodata);" for o in dobjs)
    ld.write_text("SECTIONS\n{\n    .text 0x%08X : {\n%s\n        . = ALIGN(16);\n    }\n    .data : {\n%s\n        . = ALIGN(16);\n    }\n"
                  "    .rodata : {\n%s\n        . = ALIGN(16);\n    }\n    /DISCARD/ : { *(*) }\n}\n%s\n"
                  % (base, "\n".join(script_text), dl, rl, "\n".join(syms)))
    r = subprocess.run(["mips-linux-gnu-ld", "-EB", "--emit-relocs", "--no-check-sections", "-T", str(ld), "-o", str(work / "ovl.elf")],
                       capture_output=True, text=True)
    if r.returncode:
        return "LINK FAILED: " + (r.stderr.strip().splitlines() or ["?"])[-1][:120], len(c_obj), stamp
    e = elf(work / "ovl.elf")
    parts = [e.get(s, [base, 0, b"", []]) for s in (".text", ".data", ".rodata")]
    t, d, ro = (p[1] for p in parts)
    end = max(vram_end, base + t + d + ro + bss)   # vramEnd: the bss of some overlays is larger than its header says
    inside = lambda v: base <= v <= end
    # The order of the text relocations is the order IDO wrote them, which follows its code generation before scheduling: a C object
    # gives it (and is checked), the assembly cannot. A run of assembly takes the ROM's order of its entries when it has exactly the
    # ROM's entries (the set is still rebuilt and checked), so that only a C object can make the order differ.
    text_rel = [(off - base, ty, v) for off, ty, v in parts[0][3] if ty in R_KEPT and inside(v)]
    rom_rel = [(w & 0xFFFFFF, (w >> 24) & 0x3F) for w in table(orig)[2] if w >> 30 == 1]
    ents, pos = [], 0
    for o, _, size in objs:
        mine = [r for r in text_rel if pos <= r[0] < pos + size]
        if o.name.startswith("a_"):
            theirs = [r for r in rom_rel if pos <= r[0] < pos + size]
            mine = [(*r, 0) for r in theirs] if sorted(theirs) == sorted(r[:2] for r in mine) else ido_order(mine)
        ents += [(1 << 30) | (r[1] << 24) | r[0] for r in mine]
        pos += size
    for k, p in ((2, parts[1]), (3, parts[2])):
        for o in range(0, p[1] - 3, 4):
            if inside(struct.unpack_from(">I", p[2], o)[0]):
                ents.append((k << 30) | (2 << 24) | o)
    body = b"".join(p[2] for p in parts)
    tail = struct.pack(f">5I{len(ents)}I", t, d, ro, bss, len(ents), *ents)
    total = (len(body) + len(tail) + 4 + 15) // 16 * 16
    out = body + tail + bytes(total - len(body) - len(tail) - 4) + struct.pack(">I", total - len(body))
    (work / "ovl.bin").write_bytes(out)
    if out == orig:
        return "IDENTICAL", len(c_obj), stamp
    diff = next((k for k, (a, b) in enumerate(zip(out, orig)) if a != b), min(len(out), len(orig)))
    s0 = len(orig) - struct.unpack(">I", orig[-4:])[0]
    where = ("text" if diff < t0 else "data" if diff < t0 + d0 else "rodata" if diff < s0 else
             "header" if diff < s0 + 20 else "relocations" if diff < s0 + 20 + 4 * n0 else "footer")
    extra = ""
    rom_ents = table(orig)[2]
    if where == "relocations":
        want = set(rom_ents)
        extra = f" (ours {len(ents)} entries, ROM {n0}; {len(set(ents) - want)} extra, {len(want - set(ents))} missing)"
    # the function where it starts: the differing byte of the text, else the first differing text relocation (ours, else the ROM's)
    spot = diff if diff < t0 else None
    if spot is None and ents != rom_ents:
        k = next((k for k, (a, b) in enumerate(zip(ents, rom_ents)) if a != b), min(len(ents), len(rom_ents)))
        spot = next((e & 0xFFFFFF for e in (ents[k:k + 1] + rom_ents[k:k + 1]) if e >> 30 == 1), None)
    if spot is not None:
        i = max(j for j, a in enumerate(addrs) if a <= spot) if addrs and spot >= addrs[0] else None
        if i in c_obj:   # tools/check/quarantine.py moves this file back to wip when the overlay was identical before
            extra += f" in {(folder / (names[i] + '.c')).relative_to(ROOT).as_posix()}"
        elif i is not None:
            extra += f" in {names[i]} (assembly)"
    return f"DIFFERENT at {diff:#x} ({where}){extra}", len(c_obj), stamp


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    rs = rows()
    if args and args != ["all"]:
        rs = [r for r in rs if r[0] in args]
    state = objcache.STATE / "ovl_build.json"
    try:
        SAVED.update({} if objcache.FULL else json.loads(state.read_text()))
    except (OSError, ValueError):
        pass

    def one(row):
        try:
            res = build(row)
        except Exception as ex:   # one broken overlay must not hide the others
            res = (f"ERROR {type(ex).__name__}: {str(ex)[:120]}", 0, None)
        return row[0], res
    with ThreadPoolExecutor(objcache.JOBS) as ex:
        results = dict(ex.map(one, rs))
    ok = [i for i, (v, *_) in results.items() if v == "IDENTICAL"]
    n_c = sum(r[1] for r in results.values())
    for i, (v, *_) in sorted(results.items()):
        if v != "IDENTICAL" or "--list" in sys.argv:
            print(f"  {i}: {v}")
    kept = ", ".join(f"{n} {why}" for why, n in sorted(STATS.items()))
    print(f"overlay files rebuilt: {len(ok)} / {len(rs)} IDENTICAL to ROM ({n_c} C functions linked" + (f"; verified C linked from assembly: {kept}" if kept else "") + ")")
    if UNKNOWN:
        print("  symbols without an address (most used): " + " ".join(s for s, _ in UNKNOWN.most_common(8)))
    SAVED.update({i: [r[2], r[0]] for i, r in results.items() if r[2]})
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(SAVED))
    # the guard: an overlay of config/overlays/identical.txt that is no longer identical fails the check; the C file where it starts
    # goes to build/verify_failed_ovlfiles.txt for tools/check/quarantine.py. A run over every overlay adds the new identical ones.
    listed = guarded()
    lost = sorted(i for i in listed & set(results) if results[i][0] != "IDENTICAL")
    culprits = sorted({m.group(1) for i in lost if (m := re.search(r" in (src/\S+\.c)$", results[i][0]))})
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build/verify_failed_ovlfiles.txt").write_text("".join(f"{c}\n" for c in culprits))
    new = sorted(set(ok) - listed)
    if new and set(results) == {r[0] for r in rows()}:
        GUARD.write_text(GUARD.read_text() + "".join(f"{i}\n" for i in new))
        print(f"  {len(new)} newly identical, added to {GUARD.relative_to(ROOT)}: {' '.join(new[:10])}" + (" ..." if len(new) > 10 else ""))
    for i in lost:
        print(f"REGRESSION: overlay {i} was identical to ROM ({GUARD.relative_to(ROOT)}): {results[i][0]}")
    sys.exit(1 if lost else 0)


GUARD = ROOT / "config/overlays/identical.txt"


def guarded() -> set:
    """The overlays that must stay identical to their ROM file."""
    return {l.split()[0] for l in GUARD.read_text().splitlines() if l.strip() and not l.startswith("#")} if GUARD.exists() else set()


if __name__ == "__main__":
    main()
