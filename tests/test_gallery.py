import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

from PIL import Image

from gallery import (
    POSTERS, PosterImageError, gallery_state, normalize_image, save_upload, select_poster,
    uploaded_image_path,
)


class GalleryUploadTests(unittest.TestCase):
    def test_uploaded_photo_survives_selection_and_restore(self):
        with TemporaryDirectory() as directory, patch.dict(
            os.environ, {"XR_POSTER_STATE_FILE": str(Path(directory) / "selection.json")},
        ):
            initial = select_poster(POSTERS[0]["id"])
            with Image.new("RGB", (1600, 900), "#a83bf2") as photo:
                exif = photo.getexif()
                exif[274] = 6  # Cámara girada 90 grados.
                source = BytesIO()
                photo.save(source, format="JPEG", exif=exif)

            uploaded = save_upload(bytearray(source.getvalue()), quote(r"..\otra\Mi cartel aéreo.jpg"))
            poster_id = uploaded["uploaded_id"]
            poster, = [poster for poster in uploaded["posters"] if poster["id"] == poster_id]
            self.assertEqual(poster["title"], "Mi cartel aéreo")
            self.assertEqual(uploaded["selected_id"], initial["selected_id"])
            self.assertEqual(len(uploaded["posters"]), len(POSTERS) + 1)
            with Image.open(uploaded_image_path(poster_id)) as image:
                self.assertEqual((image.format, image.size), ("WEBP", (720, 1280)))
                self.assertEqual(len(image.getexif()), 0)

            select_poster(poster_id)
            self.assertEqual(gallery_state()["selected_id"], poster_id)
            select_poster(None)
            self.assertEqual(gallery_state(), {"posters": uploaded["posters"], "selected_id": None})

    def test_rejects_inactive_formats_and_excessive_dimensions(self):
        with self.assertRaises(PosterImageError):
            normalize_image(bytearray(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"))
        source = BytesIO()
        with Image.new("RGB", (4, 4)) as image:
            image.save(source, format="PNG")
        with patch("gallery.MAX_IMAGE_PIXELS", 10), self.assertRaises(PosterImageError):
            normalize_image(bytearray(source.getvalue()))
