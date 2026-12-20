"""Photos used by the theme (owner: Demir Demirtaş).

All photos are from Unsplash and free to use under the Unsplash License (https://unsplash.com/license).
They are kept in the project, in app/static/photos/, so the demo does not depend on the internet.
`python scripts/download_photos.py` (re)downloads them. If a file is missing, the photo is loaded
from the Unsplash image CDN instead; if that fails too, pages fall back to a warm background colour.

Events have no picture of their own in the database, so an event shows the photo of its category.
"""
import os

from flask import current_app, url_for

CDN = "https://images.unsplash.com/photo-{id}?auto=format&fit=crop&w={w}&q=70"
LOCAL_WIDTH = 1400          # width of the files in app/static/photos/

# name -> (Unsplash photo id, photographer, photo page)
PHOTOS = {
    "welcome":    ("1429962714451-bb934ecdc4ec", "Anthony Delanoix", "https://unsplash.com/photos/hzgs56Ze49s"),
    "crowd":      ("1501386761578-eac5c94b800a", "Nicholas Green", "https://unsplash.com/photos/nPz8akkUmDI"),
    "Concert":    ("1470229722913-7c0e2dbbafd3", "Yvette de Wit", "https://unsplash.com/photos/NYrVisodQ2M"),
    "Festival":   ("1533174072545-7a4b6ad7a6c3", "Danny Howe", "https://unsplash.com/photos/bn-D2bCvpik"),
    "Theatre":    ("1509143382-48811e579888", "Greg Rakozy", "https://unsplash.com/photos/BPHpeEbC0Xk"),
    "Workshop":   ("1632819506620-cc0f984af43a", "Toa Heftiba", "https://unsplash.com/photos/qtkeIDsgrLg"),
    "Exhibition": ("1741263756012-73b77ca9f21c", "Berat Bozkurt", "https://unsplash.com/photos/g5LNJ9QysBg"),
    "Stand-up":   ("1527224857830-43a7acc85260", "Tim Mossholder", "https://unsplash.com/photos/imlD5dbcLM4"),
    "Sports":     ("1596460658047-1826d5921c56", "Capstone Events", "https://unsplash.com/photos/4oK5BlObZXg"),
    "Conference": ("1492538368677-f6e0afe31dcc", "Mikael Kristenson", "https://unsplash.com/photos/3aVlWP-7bg8"),
    "Cinema":     ("1650476110251-be9128fb1e40", "Chase Yi", "https://unsplash.com/photos/JPHbizxVQVQ"),
    "Networking": ("1675716921224-e087a0cca69a", "M ACCELERATOR", "https://unsplash.com/photos/yTsy3PYFPtc"),
    "Literature": ("1763497397285-a557a7c8d8b7", "Esra Afşar", "https://unsplash.com/photos/0rR440BdXUY"),
}
FALLBACK = "crowd"


def file_name(name):
    """File of a photo in app/static/photos/, e.g. 'Stand-up' -> 'stand-up.jpg'."""
    return name.lower() + ".jpg"


def photo_url(name, w=800):
    """Address of a theme photo or of a category's photo; unknown names get the crowd photo.
    The local copy is used when it exists, otherwise the Unsplash CDN at width `w`."""
    if name not in PHOTOS:
        name = FALLBACK
    local = os.path.join(current_app.static_folder, "photos", file_name(name))
    if os.path.exists(local):
        return url_for("static", filename="photos/" + file_name(name))
    return CDN.format(id=PHOTOS[name][0], w=w)


def photo_credits():
    """(subject, photographer, page) for the credits list."""
    return [(name, who, page) for name, (_, who, page) in PHOTOS.items()]
