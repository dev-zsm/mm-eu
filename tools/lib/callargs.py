#!/usr/bin/env python3
"""The arguments a function passes at each call, read from its assembly: the registers a0-a3 set before a `jal` (and in its delay slot), the stores to
0x10..0x1C($sp) (the fifth argument and the ones after it), and the value each one has when it can be told (a constant, `&symbol`, the argument of the
caller itself). m2c leaves arguments out of a call (the first one when a0 passes through, a stack argument), which a draft then never gets right.
  asm_calls(seg, fn) -> [{"name", "n", "args": [text or None per argument]}] in the order of the calls
  draft_calls(text, fn_name) -> {callee: [number of arguments of each call]} in the order of the C source
`n` is a lower bound (the highest argument seen); a store to 0x10($sp) may be a local of the caller, so the stack part is a suspicion, not a fact."""
import functools, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent)]

INSN = re.compile(r"/\* [0-9A-Fa-f]+ [0-9A-Fa-f]+ [0-9A-Fa-f]+ \*/\s+(\S+)\s*([^\n]*)")
LABEL = re.compile(r"^\s*\.L\w+:")
BRANCH = re.compile(r"^(b|beq|bne|beqz|bnez|bgez|bgtz|blez|bltz|bgezal|bltzal|beql|bnel|beqzl|bnezl|bgezl|bgtzl|blezl|bltzl|bc1t|bc1f|bc1tl|bc1fl|j|jr|jalr)$")
WRITES = {"addiu", "addu", "subu", "or", "ori", "and", "andi", "xor", "xori", "nor", "lui", "lw", "lh", "lhu", "lb", "lbu", "sll", "srl", "sra", "sllv", "srlv",
          "srav", "slt", "sltu", "slti", "sltiu", "move", "li", "negu", "mfc1", "mflo", "mfhi", "la", "add", "sub", "daddu", "daddiu", "dsll", "dsrl", "dsra"}
ARGS = ["$a0", "$a1", "$a2", "$a3"]
SP = re.compile(r"^(0x[0-9a-f]+|\d+)\(\$sp\)$")


def reg(s):
    return s.strip().lower()


def operands(text):
    """The operands, a register in lower case, a name as it is."""
    return [x.strip().lower() if x.strip().startswith("$") or "($" in x else x.strip() for x in re.split(r",\s*", text.split("#", 1)[0].strip())] if text.strip() else []


@functools.lru_cache(maxsize=4)
def asm_text(seg: str) -> str:
    import match
    return match.asm_file(seg).read_text()


def function_chunk(seg: str, fn: str) -> str:
    text = asm_text(seg)
    m = re.search(r"^glabel " + re.escape(fn) + r"$", text, re.M)
    if not m:
        return ""
    end = re.search(r"^endlabel " + re.escape(fn) + r"$", text[m.end():], re.M)
    return text[m.start():m.end() + (end.start() if end else 0)]


def value_of(r, win):
    """The text of the value register r holds at the end of the window (a list of (op, operands)), or None."""
    for k in range(len(win) - 1, -1, -1):
        op, o = win[k]
        if op in WRITES and o and o[0] == r:
            if op in ("addiu", "ori", "li") and len(o) == 3 and o[1] == "$zero":
                return o[2]
            if op == "or" and len(o) == 3 and o[1] == "$zero" and o[2] == "$zero":
                return "0"
            if op in ("or", "addu", "move") and len(o) >= 2 and o[1] in ARGS and (len(o) < 3 or o[2] == "$zero"):
                return "arg" + o[1][2]
            if op == "lw" and len(o) == 2 and o[1].endswith("($sp)"):
                return "arg0" if r == "$a0" else None   # a0 reloaded from the stack after a call: the argument of the caller
            if op == "addiu" and len(o) == 3 and o[1] == r and k and "%lo(" in o[2]:   # lui r, %hi(S); addiu r, r, %lo(S)
                sym = re.search(r"%lo\((\w+)\)", o[2]).group(1)
                return "&" + sym
            if op == "lui" and "%hi(" in o[1]:
                return "&" + re.search(r"%hi\((\w+)\)", o[1]).group(1)
            if op == "lui":
                try:
                    return hex(int(o[1], 0) << 16)
                except ValueError:
                    return None
            return None
    return None


