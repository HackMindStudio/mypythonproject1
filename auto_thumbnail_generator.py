import sys
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import numpy as np

def try_extract_frame(video_path, target_size):
    try:
        from moviepy.video.io.VideoFileClip import VideoFileClip
        clip = VideoFileClip(str(video_path))
        frame = clip.get_frame(clip.duration / 2)
        clip.close()
        im = Image.fromarray(frame).convert("RGB")
        return im.resize(target_size, Image.LANCZOS)
    except Exception:
        w, h = target_size
        top = np.array([10, 20, 40])
        bottom = np.array([12, 90, 160])
        arr = np.linspace(0, 1, h)[:, None]
        colors = (top + (bottom - top) * arr).astype(np.uint8)
        return Image.fromarray(np.tile(colors.reshape((h, 1, 3)), (1, w, 1)))

def glow_text(image, pos, text, font, fill, glow_color, glow_radius):
    x, y = pos
    mask = Image.new("L", image.size, 0)
    draw_mask = ImageDraw.Draw(mask)
    draw_mask.text((x, y), text, font=font, fill=255)
    blurred = mask.filter(ImageFilter.GaussianBlur(glow_radius))
    glow_layer = Image.new("RGBA", image.size, glow_color)
    glow_layer.putalpha(blurred)
    image.alpha_composite(glow_layer)
    draw = ImageDraw.Draw(image)
    draw.text((x, y), text, font=font, fill=fill)

def draw_outlined_text(img, pos, text, font, fill, outline_color, outline_width):
    draw = ImageDraw.Draw(img)
    x, y = pos
    for ox in range(-outline_width, outline_width + 1):
        for oy in range(-outline_width, outline_width + 1):
            if ox == 0 and oy == 0:
                continue
            draw.text((x + ox, y + oy), text, font=font, fill=outline_color)
    draw.text((x, y), text, font=font, fill=fill)

def make_pro_thumbnail(video_file, mode, title_text="Must Watch for Coders"):
    if mode == "shorts":
        W, H = 1080, 1920
        title_size, sub_size, btn_size = 120, 60, (320, 110)
    else:
        W, H = 1280, 720
        title_size, sub_size, btn_size = 90, 42, (300, 80)
    bg = try_extract_frame(video_file, (W, H))
    blur_bg = bg.filter(ImageFilter.GaussianBlur(12))
    accent = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(accent)
    grad_top, grad_bottom = (10, 25, 50), (12, 90, 200)
    for i in range(H):
        t = i / H
        r = int(grad_top[0] * (1 - t) + grad_bottom[0] * t)
        g = int(grad_top[1] * (1 - t) + grad_bottom[1] * t)
        b = int(grad_top[2] * (1 - t) + grad_bottom[2] * t)
        ad.line([(0, i), (W, i)], fill=(r, g, b, int(100 * (t**0.8))))
    combined = Image.alpha_composite(blur_bg.convert("RGBA"), accent)
    vignette = Image.new("L", (W, H), 0)
    vdraw = ImageDraw.Draw(vignette)
    for r in range(max(W, H) // 2, 0, -30):
        alpha = int(160 * (1 - r / (max(W, H) // 2)))
        vdraw.ellipse([W//2 - r, H//2 - r, W//2 + r, H//2 + r], fill=alpha)
    vignette_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    vignette_layer.putalpha(vignette)
    combined = Image.alpha_composite(combined, vignette_layer)
    try:
        font_title = ImageFont.truetype("arialbd.ttf", title_size)
        font_sub = ImageFont.truetype("arialbd.ttf", sub_size)
        font_btn = ImageFont.truetype("arialbd.ttf", int(btn_size[1] * 0.45))
    except:
        font_title = font_sub = font_btn = ImageFont.load_default()
    box_w, box_x = int(W * 0.84), (W - int(W * 0.84)) // 2
    box_y = int(H * 0.30 if mode == "shorts" else H * 0.18)
    outer_box_h = int(title_size * 1.9)
    inner_box_h = outer_box_h - 40
    outer = Image.new("RGBA", (box_w, outer_box_h), (255, 200, 20, 255))
    inner = Image.new("RGBA", (box_w - 40, inner_box_h), (0, 0, 0, 255))
    combined.paste(outer, (box_x, box_y), outer)
    combined.paste(inner, (box_x + 20, box_y + 20), inner)
    t_x, t_y = box_x + 50, box_y + 30
    glow_text(combined, (t_x, t_y), title_text, font_title,
              (255, 255, 255, 255), (255, 120, 20, 180), 18)
    sub_text = random.choice([
        "Pro Coding Hack", "AI Code Tips",
        "Fast Setup Trick", "Smart Dev Workflow"
    ])
    draw_outlined_text(combined, (t_x, t_y + int(title_size * 1.1)),
                       sub_text, font_sub, (255, 220, 80, 255), (0, 0, 0, 220), 2)
    btn_w, btn_h = btn_size
    bx, by = W - btn_w - 90, H - btn_h - 90
    btn = Image.new("RGBA", (btn_w, btn_h), (220, 30, 30, 255))
    btn = ImageOps.expand(btn, border=6, fill=(20, 20, 20))
    combined.paste(btn, (bx, by), btn)
    draw_outlined_text(combined, (bx + 40, by + btn_h // 6),
                       "Subscribe ▶", font_btn, (255, 255, 255, 255), (0, 0, 0, 220), 2)
    flare = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(flare)
    fx, fy = box_x + box_w - 60, box_y - 80
    for r, alpha in [(220, 40), (140, 30), (80, 15)]:
        fdraw.ellipse([fx - r, fy - r, fx + r, fy + r], fill=(255, 200, 60, alpha))
    combined = Image.alpha_composite(combined, flare)
    combined = combined.convert("RGB")
    out_dir = Path("Generated_Thumbnails")
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"pro_thumbnail_{mode}_{Path(video_file).stem}.jpg"
    combined.save(out_file, quality=95)
    print(f"✅ Thumbnail created → {out_file}")

if __name__ == "__main__":
    video = input("🎥 Enter video file name (with extension): ").strip()
    if not Path(video).exists():
        print("❌ File not found.")
        sys.exit(1)
    mode = input("📱 Thumbnail for (shorts / long): ").strip().lower()
    if mode not in ("shorts", "long"):
        mode = "long"
    make_pro_thumbnail(Path(video), mode, title_text="Must Watch for Coders")
