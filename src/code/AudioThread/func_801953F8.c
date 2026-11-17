// FLAGS: -O2 -g0 -mips2
#include "types.h"
#include "generated/code_funcs.h"

typedef struct {
    u32 bit31 : 1;
    u32 pad : 12;
    u32 bit18 : 1;
    u32 pad2 : 18;
    u8 pad4[0xC];
    u32 **unk10;
} Sub;
typedef struct {
    u8 pad0[0x34];
    u8 unk34;
    u8 pad35[0xB];
    f32 unk40;
} Q;
typedef struct {
    u8 pad0[0xD8];
    Sub sub;
    u8 padEC[0xF8 - 0xEC];
} Entry;
typedef struct {
    u8 pad0[0x2888];
    f32 unk2888;
    u8 pad288C[0x28B8 - 0x288C];
    s32 count;
    u8 pad28BC[0x445C - 0x28BC];
    Entry *entries;
} Ctx;
typedef struct {
    u32 pad : 4;
    u32 f : 2;
    u32 pad2 : 26;
} Bits;
extern Ctx D_801F84B0;
s32 AudioThread_CountAndReleaseNotes(s32 arg0) {
    s32 found = 0;
    u32 **p;
    s32 i;
    for (i = 0; i < D_801F84B0.count; i++) {
        Entry *e = &D_801F84B0.entries[i];
        Q *q = (Q *) (((u8 *) e) + 0x34);
        if ((e->sub.bit31 != 0) && ((q->unk34 & 0xF) != 0)) {
            Sub *s = &e->sub;
            if (arg0 >= 2) {
                p = s->unk10;
                if ((p == ((void *) 0)) || s->bit18) {
                    continue;
                }
                if (((Bits *) (*p))->f == 0) {
                    continue;
                }
            }
            found++;
            if ((arg0 & 1) == 1) {
                q->unk40 = D_801F84B0.unk2888;
                q->unk34 = (q->unk34 | 0x10) & 0xFF;
            }
        }
    }

    return found;
}
