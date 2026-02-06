# app.py (combined + generate_slides) — final corrected version
import os
import json
import time
import textwrap
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, url_for, render_template_string
import google.generativeai as genai
import httpx
from PIL import Image, ImageDraw, ImageFont
from werkzeug.utils import secure_filename
from instagram_carousel import post_carousel_from_folder
from flask import session, redirect
from gen_ai import generate_dsa_content, generate_aptitude_content



# load env first
load_dotenv()

# local modules (must be in same folder)
from gen_ai import generate_dsa_content
import slide_gen

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "instalearn_secret")

def admin_required():
    if not session.get("admin_logged_in"):
        return redirect("/login")


# request logger
@app.before_request
def log_request_info():
    try:
        print(f"[REQ] {request.method} {request.path} qs={request.query_string!r} content_length={request.content_length}")
    except Exception:
        pass

# --- Directories ---
GENERATED_DIR = os.path.join("static", "generated")
SLIDES_DIR = os.path.join("static", "slides")
os.makedirs(GENERATED_DIR, exist_ok=True)
os.makedirs(SLIDES_DIR, exist_ok=True)

# --- Config from env ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
IG_USER_ID = os.getenv("IG_USER_ID")
IG_TOKEN = os.getenv("IG_LONG_LIVED_TOKEN")
DEFAULT_IMAGE_URL = os.getenv("DEFAULT_IMAGE_URL", "https://via.placeholder.com/1080x1080.png?text=InstaLearn")

# configure genai if key present
if GEMINI_API_KEY:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
    except Exception:
        # will still work with gen_ai.py fallback if no key
        pass

# -------------------------
# Existing caption + image helper (kept)
# -------------------------
def build_prompt(category: str, topic: str) -> str:
    base = (
        "You are an assistant that outputs STRICT JSON only with keys: caption and study_tip.\n"
        "caption: an Instagram-ready caption (max 2200 chars). study_tip: one short study tip (one sentence).\n"
    )
    if category == "dsa":
        extra = "Topic is a Data Structures & Algorithms concept. Include a concise explanation and a tiny example if helpful. "
    elif category == "aptitude":
        extra = "Topic is an Aptitude or reasoning concept. Include a short trick or quick method. "
    else:
        extra = "Topic is a Software Engineering concept. Provide a concise explanation and a practical tip. "

    example = '{"caption":"Binary Search — ...", "study_tip":"Practice on sorted arrays."}\n\n'
    return f"{base}{extra}Now create JSON for the following topic.\nTOPIC: {topic}\n\n{example}JSON only."

def generate_post_text(category: str, topic: str):
    """
    Generate caption + study_tip using Gemini in a compatibility-safe way.
    Tries genai.generate(...) first (older style), then falls back to
    genai.GenerativeModel(...) with generate_content() or generate().
    If no API key present, returns a safe dummy.
    """
    prompt = build_prompt(category, topic)

    if not GEMINI_API_KEY:
        # fallback dummy when no API key configured
        return {"caption": f"[DUMMY - {category.upper()}] {topic}: short explanation.", "study_tip": "Practice daily for 20 minutes."}

    text = None

    # 1) Try genai.generate (old-style API)
    try:
        resp = genai.generate(model=GEMINI_MODEL, prompt=prompt, max_output_tokens=512, temperature=0.2)
        text = resp.text if hasattr(resp, "text") else str(resp)
    except Exception as e_generate:
        # 2) Try new-style API: GenerativeModel
        try:
            gm = genai.GenerativeModel(GEMINI_MODEL)

            if hasattr(gm, "generate_content"):
                resp = gm.generate_content(prompt)
                text = resp.text if hasattr(resp, "text") else str(resp)

            elif hasattr(gm, "generate"):
                resp = gm.generate(prompt=prompt)
                text = resp.text if hasattr(resp, "text") else str(resp)

            else:
                raise RuntimeError("GenerativeModel has no generate_content() or generate()")
        except Exception as e_gm:
            raise RuntimeError(f"Gemini generation failed (generate: {e_generate}; GenerativeModel: {e_gm})")

    # Try parsing JSON
    try:
        return json.loads(text)
    except Exception:
        import re
        m = re.search(r"\{[\s\S]*\}", text or "")
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass

        # last fallback → place raw text
        return {"caption": (text or "").strip(), "study_tip": ""}


