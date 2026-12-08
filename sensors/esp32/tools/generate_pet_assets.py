"""Generate LVGL 9 descriptors that keep the 22 Little Me PNGs in flash."""
from pathlib import Path
import re, struct, sys

source, out = Path(sys.argv[1]), Path(sys.argv[2])
names = ["neutral", "light", "mist", "spirit", "sun", "flame", "rain", "cloud", "frost", "horn",
         "strong", "rainbow", "dumpling", "lava", "ghost", "thunder", "mushroom", "midnight",
         "crystal", "snowball", "heart", "desert"]
out.mkdir(parents=True, exist_ok=True)
header = ['#pragma once', '#include "lvgl.h"', 'const lv_image_dsc_t *little_me_asset(const char *filename);']
body = ['#include "pet_assets.h"', '#include <string.h>']
entries = []
for name in names:
    data = (source / f"{name}.png").read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n": raise ValueError(f"invalid PNG: {name}")
    width, height = struct.unpack(">II", data[16:24])
    values = ",".join(f"0x{x:02x}" for x in data)
    body += [f'static const LV_ATTRIBUTE_MEM_ALIGN uint8_t {name}_data[] = {{{values}}};',
             f'static const lv_image_dsc_t {name}_image = {{.header={{.magic=LV_IMAGE_HEADER_MAGIC,.cf=LV_COLOR_FORMAT_RAW_ALPHA,.flags=0,.w={width},.h={height},.stride=0,.reserved_2=0}},.data_size=sizeof({name}_data),.data={name}_data,.reserved=nullptr}};']
    entries.append(f'if(strcmp(filename,"{name}.png")==0)return &{name}_image;')
body += ['const lv_image_dsc_t *little_me_asset(const char *filename){', *entries, 'return &neutral_image;', '}']
(out / "pet_assets.h").write_text("\n".join(header) + "\n", encoding="utf-8")
(out / "pet_assets.cpp").write_text("\n".join(body) + "\n", encoding="utf-8")
