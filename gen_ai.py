# gen_ai.py (robust, final - safe model-call attempts)
import os
import json
import re
import typing as t

# prefer importing google.generativeai if available; it's optional in dev
try:
    import google.generativeai as genai
except Exception:
    genai = None

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

# Configure API if available and key present
if genai and GEMINI_API_KEY:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
    except Exception:
        # ignore configuration errors; we'll still use fallback behavior
        pass

# -------------------------
# PROMPT (universal) - braces escaped for .format()
# -------------------------
DSA_KEYWORDS = [
    "array", "linked list", "stack", "queue", "tree", "graph",
    "sorting", "searching", "recursion", "heap",
    "binary tree", "bst", "hashmap", "algorithm"
]



PROMPT_TEMPLATE = """
You are an expert DSA tutor.
Your output must be STRICT JSON only.
Do NOT include any text outside the JSON.

Generate educational content for the topic: "{topic}"

OUTPUT JSON MUST HAVE THESE KEYS:

{{
  "title": "",
  "definition": "",
  "definition_example": "",
  "topic_explanation": [],
  "code_snippet": "",
  "study_tip": "",

  "diagram_dot": "",
  "inorder": "",
  "preorder": "",
  "postorder": "",
  "bfs": "",
  "dfs": "",

  "pixabay_candidates": []
}}

IMPORTANT RULES:

1. Always fill:
   - title
   - definition (2–3 simple lines)
   - definition_example (1 short example)
   - topic_explanation (3–5 simple points)
   - code_snippet (8–12 clean lines)
   - study_tip (one friendly line)

2. TREE-TOPIC RULE:
   Only produce a DOT diagram AND traversal orders when the topic
   is a tree-based concept such as:
   Binary Tree, BST, AVL, Heap, Segment Tree, Trie, Red-Black Tree.

   If it IS a tree topic:
       - diagram_dot must be valid Graphviz DOT.
       - Use circular nodes only.
       - Include parent → child edges.
       - Fill inorder / preorder / postorder / bfs / dfs.

   If NOT a tree topic:
       - diagram_dot = ""
       - inorder = preorder = postorder = bfs = dfs = ""

3. PIXABAY CANDIDATES (new):
   - Provide **pixabay_candidates** as an array (max 3 items).
   - Each item should be either:
       a) a direct Pixabay image URL (best), **or**
       b) a concise, practical search query phrase suitable for Pixabay (e.g. "binary tree diagram", "linked list illustration").
   - If you are NOT confident a returned URL is a real Pixabay URL, return a search-query phrase instead (this avoids hallucinated links).
   - The field must be an array (may be empty if none appropriate).

4. Formatting rules:
   - No markdown, no backticks, no emojis.
   - topic_explanation: 3–5 short points.
   - code_snippet: simple & clean.
   - diagram_dot: raw DOT only.

Return ONLY the JSON object.
"""

# -------------------------
# Safe JSON extraction + normalization
# -------------------------
def _extract_json_from_text(text: str) -> t.Dict:
    """
    Robustly extract JSON object from model output text.
    Returns a Python dict (parsed JSON) or raises ValueError.
    """
    if text is None:
        raise ValueError("No text to parse")

    # 1) Basic strip of leading/trailing whitespace
    cleaned = text.strip()

    # 2) If the whole cleaned string is valid JSON, parse directly
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    # 3) Try to find the first balanced {...} block with regex (greedy)
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        candidate = match.group(0)
        try:
            return json.loads(candidate)
        except Exception:
            # attempt some light fixes
            fixed = _attempt_quick_json_fixes(candidate)
            try:
                return json.loads(fixed)
            except Exception:
                pass

    raise ValueError("Failed to extract JSON from model output")

def _attempt_quick_json_fixes(s: str) -> str:
    """
    Try very limited, safe string fixes to make JSON parseable.
    """
    # remove control characters
    s2 = re.sub(r"[\x00-\x1f]", "", s)

    # remove trailing commas before closing brace/bracket: ,}
    s2 = re.sub(r",\s*}", "}", s2)
    s2 = re.sub(r",\s*]", "]", s2)

    return s2

