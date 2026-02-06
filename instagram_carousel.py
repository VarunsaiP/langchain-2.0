import os
import time
import requests
from dotenv import load_dotenv
from cloudinary_upload import upload_image



load_dotenv()

IG_USER_ID = os.getenv("IG_USER_ID")
IG_TOKEN = os.getenv("IG_LONG_LIVED_TOKEN")

BASE_URL = "https://graph.facebook.com/v19.0"
MAX_CAROUSEL_IMAGES = 10  # Instagram limit


def chunks(lst, size):
    for i in range(0, len(lst), size):
        yield lst[i:i + size]


def wait_until_ready(media_id, timeout=60):
    """Wait until Instagram finishes processing a media container"""
    start = time.time()
    while time.time() - start < timeout:
        r = requests.get(
            f"{BASE_URL}/{media_id}",
            params={
                "fields": "status_code",
                "access_token": IG_TOKEN
            }
        )
        status = r.json().get("status_code")
        if status == "FINISHED":
            return True
        time.sleep(2)
    return False


def post_carousel_from_folder(slides_folder, caption_base):
    images = sorted([
        f for f in os.listdir(slides_folder)
        if f.lower().endswith((".png", ".jpg", ".jpeg"))
    ])

    if not images:
        return {"ok": False, "error": "No images found"}

    results = []

    for idx, batch in enumerate(chunks(images, MAX_CAROUSEL_IMAGES), start=1):
        children_ids = []

        # -----------------------------
        # STEP 1: CREATE CHILD MEDIA
        # -----------------------------
        for img in batch:
            local_path = os.path.join(slides_folder, img)
            image_url = upload_image(local_path)


            r = requests.post(
                f"{BASE_URL}/{IG_USER_ID}/media",
                data={
                    "image_url": image_url,
                    "is_carousel_item": "true",
                    "access_token": IG_TOKEN
                }
            )

            if r.status_code != 200:
                return {
                    "ok": False,
                    "step": "child_create",
                    "detail": r.text
                }

            media_id = r.json()["id"]

            # 🔥 WAIT UNTIL IMAGE IS READY
            if not wait_until_ready(media_id):
                return {
                    "ok": False,
                    "step": "media_not_ready",
                    "media_id": media_id
                }

            children_ids.append(media_id)
            time.sleep(1)

        caption = f"{caption_base} (Part {idx})"

        # -----------------------------
        # STEP 2: CREATE CAROUSEL
        # -----------------------------
        r = requests.post(
            f"{BASE_URL}/{IG_USER_ID}/media",
            data={
                "media_type": "CAROUSEL",
                "children": ",".join(children_ids),
                "caption": caption,
                "access_token": IG_TOKEN
            }
        )

        if r.status_code != 200:
            return {
                "ok": False,
                "step": "carousel_create",
                "detail": r.text
            }

        carousel_id = r.json()["id"]

        # 🔥 WAIT UNTIL CAROUSEL IS READY
        if not wait_until_ready(carousel_id):
            return {
                "ok": False,
                "step": "carousel_not_ready",
                "carousel_id": carousel_id
            }

        # -----------------------------
        # STEP 3: PUBLISH
        # -----------------------------
        r = requests.post(
            f"{BASE_URL}/{IG_USER_ID}/media_publish",
            data={
                "creation_id": carousel_id,
                "access_token": IG_TOKEN
            }
        )

        if r.status_code != 200:
            return {
                "ok": False,
                "step": "publish",
                "detail": r.text
            }

        results.append(r.json())
        time.sleep(8)

    return {"ok": True, "posts": results}
