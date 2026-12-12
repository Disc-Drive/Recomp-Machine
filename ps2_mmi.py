"""Adapt the pinned PS2Recomp MMI translator's vector expressions at build time."""
import re

ENUMS = "ps2xRecomp/include/ps2recomp/instructions.h"
HELPERS = "ps2xRecomp/src/lib/mmi_translation_helpers.cpp"

# Only the fixed two-register form. Shuffle immediates and other formats need
# their own decoders. No model text or game data is used to generate this code.
PAIR = re.compile(
    r'case (MMI([0-3])_\w+):\s*return fmt::format\("SET_GPR_VEC\(ctx, \{\}, '
    r'((?:PS2_|_mm_)\w+)\(GPR_VEC\(ctx, \{\}\), GPR_VEC\(ctx, \{\}\)\)\);", rd, rs, rt\);'
)


def generate(enums, helpers):
    values = {k: int(v, 16) for k, v in re.findall(r'\b(MMI[0-3]?_\w+)\s*=\s*(0x[0-9a-fA-F]+)', enums)}
    rows = {}
    for name, group, operation in PAIR.findall(helpers):
        key = (values["MMI_MMI" + group] << 5) | values[name]
        if key in rows:
            raise ValueError("Duplicate PS2 vector instruction")
        rows[key] = f"case {key}: SET_GPR_VEC(ctx,rd,{operation}(GPR_VEC(ctx,rs),GPR_VEC(ctx,rt))); break;"
    if len(rows) != 44:
        raise ValueError("Pinned PS2 vector translator layout changed")
    return """case 28:
            switch((fn<<5)|sa) {
            """ + "\n            ".join(rows.values()) + """
            default: unsupported(pc,word);
            }
            break;"""