def make_image_from_text(caption: str, study_tip: str, topic: str):
    """
    Create a 1080x1080 PNG image with caption and study-tip text.
    Returns the relative URL path to the saved image.
    """
    W, H = 1080, 1080
    background = (255, 255, 255)
    img = Image.new("RGB", (W, H), color=background)
    draw = ImageDraw.Draw(img)

    # fonts: try a system ttf, otherwise fallback to default
    try:
        font_title = ImageFont.truetype("arial.ttf", 42)
        font_body = ImageFont.truetype("arial.ttf", 28)
        font_tip = ImageFont.truetype("arial.ttf", 24)
    except Exception:
        font_title = ImageFont.load_default()
        font_body = ImageFont.load_default()
        font_tip = ImageFont.load_default()

    # Title area
    title = topic if topic else "InstaLearn"
    draw.text((40, 40), title, fill=(20, 20, 20), font=font_title)

    # Wrap caption text into multiple lines
    wrapper = textwrap.TextWrapper(width=45)
    caption_lines = wrapper.wrap(caption or "")

    y = 120
    for line in caption_lines[:15]:  # limit number of lines
        draw.text((40, y), line, fill=(40, 40, 40), font=font_body)
        y += 38

    # draw a separator
    draw.line((40, y + 8, W - 40, y + 8), fill=(230, 230, 230), width=2)
    y += 24

    # study tip
    tip_lines = textwrap.wrap("Tip: " + (study_tip or ""), width=60)
    for line in tip_lines[:5]:
        draw.text((40, y), line, fill=(80, 80, 160), font=font_tip)
        y += 32

    # small footer
    footer = "InstaLearn — generated"
    draw.text((40, H - 40), footer, fill=(150, 150, 150), font=font_tip)

    # save file
    ts = int(time.time() * 1000)
    filename = f"gen_{ts}.png"
    path = os.path.join(GENERATED_DIR, filename)
    img.save(path, format="PNG")
    return f"/static/generated/{filename}"

# -------------------------
# Main routes
# -------------------------
@app.route("/", methods=["GET", "POST"])
def index():
    check = admin_required()
    if check:
        return check

    """
    Home page: serves index.html on GET.
    Also accepts POST (many frontends send POST to / when user clicks a button in preview).
    If POST carries a 'topic' (JSON or form), treat it as a slide-generation request
    and delegate to the same logic used by /api/generate_slides.
    """
    if request.method == "GET":
        return render_template("index.html")

    # ---- POST handling ----
    # try JSON first, then form
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {"topic": request.form.get("topic", ""), "format": request.form.get("format", "images")}

    topic = (payload.get("topic") or "").strip()
    fmt = payload.get("format", "images")

    # if no topic, return helpful message (prevents 405)
    if not topic:
        return jsonify({
            "ok": False,
            "error": "No topic provided in POST to '/'. Provide JSON {topic, format:'images'|'pptx'} or use /api/generate_slides.",
            "note": "For preview in browser, you can POST {topic:'Linked List', format:'images'}"
        }), 400

    # generate content (reuse same generate_dsa_content)
    try:
        content = generate_dsa_content(topic)
    except Exception as e:
        return jsonify({"ok": False, "error": f"content gen failed: {str(e)}"}), 500

    ts = int(time.time() * 1000)
    safe = secure_filename(topic.replace(" ", "_"))[:40]

    if fmt == "images":
        out_dir = os.path.join(SLIDES_DIR, f"{safe}_{ts}")
        os.makedirs(out_dir, exist_ok=True)
        try:
            saved_paths = slide_gen.generate_images_from_json(content, out_dir)
            urls = []
            for p in saved_paths:
                rel = os.path.relpath(p).replace(os.path.sep, "/")
                if not rel.startswith("static/"):
                    rel = "static/" + rel
                urls.append("/" + rel)
            return jsonify({"ok": True, "format": "images", "files": urls, "content": content})
        except Exception as e:
            return jsonify({"ok": False, "error": f"slide gen failed: {str(e)}"}), 500

    elif fmt == "pptx":
        out_file = os.path.join(SLIDES_DIR, f"{safe}_{ts}.pptx")
        try:
            saved = slide_gen.generate_pptx_from_json(content, out_file)
            rel = os.path.relpath(saved).replace(os.path.sep, "/")
            if not rel.startswith("static/"):
                rel = "static/" + rel
            url = "/" + rel
            return jsonify({"ok": True, "format": "pptx", "file": url, "content": content})
        except Exception as e:
            return jsonify({"ok": False, "error": f"pptx gen failed: {str(e)}"}), 500
    else:
        return jsonify({"ok": False, "error": "invalid format"}), 400

