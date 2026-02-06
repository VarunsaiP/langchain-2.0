import cloudinary
import cloudinary.uploader
import os
from dotenv import load_dotenv

load_dotenv()

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)

def upload_image(file_path):
    res = cloudinary.uploader.upload(
        file_path,
        resource_type="image"
    )
    return res["secure_url"]   
print("Cloud:", os.getenv("CLOUDINARY_CLOUD_NAME"))
print("Key:", os.getenv("CLOUDINARY_API_KEY"))
print("Secret:", os.getenv("CLOUDINARY_API_SECRET"))
