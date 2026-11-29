# สร้างสติกเกอร์ "โมจิ" (ออกแบบเอง) เป็น SVG -> public/stickers/<id>.svg
# รัน: python3 tools/make_stickers.py
import os

OUT = os.path.join(os.path.dirname(__file__), "..", "public", "stickers")
INK = "#4A3B33"
CHEEK = "#FFADB5"
RED = "#FF5C7A"
TEAR = "#79C6FF"

BODY = "M120 50 C180 50 210 98 208 146 C206 194 170 212 120 212 C70 212 34 194 32 146 C30 98 60 50 120 50 Z"
EL, ER, EY = 92, 148, 126  # ตำแหน่งตา


def heart(x, y, s=1.0, fill=RED):
    return (f'<path transform="translate({x} {y}) scale({s})" fill="{fill}" stroke="{INK}" stroke-width="{3/s:.1f}" '
            f'd="M0 6 C-6 -4 -18 -2 -18 8 C-18 18 -6 24 0 32 C6 24 18 18 18 8 C18 -2 6 -4 0 6 Z"/>')


def sparkle(x, y, s=1.0, fill="#FFD25E"):
    return (f'<path transform="translate({x} {y}) scale({s})" fill="{fill}" stroke="{INK}" stroke-width="{2.5/s:.1f}" '
            f'stroke-linejoin="round" d="M0 -14 L4 -4 L14 0 L4 4 L0 14 L-4 4 L-14 0 L-4 -4 Z"/>')


def eyes(kind):
    s = f'stroke="{INK}" stroke-width="6" stroke-linecap="round" fill="none"'
    if kind == "dot":
        return "".join(f'<circle cx="{x}" cy="{EY}" r="8" fill="{INK}"/><circle cx="{x+3}" cy="{EY-3}" r="2.6" fill="#fff"/>' for x in (EL, ER))
    if kind == "big":
        return "".join(f'<circle cx="{x}" cy="{EY}" r="11" fill="{INK}"/><circle cx="{x+4}" cy="{EY-4}" r="4" fill="#fff"/><circle cx="{x-3}" cy="{EY+4}" r="2" fill="#fff"/>' for x in (EL, ER))
    if kind == "happy":
        return "".join(f'<path {s} d="M{x-9} {EY+4} Q{x} {EY-8} {x+9} {EY+4}"/>' for x in (EL, ER))
    if kind == "closed":
        return "".join(f'<path {s} d="M{x-9} {EY-2} Q{x} {EY+7} {x+9} {EY-2}"/>' for x in (EL, ER))
    if kind == "laugh":
        return (f'<path {s} d="M{EL-8} {EY-8} L{EL+6} {EY} L{EL-8} {EY+8}"/>'
                f'<path {s} d="M{ER+8} {EY-8} L{ER-6} {EY} L{ER+8} {EY+8}"/>')
    if kind == "heart":
        return heart(EL, EY - 14, 0.62) + heart(ER, EY - 14, 0.62)
    if kind == "wink":
        return (f'<circle cx="{EL}" cy="{EY}" r="8" fill="{INK}"/><circle cx="{EL+3}" cy="{EY-3}" r="2.6" fill="#fff"/>'
                f'<path {s} d="M{ER-9} {EY+4} Q{ER} {EY-8} {ER+9} {EY+4}"/>')
    if kind == "angry":
        return (eyes("dot") +
                f'<path {s} d="M{EL-12} {EY-20} L{EL+8} {EY-12}"/><path {s} d="M{ER+12} {EY-20} L{ER-8} {EY-12}"/>')
    if kind == "sad":
        return (eyes("big") +
                f'<path {s} d="M{EL-10} {EY-16} L{EL+8} {EY-22}"/><path {s} d="M{ER+10} {EY-16} L{ER-8} {EY-22}"/>')
    raise ValueError(kind)


