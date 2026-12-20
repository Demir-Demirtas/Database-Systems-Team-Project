"""Download the theme photos into app/static/photos/ so the app works without internet.

Run once from the project folder (needs internet):  python scripts/download_photos.py
The list of photos is in app/photos.py. All are free to use under the Unsplash License.
"""
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.photos import CDN, LOCAL_WIDTH, PHOTOS, file_name  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "app", "static", "photos")


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, (photo_id, who, _) in PHOTOS.items():
        target = os.path.join(OUT, file_name(name))
        url = CDN.format(id=photo_id, w=LOCAL_WIDTH).replace("auto=format", "fm=jpg")
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
        with open(target, "wb") as f:
            f.write(data)
        print(f"{file_name(name):18} {len(data) // 1024:5} KB  (photo by {who})")
    print(f"Saved {len(PHOTOS)} photos to app/static/photos/")


if __name__ == "__main__":
    main()
