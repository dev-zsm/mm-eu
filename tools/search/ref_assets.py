#!/usr/bin/env python3
"""Headers of the assets (display lists, skeletons, animations, textures, limb enums) of the objects, from the XML files that the reference
decompilation uses to extract them. Run in WSL (or anywhere: no compiler is used).
usage: ref_assets.py            write include/generated/assets/<file>.h for every XML file of build/ref/mm/assets/xml (objects, misc, interface,
                                archives, overlays; the scenes are not read), make the stand-ins of the reference's generated
                                headers include them, and drop from the stand-in list (assets/_syms.h) the names they now declare
A header line is `extern <type> <name>[]; /* 0x06004A60 */`: the type of the symbol (what the generated headers of the reference say) and
its segmented address, the segment of the file and the offset of the XML. The offset is the reference's: it is only a claim. ref_import.py
looks the name up here (`all_declared`) and keeps a function only when the code of the ROM reaches that very address."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "build" / "ref" / "mm"
XML = REF / "assets" / "xml"
OUT = ROOT / "include" / "generated" / "assets"
DIRS = ("objects", "misc", "interface", "archives", "overlays")   # the scenes hold no asset of an actor, code and boot define their own
TEXTURE_TYPE = "u64"   # what the generated headers of the reference say for every texture and palette
LIMB_TYPES = {"Standard": "StandardLimb", "LOD": "LodLimb", "Skin": "SkinLimb", "Curve": "SkelCurveLimb", "Legacy": "StandardLimb"}
SKELETON_TYPES = {"Flex": "FlexSkeletonHeader", "Normal": "SkeletonHeader", "Curve": "CurveSkeletonHeader"}
NEEDED = ("ultra64.h", "z64animation.h", "z64math.h", "z64collision_check.h", "z64curve.h")   # the types the declarations use, when the tree has the header


def number(s):
    return int(s, 16) if s.lower().startswith("0x") else int(s)


def declaration(e):
    """(C declaration without the `extern`, offset) of one XML element, or None when the header of the reference has nothing for it."""
    t, n, off = e.tag, e.get("Name"), e.get("Offset")
    if not n or off is None:
        return None
    off = number(off)
    if t == "Texture":
        return f"{TEXTURE_TYPE} {n}[]", off
    if t == "DList":
        return f"Gfx {n}[]", off
    if t == "Array":
        child = next(iter(e), None)
        elem = {"Vtx": "Vtx", "Vector": {"s16": "Vec3s", "f32": "Vec3f"}.get((child.get("Type") if child is not None else ""), "u8")}.get(child.tag if child is not None else "", "u8")
        return f"{elem} {n}[{e.get('Count')}]" if e.get("Count") else f"{elem} {n}[]", off
    if t == "Animation":
        return f"AnimationHeader {n}", off
    if t == "PlayerAnimation":
        return f"PlayerAnimationHeader {n}", off
    if t == "PlayerAnimationData":
        return f"s16 {n}[]", off
    if t == "Skeleton":
        return f"{SKELETON_TYPES.get(e.get('Type'), 'SkeletonHeader')} {n}", off
    if t == "Limb":
        return f"{LIMB_TYPES.get(e.get('LimbType') or e.get('Type'), 'StandardLimb')} {n}", off
    if t == "Collision":
        return f"CollisionHeader {n}", off
    if t == "TextureAnimation":
        return f"AnimatedMaterial {n}[]", off
    if t == "Cutscene":
        return f"CutsceneData {n}[]", off
    if t == "Mtx":
        return f"Mtx {n}", off
    if t == "Blob":
        return f"u8 {n}[]", off
    if t == "KeyFrameSkel":
        return f"KeyFrameSkeleton {n}", off
    if t == "KeyFrameAnimation":
        return f"KeyFrameAnimation {n}", off
    if t == "CurveAnimation":
        return f"CurveAnimationHeader {n}", off
    if t == "LimbTable":
        return f"void* {n}[{e.get('Count')}]", off
    return None   # Scene, Room, ExternalFile ...


def limb_enums(entries):
    """`typedef enum X { X_NONE, ..., X_MAX } X;` for every skeleton: the limbs whose EnumName starts with the prefix of its LimbMax, numbered by
    the number that ends their name when they all have one (OBJECT_AH_LIMB_0A), else by their order in the file. A guess for the second case:
    the byte check of the function that uses the constant has the last word."""
    out = []
    for sk in (e for e in entries if e.tag == "Skeleton" and e.get("LimbMax") and e.get("EnumName")):
        prefix = sk.get("LimbMax")[:-3]   # OBJECT_AH_LIMB_MAX -> OBJECT_AH_LIMB_
        limbs = sorted((number(e.get("Offset")), e.get("EnumName")) for e in entries if e.tag == "Limb" and (e.get("EnumName") or "").startswith(prefix))
        suffix = [re.fullmatch(r"[0-9A-F]+", n[len(prefix):]) for _, n in limbs]
        values = [int(m.group(0), 16) for m in suffix] if limbs and all(suffix) else [i + 1 for i in range(len(limbs))]
        if len(set(values)) != len(values):
            continue
        rows = [(sk.get("LimbNone"), 0)] + [(n, v) for (_, n), v in zip(limbs, values)] + [(sk.get("LimbMax"), max(values, default=0) + 1)]
        out.append(f"typedef enum {sk.get('EnumName')} {{\n" + "".join(f"    {n} = {v},\n" for n, v in rows) + f"}} {sk.get('EnumName')};")
    return out


def header(stem, files):
    """The header text of one XML file: `files` is [(segment or None, [elements])]."""
    guard = "GENERATED_ASSETS_" + re.sub(r"\W", "_", stem).upper() + "_H"
    out = ["/* Generated by tools/search/ref_assets.py: the assets of one file, as the reference's extraction describes them. */",
           f"#ifndef {guard}", f"#define {guard}", ""] + [f'#include "{h}"' for h in NEEDED] + [""]
    seen = set()
    for seg, entries in files:
        out += limb_enums(entries)
        for e in entries:
            d = declaration(e)
            if d is None or e.get("Name") in seen:
                continue
            seen.add(e.get("Name"))
            decl, off = d
            where = f"0x{(int(seg) << 24) + off:08X}" if seg and seg.isdigit() else f"ovl 0x{off:X}"
            out.append(f"extern {decl}; /* {where} */")
    return "\n".join(out + ["", "#endif", ""])


def parse(path):
    root = ET.parse(path).getroot()
    return [(f.get("Segment"), [e for e in f if isinstance(e.tag, str)]) for f in root.iter("File")]


def declared(text):
    """{symbol: address or None} of the lines of one generated header (an offset inside an overlay is no segmented address)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^extern .*?(\w+)(?:\[\w*\])?; /\* (0x[0-9A-F]{8}|ovl 0x[0-9A-F]+) \*/$", line)
        if m:
            out[m.group(1)] = int(m.group(2), 16) if m.group(2).startswith("0x") else None
    return out