def mouth(kind):
    s = f'stroke="{INK}" stroke-width="5" stroke-linecap="round" fill="none"'
    if kind == "smile":
        return f'<path {s} d="M108 150 Q120 162 132 150"/>'
    if kind == "open":
        return (f'<path fill="#B5404F" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round" d="M104 148 Q120 148 136 148 Q134 172 120 172 Q106 172 104 148 Z"/>'
                f'<path fill="#FF8C99" d="M110 164 Q120 158 130 164 Q126 171 120 171 Q114 171 110 164 Z"/>')
    if kind == "big":
        return (f'<path fill="#B5404F" stroke="{INK}" stroke-width="4.5" stroke-linejoin="round" d="M98 146 Q120 146 142 146 Q140 182 120 182 Q100 182 98 146 Z"/>'
                f'<path fill="#FF8C99" d="M106 170 Q120 160 134 170 Q128 181 120 181 Q112 181 106 170 Z"/>')
    if kind == "o":
        return f'<ellipse cx="120" cy="157" rx="7" ry="9" fill="#B5404F" stroke="{INK}" stroke-width="4"/>'
    if kind == "sad":
        return f'<path {s} d="M108 160 Q120 148 132 160"/>'
    if kind == "wavy":
        return f'<path {s} d="M104 156 Q110 150 116 156 Q122 162 128 156 Q134 150 138 156"/>'
    if kind == "cat":
        return f'<path {s} d="M106 150 Q113 158 120 150 Q127 158 134 150"/>'
    if kind == "pout":
        return f'<path {s} d="M112 158 Q120 152 128 158"/>'
    raise ValueError(kind)


def cheeks(op=0.85):
    return (f'<ellipse cx="72" cy="150" rx="13" ry="8" fill="{CHEEK}" opacity="{op}"/>'
            f'<ellipse cx="168" cy="150" rx="13" ry="8" fill="{CHEEK}" opacity="{op}"/>')


def label(text, bg=INK):
    return (f'<rect x="56" y="196" width="128" height="36" rx="18" fill="{bg}"/>'
            f'<text x="120" y="221" text-anchor="middle" font-size="21" font-weight="700" fill="#fff" '
            f'font-family="\'Noto Sans Thai\',\'Sukhumvit Set\',\'Thonburi\',\'Leelawadee UI\',sans-serif">{text}</text>')