# -------------------------
# API: generate image (used by index.html preview)
# -------------------------
@app.route("/api/generate_image", methods=["GET", "POST"])
def api_generate_image():
    # Helpful GET debug when opened in browser
    if request.method == "GET":
        return jsonify({
            "ok": True,
            "note": "POST JSON {category, topic} to this endpoint to generate an image.",
            "example": {"category": "dsa", "topic": "Binary Search"}
        })

    # POST: accept JSON or form
    data = request.get_json(silent=True) or {}
    category = data.get("category") or request.form.get("category") or "dsa"
    topic = (data.get("topic") or request.form.get("topic") or "").strip()

    if not topic:
        return jsonify({"ok": False, "error": "topic required"}), 400

    # 1) generate caption & study tip (uses your generate_post_text helper)
    try:
        generated = generate_post_text(category, topic)
        caption = generated.get("caption", "")
        study_tip = generated.get("study_tip", "")
    except Exception as e:
        return jsonify({"ok": False, "error": f"Generation failed: {str(e)}"}), 500

    # 2) create image locally
    try:
        img_url = make_image_from_text(caption, study_tip, topic)
    except Exception as e:
        return jsonify({"ok": False, "error": f"Image creation failed: {str(e)}"}), 500

    return jsonify({"ok": True, "image_url": img_url, "caption": caption, "study_tip": study_tip})

@app.route("/api/generate_slides", methods=["POST"])
def api_generate_slides():

    check = admin_required()
    if check:
        return check

    payload = request.get_json() or {}
    print("DEBUG payload:", payload)

    topic = (payload.get("topic") or "").strip()
    category = payload.get("category", "dsa")
    fmt = payload.get("format", "images")

    if not topic:
        return jsonify({"ok": False, "error": "topic required"}), 400

    # 1️⃣ Generate content
    try:
        if category == "aptitude":
         content = generate_aptitude_content(topic)
        else:
          content = generate_dsa_content(topic)
          content["category"] = "dsa"   # ✅ ADD THIS LINE


    except Exception as e:
        return jsonify({"ok": False, "error": f"content gen failed: {str(e)}"}), 500

    ts = int(time.time() * 1000)
    safe = secure_filename(topic.replace(" ", "_"))[:40]
    out_dir = os.path.join(SLIDES_DIR, f"{safe}_{ts}")
    os.makedirs(out_dir, exist_ok=True)

    # 2️⃣ Generate slides
    try:
        saved_paths = slide_gen.generate_images_from_json(content, out_dir)


        print("DEBUG saved_paths:", saved_paths, type(saved_paths))

        if not saved_paths:
            return jsonify({"ok": False, "error": "No slides were generated"}), 500

        urls = []
        for p in saved_paths:
            rel = os.path.relpath(p).replace(os.path.sep, "/")
            if not rel.startswith("static/"):
                rel = "static/" + rel
            urls.append("/" + rel)

        return jsonify({
            "ok": True,
            "files": urls,
            "folder": os.path.basename(out_dir),
            "content": content
        })

    except Exception as e:
        return jsonify({"ok": False, "error": f"slide gen failed: {str(e)}"}), 500
 

@app.route("/api/post_slides", methods=["POST"])
def post_slides_to_instagram():

    check = admin_required()
    if check:
        return check

    data = request.get_json()
    folder = data.get("folder")
    topic = data.get("topic", "InstaLearn Slides")

    slides_path = os.path.join("static", "slides", folder)
    public_url = f"http://localhost:8000/static/slides/{folder}"

    result = post_carousel_from_folder(
    slides_folder=slides_path,
    caption_base=f"{topic} – InstaLearn 📘"
)


    return jsonify(result)