def _normalize_content(d: dict) -> dict:
    """
    Ensure the returned dict contains all required keys with sane defaults,
    trim whitespace from string fields, and ensure traversal fields are empty
    when diagram_dot is empty.
    """
    required_keys = [
        "title", "definition", "definition_example", "topic_explanation",
        "code_snippet", "study_tip",
        "diagram_dot", "inorder", "preorder", "postorder", "bfs", "dfs",
        "pixabay_candidates"
    ]

    out = {}
    for k in required_keys:
        val = d.get(k) if isinstance(d, dict) else None

        if k == "topic_explanation":
            if isinstance(val, list):
                out[k] = [str(x).strip() for x in val if str(x).strip()]
            elif isinstance(val, str) and val.strip():
                parts = re.split(r"\r?\n|;|\•|\-|\*|\n", val)
                out[k] = [p.strip() for p in parts if p.strip()]
            else:
                out[k] = []
        elif k == "pixabay_candidates":
            # normalize to list of strings
            if isinstance(val, (list, tuple)):
                out[k] = [str(x).strip() for x in val if str(x).strip()][:3]
            elif isinstance(val, str) and val.strip():
                # if model returned a single string, split heuristically by newline or semicolon
                parts = re.split(r"\r?\n|;|\||,", val)
                out[k] = [p.strip() for p in parts if p.strip()][:3]
            else:
                out[k] = []
        else:
            out[k] = (str(val).strip() if val is not None else "")

    # If diagram_dot is empty, clear traversal fields
    if not out.get("diagram_dot"):
        out["inorder"] = ""
        out["preorder"] = ""
        out["postorder"] = ""
        out["bfs"] = ""
        out["dfs"] = ""

    # Limit lengths for safety
    out["title"] = out["title"][:100]
    out["definition"] = out["definition"][:2000]
    out["definition_example"] = out["definition_example"][:600]
    out["code_snippet"] = out["code_snippet"][:3000]
    out["study_tip"] = out["study_tip"][:200]
    # pixabay_candidates limited to 3 items already

    return out

# -------------------------
# Main generation function (robust calling for different genai SDK shapes)
# -------------------------
def generate_dsa_content(topic: str, model_name: str = None, max_tokens: int = 512) -> dict:
    """
    Generate DSA content for a given topic.
    Returns a normalized dict with the required keys.
    Raises RuntimeError on model call failure.
    """
    if not topic or not str(topic).strip():
        raise ValueError("topic required")
    

# ---- DSA topic validation START ----
    topic_lower = topic.lower()
    is_dsa = any(keyword in topic_lower for keyword in DSA_KEYWORDS)

    if not is_dsa:
     return {
        "error": "Entered topic is not related to Data Structures and Algorithms."
    }