def sticker(sid, body_fill, eye, mth, text, extra_back="", extra_front="", label_bg=INK, blush=0.85):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" width="240" height="240">
<title>{text}</title>
<ellipse cx="120" cy="214" rx="74" ry="10" fill="#000" opacity=".08"/>
{extra_back}
<path d="{BODY}" fill="{body_fill}" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
<path d="M78 82 Q94 66 116 64" stroke="#fff" stroke-width="8" stroke-linecap="round" fill="none" opacity=".9"/>
{cheeks(blush)}
{eyes(eye)}
{mouth(mth)}
{extra_front}
{label(text, label_bg)}
</svg>
'''


def tears():
    return (f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M{EL-2} 138 Q{EL-10} 160 {EL-6} 172 Q{EL} 180 {EL+4} 170 Q{EL+6} 158 {EL-2} 138 Z"/>'
            f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M{ER+2} 138 Q{ER+10} 160 {ER+6} 172 Q{ER} 180 {ER-4} 170 Q{ER-6} 158 {ER+2} 138 Z"/>')


def arm(x, y, ang):
    return f'<ellipse cx="{x}" cy="{y}" rx="13" ry="18" transform="rotate({ang} {x} {y})" fill="#FFF6EC" stroke="{INK}" stroke-width="5"/>'


S = {}
S["hi"] = sticker("hi", "#FFF6EC", "happy", "open", "สวัสดี",
                  extra_front=arm(206, 96, 25) + f'<path d="M212 66 q8 -6 14 0 M214 54 q10 -8 18 0" stroke="{INK}" stroke-width="4" fill="none" stroke-linecap="round"/>')
S["love"] = sticker("love", "#FFE6EC", "heart", "smile", "รักนะ",
                    extra_back=heart(196, 44, 0.9) + heart(42, 64, 0.7) + heart(214, 112, 0.55), label_bg=RED)
S["ok"] = sticker("ok", "#FFF6EC", "wink", "smile", "โอเค",
                  extra_front=f'<circle cx="196" cy="70" r="24" fill="#6BCB77" stroke="{INK}" stroke-width="5"/><path d="M184 70 L193 80 L209 60" stroke="#fff" stroke-width="7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
S["haha"] = sticker("haha", "#FFF6EC", "laugh", "big", "555",
                    extra_front=(f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M70 118 Q52 112 50 126 Q50 136 62 132 Q70 128 70 118 Z"/>'
                                 f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M170 118 Q188 112 190 126 Q190 136 178 132 Q170 128 170 118 Z"/>'
                                 + sparkle(208, 60, 0.8) + sparkle(34, 80, 0.6)))
S["cry"] = sticker("cry", "#EAF3FF", "sad", "wavy", "ฮือ…", extra_front=tears(), label_bg="#5A86B8", blush=0.5)
S["sleepy"] = sticker("sleepy", "#F2EEFF", "closed", "o", "ง่วง",
                      extra_front=(f'<text x="176" y="78" font-size="30" font-weight="800" fill="#8C7BD6" stroke="{INK}" stroke-width="1.5" font-family="sans-serif">Z</text>'
                                   f'<text x="200" y="54" font-size="22" font-weight="800" fill="#8C7BD6" stroke="{INK}" stroke-width="1.2" font-family="sans-serif">z</text>'
                                   f'<text x="216" y="36" font-size="16" font-weight="800" fill="#8C7BD6" stroke="{INK}" stroke-width="1" font-family="sans-serif">z</text>'),
                      label_bg="#7B6CC2")
S["hungry"] = sticker("hungry", "#FFF6EC", "big", "open", "หิวแล้ว",
                      extra_front=(f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M132 168 Q140 186 134 194 Q128 196 128 188 Q128 178 132 168 Z"/>'
                                   f'<g transform="rotate(20 202 92)"><rect x="198" y="58" width="8" height="64" rx="4" fill="#C9CED6" stroke="{INK}" stroke-width="4"/>'
                                   f'<path d="M190 52 v22 a12 12 0 0 0 24 0 v-22" fill="none" stroke="{INK}" stroke-width="4"/><path d="M202 52 v20" stroke="{INK}" stroke-width="4"/></g>'),
                      label_bg="#E8833A")
S["sorry"] = sticker("sorry", "#FFF6EC", "sad", "pout", "ขอโทษนะ",
                     extra_front=(f'<path fill="{TEAR}" stroke="{INK}" stroke-width="3" d="M186 66 Q176 86 184 94 Q192 98 196 88 Q198 78 186 66 Z"/>'
                                  + arm(60, 176, -30) + arm(180, 176, 30)))
S["miss"] = sticker("miss", "#FFEFF2", "closed", "cat", "คิดถึง",
                    extra_front=arm(52, 160, -50) + arm(188, 160, 50) + heart(120, 22, 0.75), blush=1, label_bg=RED)
S["night"] = sticker("night", "#EEF0FF", "closed", "smile", "ฝันดีนะ",
                     extra_back=(f'<path d="M206 36 a26 26 0 1 0 22 40 a20 20 0 1 1 -22 -40 Z" fill="#FFD25E" stroke="{INK}" stroke-width="4"/>'
                                 + sparkle(40, 58, 0.7, "#FFE89A") + sparkle(66, 30, 0.5, "#FFE89A")),
                     label_bg="#4B5A9C")
S["angry"] = sticker("angry", "#FFE9E3", "angry", "pout", "งอน",
                     extra_front=(f'<path d="M184 50 q9 -11 18 0 q9 -11 18 0" stroke="{INK}" stroke-width="4" fill="#fff" stroke-linecap="round"/>'
                                  f'<path d="M40 60 l10 10 m0 -10 l-10 10" stroke="{RED}" stroke-width="5" stroke-linecap="round"/>'),
                     label_bg="#D8574A", blush=1)
S["yay"] = sticker("yay", "#FFF8D9", "happy", "big", "เย้!",
                   extra_back=arm(46, 92, -35) + arm(194, 92, 35),
                   extra_front=sparkle(30, 46, 0.9) + sparkle(210, 40, 1.0) + sparkle(222, 120, 0.6, "#FF9DB0"),
                   label_bg="#E0A21B")

os.makedirs(OUT, exist_ok=True)
for k, v in S.items():
    with open(os.path.join(OUT, k + ".svg"), "w", encoding="utf-8") as f:
        f.write(v)
print("wrote", len(S), "stickers:", ", ".join(S))
