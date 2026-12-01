from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

CHARS = (
    "超级马里奥开始按摇杆或方向键跳生命得分最高结束再来一局通关胜利撞墙到自己退出摔落碰敌戏菜单贪吃蛇推选"
    "解锁喷洒链路卫星度油门升降速横滚俯仰航上内八"
    "陀螺仪异常校准中倾角过大未归零失控保护信号丢起飞开机模式未知原因被拒无需重启码关"
)
FONT = "C:/Windows/Fonts/simsun.ttc"
SIZE = 12
W = H = 12
THRESHOLD = 96
OUT = Path(__file__).resolve().parent.parent / "remote_controller_fw" / "cnfont.h"

font = ImageFont.truetype(FONT, SIZE)


def render(ch):
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    bbox = d.textbbox((0, 0), ch, font=font)
    gw, gh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = (W - gw) // 2 - bbox[0]
    y = (H - gh) // 2 - bbox[1]
    d.text((x, y), ch, font=font, fill=255)
    cols = []
    for cx in range(W):
        b0 = b1 = 0
        for cy in range(8):
            if img.getpixel((cx, cy)) >= THRESHOLD:
                b0 |= 1 << cy
        for cy in range(8, H):
            if img.getpixel((cx, cy)) >= THRESHOLD:
                b1 |= 1 << (cy - 8)
        cols.append((b0, b1))
    return cols


def art(ch):
    g = render(ch)
    print(ch)
    for cy in range(H):
        line = ""
        for cx in range(W):
            b0, b1 = g[cx]
            bit = (b0 >> cy) & 1 if cy < 8 else (b1 >> (cy - 8)) & 1
            line += "##" if bit else ".."
        print(line)
    print()


seen = []
for ch in CHARS:
    if ch not in seen:
        seen.append(ch)

for ch in "锁滚喷航":
    art(ch)

lines = [
    "#ifndef CNFONT_H",
    "#define CNFONT_H",
    "// 12x12 汉字点阵（宋体12px，列式纵向字节 LSB=顶行，字节1低4位=行8~11），由 tools/gen_cnfont.py 自动生成",
    "// 增加汉字：改脚本里的 CHARS 字符串重新生成，勿手改本文件",
    f"#define CN_COUNT {len(seen)}",
    "#define CN_W 12",
    "#define CN_H 12",
    "static const uint16_t CN_CP[CN_COUNT] = {" + ",".join(f"0x{ord(ch):04X}" for ch in seen) + "};",
    "static const uint8_t CN_GLYPH[CN_COUNT][24] = {",
]
for ch in seen:
    data = []
    for b0, b1 in render(ch):
        data.append(f"0x{b0:02X}")
        data.append(f"0x{b1:02X}")
    lines.append("  {" + ",".join(data) + f"}}, // {ch} (U+{ord(ch):04X})")
lines.append("};")
lines.append("#endif // CNFONT_H")

OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"wrote {OUT} chars={len(seen)}")