def all_declared():
    """{symbol: address} over every generated header (a symbol of an overlay or of a file without segment has None)."""
    out = {}
    for h in sorted(OUT.glob("*.h")):
        out.update(declared(h.read_text()))
    return out


_DECLARED = []


def moved(bases):
    """The symbols of `bases` ({name in the reference: address of its start in our assembly}) that a header places at another segmented address
    than the one the ROM's code reaches: an object that differs between the versions. The ones that agree are proven by the bytes of the ROM."""
    if not _DECLARED:
        _DECLARED.append(all_declared())
    return sorted(s for s, a in bases.items() if _DECLARED[0].get(s) not in (None, a))


def generate():
    OUT.mkdir(parents=True, exist_ok=True)
    n_sym = 0
    of_stem, wired = {}, set()   # the names of each header; the headers that a stand-in of the reference includes
    stubs = []
    for d in DIRS:
        for x in sorted((XML / d).glob("*.xml")):
            files = parse(x)
            text = header(x.stem, files)
            if "extern " not in text:
                continue
            (OUT / f"{x.stem}.h").write_text(text)
            (REF / "generated" / "assets" / f"{x.stem}.h").parent.mkdir(parents=True, exist_ok=True)   # the reference compile finds them through -I. (the root of the clone)
            (REF / "generated" / "assets" / f"{x.stem}.h").write_text(text)
            decl = declared(text)
            of_stem[x.stem] = set(decl) | set(re.findall(r"^    (\w+) = \d+,$", text, re.M))   # the limb enumerators too: a stand-in `extern u8 X[]` would clash
            n_sym += len(decl)
            for fname in {x.stem, *(f.get("Name") for f in ET.parse(x).getroot().iter("File"))}:
                stubs += [(f"assets/{d}/{fname}/{fname}.{ext}", x.stem) for ext in ("h", "c")]
    # the stand-ins of the reference's generated headers include ours: the include path of the reference file stays the same
    for base in (REF / "extracted" / "n64-us", ROOT / "include" / "mm"):
        for rel, stem in stubs:
            p = base / rel
            if p.exists():
                p.write_text(f'#include "assets/_syms.h"\n#include "generated/assets/{stem}.h"\n')
                wired.add(stem)
        # only what a file can now get from a header leaves the stand-in list: a file that includes no stand-in of that object still needs the name
        names = set().union(*(of_stem[s] for s in wired)) if wired else set()
        syms = base / "assets" / "_syms.h"
        if syms.exists():
            keep = [l for l in syms.read_text().splitlines() if not (m := re.fullmatch(r"extern u8 (\w+)\[\];", l)) or m.group(1) not in names]
            syms.write_text("\n".join(keep) + "\n")
    print(f"{len(list(OUT.glob('*.h')))} headers in include/generated/assets, {n_sym} symbols")


if __name__ == "__main__":
    generate()
