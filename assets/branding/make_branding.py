import math, random, subprocess
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

OUT = "/home/user/shorts-agent/assets/branding"
def font(style, size):
    path = subprocess.run(["fc-match", "-f", "%{file}", f"Inter Display:style={style}"], capture_output=True, text=True).stdout
    return ImageFont.truetype(path, size)

TOP, MID, BOT = (18, 8, 48), (120, 20, 110), (255, 110, 60)   # night purple -> magenta -> sunset orange
PINK, CYAN, GOLD, WHITE = (255, 60, 170), (40, 230, 255), (255, 205, 60), (255, 255, 255)

def gradient(w, h, stops):
    img = Image.new("RGB", (w, h)); d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        for i in range(len(stops) - 1):
            a_t, a = stops[i]; b_t, b = stops[i + 1]
            if a_t <= t <= b_t:
                k = (t - a_t) / (b_t - a_t); c = tuple(int(a[j] + (b[j] - a[j]) * k) for j in range(3)); break
        d.line([(0, y), (w, y)], fill=c)
    return img

def star(cx, cy, r, inner=0.45, rot=-90):
    pts = []
    for i in range(10):
        rr = r if i % 2 == 0 else r * inner
        a = math.radians(rot + i * 36)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts

def glow_layer(size, draw_fn, blur):
    layer = Image.new("RGBA", size, (0, 0, 0, 0)); draw_fn(ImageDraw.Draw(layer))
    return layer.filter(ImageFilter.GaussianBlur(blur))

def skyline(w, h, base_y, color, seed=3, scale=1.0):
    random.seed(seed); layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    x = 0
    while x < w:
        bw = int(random.randint(40, 120) * scale); bh = int(random.randint(80, 330) * scale)
        d.rectangle([x, base_y - bh, x + bw, h], fill=color)
        if random.random() < 0.25:
            d.rectangle([x + bw // 2 - 3, base_y - bh - int(40 * scale), x + bw // 2 + 3, base_y - bh], fill=color)
        x += bw + int(random.randint(0, 12) * scale)
    return layer

def sun(size, cx, cy, r):
    layer = Image.new("RGBA", size, (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    for y in range(cy - r, cy + r):
        half = int(math.sqrt(max(0, r * r - (y - cy) ** 2)))
        t = (y - (cy - r)) / (2 * r)
        c = (255, int(220 - 140 * t), int(90 + 60 * t), 255)
        stripe = y > cy and ((y - cy) // 14) % 3 == 0       # retro sunset stripes
        if not stripe:
            d.line([(cx - half, y), (cx + half, y)], fill=c)
    return layer

def stars_row(d, cx, cy, r, gap, lit=5):
    total = 5 * 2 * r + 4 * gap; x0 = cx - total / 2 + r
    for i in range(5):
        pts = star(x0 + i * (2 * r + gap), cy, r)
        if i < lit:
            d.polygon(pts, fill=GOLD)
        else:
            d.polygon(pts, outline=GOLD, width=max(3, r // 8))

def outlined_text(img, xy, text, f, fill, outline, ow, anchor="mm", glow=None):
    if glow:
        g = glow_layer(img.size, lambda d: d.text(xy, text, font=f, fill=glow + (255,), anchor=anchor,
                                                  stroke_width=ow * 2, stroke_fill=glow + (255,)), 18)
        img.alpha_composite(g)
    ImageDraw.Draw(img).text(xy, text, font=f, fill=fill, anchor=anchor, stroke_width=ow, stroke_fill=outline)

# ---------- profile picture 800x800 (YouTube shows it as a circle) ----------
S = 800
pp = gradient(S, S, [(0, TOP), (0.55, MID), (1, BOT)]).convert("RGBA")
pp.alpha_composite(sun((S, S), 400, 560, 250))
pp.alpha_composite(skyline(S, S, 800, (14, 6, 30, 255), seed=7, scale=0.55))
pp.alpha_composite(Image.new("RGBA", (S, S), (10, 4, 25, 45)))
pp.alpha_composite(glow_layer((S, S), lambda d: stars_row(d, 400, 205, 44, 14), 14))
stars_row(ImageDraw.Draw(pp), 400, 205, 44, 14)
outlined_text(pp, (400, 380), "WANTED", font("Black Italic", 150), WHITE, (20, 5, 35), 8, glow=PINK)
outlined_text(pp, (400, 520), "LEVEL", font("Black Italic", 150), CYAN, (20, 5, 35), 8, glow=CYAN)
pp.convert("RGB").save(f"{OUT}/profile_800.png")
# preview as a circle
mask = Image.new("L", (S, S), 0); ImageDraw.Draw(mask).ellipse([0, 0, S, S], fill=255)
circ = Image.new("RGBA", (S, S), (255, 255, 255, 255)); circ.paste(pp, (0, 0), mask)
circ.convert("RGB").resize((200, 200), Image.LANCZOS).save("/tmp/claude-0/s/536301365027/scratchpad/profile_circle_small.png")

# ---------- banner 2560x1440 (safe area: centre 1546x423) ----------
W, H = 2560, 1440
bn = gradient(W, H, [(0, TOP), (0.5, MID), (0.78, BOT), (1, (60, 10, 40))]).convert("RGBA")
bn.alpha_composite(sun((W, H), 1280, 980, 400))
bn.alpha_composite(skyline(W, H, 1440, (40, 10, 60, 255), seed=11, scale=1.25))
bn.alpha_composite(skyline(W, H, 1440, (14, 6, 30, 255), seed=5, scale=0.9))
# speed lines
lines = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ld = ImageDraw.Draw(lines); random.seed(2)
for _ in range(60):
    y = random.randint(450, 1000); x = random.randint(-200, W); l = random.randint(150, 600)
    ld.line([(x, y), (x + l, y)], fill=random.choice([PINK, CYAN]) + (random.randint(40, 120),), width=random.randint(2, 5))
bn.alpha_composite(lines)
bn.alpha_composite(Image.new("RGBA", (W, H), (10, 4, 25, 40)))
bn.alpha_composite(glow_layer((W, H), lambda d: stars_row(d, 1280, 560, 34, 16), 12))
stars_row(ImageDraw.Draw(bn), 1280, 560, 34, 16)
outlined_text(bn, (1280, 690), "WANTED LEVEL", font("Black Italic", 190), WHITE, (20, 5, 35), 10, glow=PINK)
outlined_text(bn, (1280, 850), "GTA 6 CHAOS  •  CHASES  •  CRASHES  •  NEW CLIPS DAILY",
              font("ExtraBold Italic", 54), CYAN, (20, 5, 35), 5)
bn.convert("RGB").save(f"{OUT}/banner_2560x1440.jpg", quality=92)
# preview with the phone safe area marked
pv = bn.convert("RGB").copy(); ImageDraw.Draw(pv).rectangle([507, 508, 2053, 931], outline=(0, 255, 0), width=6)
pv.resize((1280, 720)).save("/tmp/claude-0/s/536301365027/scratchpad/banner_preview.jpg")
print("ok")
