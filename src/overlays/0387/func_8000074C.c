#include "types.h"
#include "m2c_compat.h"
#include "generated/overlays/0387.h"

M2C_UNK func_800C625C(s32, s32, s32);               /* extern */
M2C_UNK func_800F1944(s16);                         /* extern */
s32 func_800F1984(s16);                             /* extern */
M2C_UNK func_800F1B24(s16, u8 *);                 /* extern */
s16 func_800F1E68(s16);                             /* extern */
extern M2C_UNK D_801E6EF0;
extern M2C_UNK D_80A945B4;

void func_8000074C(u8 *arg0, s32 arg1) {
    s16 temp_v0;
    s16 var_s0;

    var_s0 = M2C_FIELD(arg0, s8 *, 0x38);
    temp_v0 = func_800F1E68(func_800F1E68(func_800F1E68((s16) var_s0)));
    if (M2C_FIELD(&D_801E6EF0, u8 *, 0xF55) & 8) {
        var_s0 = temp_v0;
    }
    if (func_800F1984((s16) var_s0) != 0) {
        func_800F1B24((s16) var_s0, arg0);
        M2C_FIELD(&D_801E6EF0, u8 *, 0xF2D) = (u8) (M2C_FIELD(&D_801E6EF0, u8 *, 0xF2D) | 0x20);
        M2C_FIELD(&D_801E6EF0, u8 *, 0xF55) = (u8) (M2C_FIELD(&D_801E6EF0, u8 *, 0xF55) | 8);
        func_800C625C(arg1, arg1 + 0x880, M2C_FIELD(arg0, s32 *, 0x144));
        M2C_FIELD(arg0, M2C_UNK **, 0x1A0) = &D_80A945B4;
        return;
    }
    func_800F1944((s16) var_s0);
}
