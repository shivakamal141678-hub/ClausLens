import io, os, glob
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat

def _font(size):
    hits = sorted(glob.glob("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"))
    return ImageFont.truetype(hits[0], size) if hits else ImageFont.load_default()

def _wrap(d, text, font, width):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if d.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines

def overlay_pdf(img, fields, values, user=None):
    img = img.convert("RGB")
    W, H = img.size
    d = ImageDraw.Draw(img)
    photo_file = f"users/{user}.photo.png" if user else None
    for f, v in zip(fields, values):
        box = f.get("box")
        if isinstance(box, (list, tuple)) and box and isinstance(box[0], (list, tuple)):
            box = box[0]
        if not box or len(box) != 4:
            continue
        y0, x0, y1, x1 = box
        if max(box) <= 1.5:
            y0, x0, y1, x1 = [b * 1000 for b in box]
        left, top = x0 * W / 1000, y0 * H / 1000
        w, h = (x1 - x0) * W / 1000, (y1 - y0) * H / 1000
        if h < H * 0.025:
            top = max(0, top + h - H * 0.025)
            h = H * 0.025
        if w < 5:
            continue
        if f.get("type") == "photo" or "photo" in str(f.get("field_en", "")).lower():
            if photo_file and os.path.exists(photo_file):
                p = ImageOps.fit(Image.open(photo_file), (int(w), int(h)))
                img.paste(p, (int(left), int(top)))
            continue
        v = str(v) if v else ""
        if not v:
            continue
        # hide printed placeholder text, only on light backgrounds
        rect = (int(left) + 3, int(top) + 3, int(left + w) - 3, int(top + h * 0.85))
        if rect[2] - rect[0] > 4 and rect[3] - rect[1] > 4:
            if ImageStat.Stat(img.crop(rect).convert("L")).median[0] > 225:
                d.rectangle(rect, fill=(255, 255, 255))
        start = max(10, int(min(h * 0.55, W * 0.022)))
        size = start
        font = _font(size)
        while size > start * 0.6 and d.textlength(v, font=font) > w - 8:
            size -= 1
            font = _font(size)
        if d.textlength(v, font=font) <= w - 8:
            d.text((left + 4, top + h * 0.42), v, fill=(0, 0, 0), font=font, anchor="lm")
        else:
            lines = _wrap(d, v, font, w - 8)
            while size > 8 and len(lines) * size * 1.2 > h:
                size -= 1
                font = _font(size)
                lines = _wrap(d, v, font, w - 8)
            y = top + 3
            for ln in lines:
                d.text((left + 4, y), ln, fill=(0, 0, 0), font=font, anchor="la")
                y += size * 1.2
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150)
    return buf.getvalue(), img