# ---- DSA topic validation END ----


    model = model_name or GEMINI_MODEL
    prompt = PROMPT_TEMPLATE.format(topic=topic.strip())

    # If API key not present or genai not available: fallback dummy content
    if not GEMINI_API_KEY or genai is None:
        dummy = {
            "title": topic.strip(),
            "definition": f"{topic} is a DSA concept used in examples.",
            "definition_example": "Example: small example for the concept.",
            "topic_explanation": ["Short point one", "Short point two", "Short point three"],
            "code_snippet": "/* Example C code */\nint main(){return 0;}",
            "diagram_dot": "",
            "inorder": "",
            "preorder": "",
            "postorder": "",
            "bfs": "",
            "dfs": "",
            "study_tip": "Practice small examples daily.",
            # Provide safe search-query suggestions (no API required). These will feed slide_gen.
            "pixabay_candidates": [
                f"{topic} diagram",
                f"{topic} illustration",
                f"{topic} concept diagram"
            ]
        }
        return _normalize_content(dummy)

    raw_text = None
    try:
        if genai is None:
            raise RuntimeError("google.generativeai library not available in this environment.")

        # Option 1: top-level genai.generate(...) if present
        if getattr(genai, "generate", None):
            resp = genai.generate(model=model, prompt=prompt, max_output_tokens=max_tokens, temperature=0.15)
            raw_text = getattr(resp, "text", str(resp))

        else:
            # Option 2+: use GenerativeModel and try multiple call signatures
            GenerativeModel = getattr(genai, "GenerativeModel", None)
            if not GenerativeModel:
                raise RuntimeError("google.generativeai has neither generate() nor GenerativeModel available.")

            gm = GenerativeModel(model)

            resp = None
            last_exc = None

            # Attempt A: gm.generate_content(prompt) positional
            try:
                if hasattr(gm, "generate_content"):
                    try:
                        resp = gm.generate_content(prompt)
                        raw_text = getattr(resp, "text", str(resp))
                    except TypeError as e:
                        last_exc = e
            except Exception as e:
                last_exc = e

            # Attempt B: gm.generate_content(request_obj) where request_obj is a dict
            if resp is None and hasattr(gm, "generate_content"):
                try:
                    request_obj = {"prompt": prompt, "max_output_tokens": max_tokens, "temperature": 0.15}
                    resp = gm.generate_content(request_obj)
                    raw_text = getattr(resp, "text", str(resp))
                except Exception as e:
                    last_exc = e

            # Attempt C: gm.generate(...) with keyword or positional
            if resp is None and hasattr(gm, "generate"):
                try:
                    try:
                        resp = gm.generate(prompt=prompt, max_output_tokens=max_tokens, temperature=0.15)
                    except TypeError:
                        # positional fallback
                        resp = gm.generate(prompt)
                    raw_text = getattr(resp, "text", str(resp))
                except Exception as e:
                    last_exc = e

            # Attempt D: final fallback to top-level genai.generate if available
            if resp is None and getattr(genai, "generate", None):
                try:
                    resp = genai.generate(model=model, prompt=prompt, max_output_tokens=max_tokens, temperature=0.15)
                    raw_text = getattr(resp, "text", str(resp))
                except Exception as e:
                    last_exc = e

            if raw_text is None and last_exc:
                raise last_exc

            if raw_text is None:
                raise RuntimeError("Unable to obtain model response text via tried call patterns.")

    except Exception as e:
        raise RuntimeError(f"Gemini model call failed: {e}")

    # Extract JSON from raw text robustly
    try:
        parsed = _extract_json_from_text(raw_text)
    except Exception as e:
        snippet = raw_text.strip()[:1000] if raw_text else "<no output>"
        raise RuntimeError(f"Failed to parse model JSON output: {e}\nModel output (truncated):\n{snippet}")

    # Normalize and ensure all keys exist and are safe
    normalized = _normalize_content(parsed)
    return normalized

def generate_aptitude_content(topic: str, model_name: str = None, max_tokens: int = 512) -> dict:
    """
    Generate Aptitude questions (5 questions).
    Returns structured JSON required by slide_gen.
    """
    prompt = f"""
You are an aptitude question generator.

Return STRICT JSON only.
Do NOT include any explanation outside JSON.

Generate 5 aptitude questions on the topic: "{topic}"

JSON FORMAT:
{{
  "category": "aptitude",
  "title": "Aptitude Practice",
  "questions": [
    {{
      "q": "",
      "options": ["", "", "", ""],
      "answer": ""
    }}
  ]
}}

RULES:
- Exactly 5 questions
- Each question must have exactly 4 options
- answer must match one option exactly
"""

    if not GEMINI_API_KEY or genai is None:
        # fallback (important)
        return {
            "category": "aptitude",
            "title": "Aptitude Practice",
            "questions": [
                {
                    "q": "What is 20% of 150?",
                    "options": ["20", "25", "30", "35"],
                    "answer": "30"
                },
                {
                    "q": "Average of 10 and 20?",
                    "options": ["10", "15", "20", "25"],
                    "answer": "15"
                },
                {
                    "q": "12 × 8 = ?",
                    "options": ["84", "92", "96", "108"],
                    "answer": "96"
                },
                {
                    "q": "Square root of 144?",
                    "options": ["10", "11", "12", "14"],
                    "answer": "12"
                },
                {
                    "q": "If x = 5, find 2x + 3",
                    "options": ["10", "11", "12", "13"],
                    "answer": "13"
                }
            ]
        }

    model = model_name or GEMINI_MODEL
    gm = genai.GenerativeModel(model)
    resp = gm.generate_content(prompt)
    print("🔥 APTITUDE AI CALLED FOR:", topic)
    raw_text = getattr(resp, "text", str(resp))
    return _extract_json_from_text(raw_text)

# -------------------------
# If run as script -> quick local test
# -------------------------
if __name__ == "__main__":
    print("Running local test (no API).")
    sample = generate_dsa_content("Binary Search")
    print(json.dumps(sample, indent=2))