# -------------------------
# Gallery route
# -------------------------
@app.route("/gallery")
def gallery():
    """
    Simple gallery UI.
    - ?folder=<foldername> to view a specific folder under static/slides
    - if no folder param provided, the most-recent folder is shown
    """
    # find folder param or most recent folder
    folder = request.args.get("folder", "").strip()
    if not folder:
        # list directories inside SLIDES_DIR and pick newest
        try:
            dirs = [d for d in os.listdir(SLIDES_DIR) if os.path.isdir(os.path.join(SLIDES_DIR, d))]
            if not dirs:
                return "<h3>No generated slides found. Generate some slides first.</h3>"
            dirs.sort(key=lambda d: os.path.getmtime(os.path.join(SLIDES_DIR, d)), reverse=True)
            folder = dirs[0]
        except Exception as e:
            return f"<pre>Error reading slides directory: {e}</pre>"

    folder_path = os.path.join(SLIDES_DIR, folder)
    if not os.path.isdir(folder_path):
        return f"<h3>Folder not found: {folder}</h3>"

    # collect PNG files sorted by name
    imgs = sorted([f for f in os.listdir(folder_path) if f.lower().endswith((".png", ".jpg", ".jpeg"))])
    if not imgs:
        return "<h3>No images in selected folder.</h3>"

    # build URLs for templates
    urls = [url_for('static', filename=f"slides/{folder}/{f}") for f in imgs]

    # simple HTML gallery with prev/next + thumbnails
    html = """
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8">
      <title>Slides Gallery - {{ folder }}</title>
      <style>
        body { font-family: Arial, sans-serif; margin: 20px; background:#f7f7f7 }
        .viewer { max-width:1080px; margin:0 auto; text-align:center; }
        img.main { width:90vw; max-width:1080px; height:auto; border:1px solid #ccc; background:white; padding:8px; }
        .controls { margin-top:10px; }
        button { padding:8px 12px; margin:0 6px; font-size:16px; }
        .thumbs { margin-top:14px; display:flex; gap:8px; justify-content:center; flex-wrap:wrap; }
        .thumbs img { width:120px; height:120px; object-fit:cover; cursor:pointer; border:2px solid transparent; }
        .thumbs img.active { border-color:#2b6cb0; }
        .meta { margin-top:8px; color:#444; }
      </style>
    </head>
    <body>
      <div class="viewer">
        <h2>Slides: {{ folder }}</h2>
        <div>
          <img id="mainImage" class="main" src="{{ urls[0] }}">
        </div>
        <div class="controls">
          <button id="prev">Prev</button>
          <span id="counter">1 / {{ urls|length }}</span>
          <button id="next">Next</button>
        </div>
        <div class="meta">
          <small>Tip: click thumbnails to jump. Use keyboard ← → for navigation.</small>
        </div>
        <div class="thumbs" id="thumbs">
          {% for u in urls %}
            <img data-idx="{{ loop.index0 }}" src="{{ u }}">
          {% endfor %}
        </div>
      </div>

      <script>
        const urls = {{ urls|tojson }};
        let idx = 0;
        const main = document.getElementById('mainImage');
        const counter = document.getElementById('counter');
        const prevBtn = document.getElementById('prev');
        const nextBtn = document.getElementById('next');
        const thumbs = document.getElementById('thumbs');

        function show(i){
          if(i < 0) i = urls.length - 1;
          if(i >= urls.length) i = 0;
          idx = i;
          main.src = urls[idx] + '?t=' + Date.now();
          counter.textContent = (idx+1) + " / " + urls.length;
          // highlight active thumbnail
          document.querySelectorAll('.thumbs img').forEach((el, j)=> {
            el.classList.toggle('active', j === idx);
          });
        }

        prevBtn.onclick = () => show(idx - 1);
        nextBtn.onclick = () => show(idx + 1);

        // thumbnail click
        document.querySelectorAll('.thumbs img').forEach(img=>{
          img.addEventListener('click', e=>{
            show(parseInt(e.currentTarget.dataset.idx));
          });
        });

        // keyboard navigation
        document.addEventListener('keydown', e=>{
          if(e.key === 'ArrowLeft') show(idx - 1);
          if(e.key === 'ArrowRight') show(idx + 1);
        });

        // init
        show(0);
      </script>
    </body>
    </html>
    """
    return render_template_string(html, urls=urls, folder=folder)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        if (
            username == os.getenv("ADMIN_USERNAME") and
            password == os.getenv("ADMIN_PASSWORD")
        ):
            session["admin_logged_in"] = True
            return redirect("/")
        else:
            return render_template("login.html", error="Invalid credentials")

    return render_template("login.html")


# health
@app.route("/health")
def health():
    return jsonify({"ok": True})

# Helpful 405 handler: returns routes and advice instead of default HTML 405 (useful for preview)
@app.errorhandler(405)
def method_not_allowed(e):
    routes = []
    for rule in app.url_map.iter_rules():
        routes.append({"endpoint": rule.rule, "methods": sorted([m for m in rule.methods if m not in ("HEAD", "OPTIONS")])})
    return jsonify({
        "ok": False,
        "error": "Method Not Allowed (405). You tried a method not allowed by the route.",
        "routes": routes,
        "note": "Open the correct route or use the correct HTTP method. Useful to see which endpoints accept GET."
    }), 405

# Debug: print all registered routes at startup
def print_routes():
    print("---- Registered routes ----")
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
        methods = ','.join(sorted([m for m in rule.methods if m not in ("HEAD","OPTIONS")]))
        print(f"{rule.rule}    [{methods}]")
    print("---------------------------")

print_routes()
from instagram_carousel import post_carousel_from_folder



# --------------------
# your routes here
# --------------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# 🔽 THIS MUST BE LAST
if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=8000)

    