def asm_calls(seg: str, fn: str, chunk: str = None) -> list:
    """The calls of the function in order: {"name", "n", "args"}; see the module text."""
    chunk = chunk if chunk is not None else function_chunk(seg, fn)
    lines = chunk.split("\n")
    out, win, i = [], [], 0
    insns = []
    for line in lines:
        if LABEL.match(line):
            insns.append(("label", []))
            continue
        m = INSN.match(line.strip() if line.strip().startswith("/*") else line)
        if m:
            insns.append((m.group(1).lower(), operands(m.group(2))))
    while i < len(insns):
        op, o = insns[i]
        if op == "label":
            win = []
        elif op == "jal" and o:
            delay = insns[i + 1] if i + 1 < len(insns) and insns[i + 1][0] != "label" else ("nop", [])
            w = win + [delay]
            regs = {k: value_of(k, w) for k in ARGS if any(x[0] in WRITES and x[1] and x[1][0] == k for x in w)}
            set_regs = [k for k in range(4) if ARGS[k] in regs]
            stack = {}   # offset -> the register stored there, the last store wins
            for x in w:
                m = SP.match(x[1][-1]) if x[0] in ("sw", "swc1", "sh", "sb") and x[1] else None
                if m and int(m.group(1), 0) in (0x10, 0x14, 0x18, 0x1C) and x[1][0] != "$ra" and not x[1][0].startswith(("$s", "$fp")):   # not a saved register
                    stack[int(m.group(1), 0)] = x[1][0]
            slots = [4 + (s - 0x10) // 4 for s in stack]
            n = max(slots) + 1 if slots else (max(set_regs) + 1 if set_regs else 0)
            args = [regs[ARGS[k]] if ARGS[k] in regs else "arg" + str(k) for k in range(min(n, 4))]   # an untouched register passes the argument of the caller
            for s in sorted(stack):
                args.append(value_of(stack[s], w))
            out.append({"name": o[0], "n": n, "args": args})
            win = []
            i += 1   # the delay slot is part of the call
        elif BRANCH.match(op):
            win = []
            i += 1   # and the delay slot of a branch is not an argument of the next call
        else:
            win.append((op, o))
        i += 1
    return out


def draft_calls(text: str, fn_name: str) -> dict:
    """{callee: [argument counts, in source order]} of the calls in the body of the function."""
    import close_mut
    loc = close_mut.locate(text, fn_name)
    if not loc:
        return {}
    bs, be = loc[2], loc[3]
    out = {}
    for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", text[bs:be]):
        name = m.group(1)
        if name in ("if", "while", "for", "switch", "return", "sizeof", "M2C_FIELD") or name.startswith("M2C_"):
            continue
        a = bs + m.end() - 1
        k = close_mut.match_close(text, a)
        if k < 0 or k > be:
            continue
        inner = text[a + 1:k].strip()
        if re.fullmatch(r"(?:u8|s8|u16|s16|u32|s32|f32|f64|void|\w+)\s*\**", inner) and name != "":
            if text[:a].rstrip()[-1:] in "=(,":   # a cast, not a call
                continue
        n = 0 if inner in ("", "void") else len(close_mut.split_top(inner, ","))
        out.setdefault(name, []).append((a, k, n))
    return out


def mismatches(seg: str, fn: str, text: str, name: str):
    """[(callee, call number, arguments in the draft, arguments in the assembly, asm args)] where the draft passes fewer than the assembly does."""
    calls = asm_calls(seg, fn)
    drafts = draft_calls(text, name)
    seen, out = {}, []
    for c in calls:
        k = seen.get(c["name"], 0)
        seen[c["name"]] = k + 1
        have = drafts.get(c["name"], [])
        if k < len(have) and have[k][2] < c["n"]:
            out.append((c["name"], k, have[k][2], c["n"], c["args"]))
    return out
