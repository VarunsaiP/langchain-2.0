# slide_gen.py
import os
import textwrap
import time
import io
import requests
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Pt, Inches

# -------------------------
# Fonts
# -------------------------
def _load_fonts():
    try:
        title = ImageFont.truetype("arialbd.ttf", 40)
        body = ImageFont.truetype("arial.ttf", 28)
        tip = ImageFont.truetype("arial.ttf", 22)
    except Exception:
        title = body = tip = ImageFont.load_default()
    return title, body, tip


# -------------------------
# Header / Footer
# -------------------------
def _draw_header(draw, W, title):
    header_h = 90
    draw.rectangle((0, 0, W, header_h), fill=(37, 99, 235))
    font = ImageFont.load_default()
    text = f"InstaLearn | {title}"
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text(((W - (bbox[2]-bbox[0])) // 2, 30), text, fill="white", font=font)
    return header_h


def _draw_footer(draw, W, H):
    footer_h = 60
    draw.rectangle((0, H-footer_h, W, H), fill=(15, 23, 42))
    font = ImageFont.load_default()
    text = "© InstaLearn | AI Learning Slides"
    bbox = draw.textbbox((0, 0), text, font=font)
    draw.text(((W - (bbox[2]-bbox[0])) // 2, H-footer_h + 20),
              text, fill=(203,213,245), font=font)
    return footer_h


# -------------------------
# SAFE IMAGE RENDER (FIXED)
# -------------------------
def _make_single_image(title_text, lines, tip_text, out_path, size=(1080,1080)):
    W, H = size
    img = Image.new("RGB", (W, H), (255,255,255))
    draw = ImageDraw.Draw(img)

    header_h = _draw_header(draw, W, title_text)
    footer_h = _draw_footer(draw, W, H)
    _, font_body, font_tip = _load_fonts()

    y = header_h + 30
    line_height = 36

    for line in lines:
        wrapped = textwrap.wrap(line, width=60)
        for w in wrapped:
            if y > H - footer_h - 120:
                break
            draw.text((40, y), w, font=font_body, fill=(34,34,34))
            y += line_height
        y += 8  # gap between blocks

    # divider
    draw.line((40, H-footer_h-90, W-40, H-footer_h-90), fill=(230,230,230), width=2)

    # tip
    if tip_text:
        ty = H - footer_h - 60
        for t in textwrap.wrap("Tip: " + tip_text, width=70):
            draw.text((40, ty), t, font=font_tip, fill=(80,80,140))
            ty += 26

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


# -------------------------
# MAIN IMAGE GENERATOR
# -------------------------
def generate_images_from_json(content: dict, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    category = content.get("category", "dsa").lower()

    # -------- APTITUDE --------
    if category == "aptitude":
        return generate_aptitude_slides(content, out_dir)

    # -------- DSA / SE --------
    saved = []
    title = content.get("title", "InstaLearn")

    p1 = os.path.join(out_dir, "slide_1.png")
    _make_single_image(f"{title} — Definition",
                       [content.get("definition", "")],
                       content.get("study_tip", ""),
                       p1)
    saved.append(p1)

    p2 = os.path.join(out_dir, "slide_2.png")
    _make_single_image(f"{title} — Explanation",
                       content.get("topic_explanation", []),
                       content.get("study_tip", ""),
                       p2)
    saved.append(p2)

    p3 = os.path.join(out_dir, "slide_3.png")
    _make_single_image(f"{title} — Code",
                       content.get("code_snippet", "").splitlines(),
                       content.get("study_tip", ""),
                       p3)
    saved.append(p3)

    return saved


# -------------------------
# APTITUDE SLIDES (WORKING)
# -------------------------
def generate_aptitude_slides(content: dict, out_dir: str):
    questions = content.get("questions", [])
    if len(questions) < 5:
        raise ValueError("Need exactly 5 aptitude questions")

    saved = []
    ts = int(time.time() * 1000)
    title = content.get("title", "Aptitude Practice")

    pairs = [(0,1), (2,3)]
    for idx, (i, j) in enumerate(pairs, start=1):
        lines = []
        for qi in (i, j):
            q = questions[qi]
            lines.append(f"Q{qi+1}. {q['q']}")
            for l, opt in zip(["A","B","C","D"], q["options"]):
                lines.append(f"   {l}) {opt}")
            lines.append("")
        outp = os.path.join(out_dir, f"aptitude_{ts}_{idx}.png")
        _make_single_image(f"{title} — Questions", lines, "", outp)
        saved.append(outp)

    # answers slide
    lines = []
    q = questions[4]
    lines.append(f"Q5. {q['q']}")
    for l, opt in zip(["A","B","C","D"], q["options"]):
        lines.append(f"   {l}) {opt}")
    lines.append("")
    lines.append("Answers:")
    for i, q in enumerate(questions):
        lines.append(f"Q{i+1} → {q['answer']}")

    outp = os.path.join(out_dir, f"aptitude_{ts}_3.png")
    _make_single_image(f"{title} — Answers", lines, "", outp)
    saved.append(outp)

    return saved
