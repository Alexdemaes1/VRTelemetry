import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

from PIL import Image

from gallery import (
    UploadError, audio_format, delete_upload, gallery_state, normalize_image, save_upload, select,
    select_poster, uploaded_file, uploaded_image_path,
)

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64


def png_bytes(size=(4, 4)) -> bytearray:
    source = BytesIO()
    with Image.new("RGB", size, "#ff00aa") as image:
        image.save(source, format="PNG")
    return bytearray(source.getvalue())


class GalleryTestCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {"XR_POSTER_STATE_FILE": str(Path(directory.name) / "selection.json")})
        env.start()
        self.addCleanup(env.stop)


class GalleryUploadTests(GalleryTestCase):
    def test_gallery_starts_empty_without_preset_images(self):
        self.assertEqual(gallery_state(), {
            "posters": [], "selected_id": None,
            "scare_images": [], "scare_image_id": None,
            "scare_sounds": [], "scare_sound_id": None,
            "music": [],
        })

    def test_uploaded_photo_survives_selection_and_restore(self):
        with Image.new("RGB", (1600, 900), "#a83bf2") as photo:
            exif = photo.getexif()
            exif[274] = 6  # Cámara girada 90 grados.
            source = BytesIO()
            photo.save(source, format="JPEG", exif=exif)

        uploaded = save_upload(bytearray(source.getvalue()), quote(r"..\otra\Mi cartel aéreo.jpg"))
        poster_id = uploaded["uploaded_id"]
        poster, = uploaded["posters"]
        self.assertEqual((poster["id"], poster["title"]), (poster_id, "Mi cartel aéreo"))
        self.assertIsNone(uploaded["selected_id"])
        with Image.open(uploaded_image_path(poster_id)) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (720, 1280)))
            self.assertEqual(len(image.getexif()), 0)

        select_poster(poster_id)
        self.assertEqual(gallery_state()["selected_id"], poster_id)
        select_poster(None)
        self.assertIsNone(gallery_state()["selected_id"])

    def test_jumpscare_and_music_uploads_are_independent(self):
        image_id = save_upload(png_bytes(), "susto.png", "scare_image")["uploaded_id"]
        sound_id = save_upload(bytearray(WAV), "grito.wav", "scare_sound")["uploaded_id"]
        first = save_upload(bytearray(MP3), "Tema%201.mp3", "music")["uploaded_id"]
        second = save_upload(bytearray(MP3), "Tema 2.mp3", "music")["uploaded_id"]

        state = select({"scare_image_id": image_id, "scare_sound_id": sound_id})
        self.assertEqual((state["scare_image_id"], state["scare_sound_id"]), (image_id, sound_id))
        self.assertEqual(state["posters"], [])
        self.assertEqual([track["id"] for track in state["music"]], [first, second])
        self.assertEqual(state["music"][0]["title"], "Tema 1")
        self.assertTrue(state["scare_sounds"][0]["url"].endswith(f"/scare_sound/{sound_id}.wav"))
        self.assertEqual(uploaded_file("scare_sound", sound_id, "wav")[1], "audio/wav")
        self.assertIsNone(uploaded_file("scare_sound", sound_id, "mp3"))

        # Cambiar una selección no toca las demás.
        self.assertEqual(select({"scare_sound_id": None})["scare_image_id"], image_id)

    def test_deleting_a_selected_upload_clears_its_selection(self):
        image_id = save_upload(png_bytes(), "susto.png", "scare_image")["uploaded_id"]
        select({"scare_image_id": image_id})
        state = delete_upload("scare_image", image_id)
        self.assertEqual((state["scare_images"], state["scare_image_id"]), ([], None))
        with self.assertRaises(LookupError):
            delete_upload("scare_image", image_id)
        with self.assertRaises(LookupError):
            delete_upload("scare_image", "../selection.json")

    def test_rejects_unknown_selection_fields_and_items(self):
        with self.assertRaises(ValueError):
            select({"music": None})
        with self.assertRaises(ValueError):
            select({"selected_id": "upload-" + "0" * 32})

    def test_rejects_inactive_formats_and_excessive_dimensions(self):
        with self.assertRaises(UploadError):
            normalize_image(bytearray(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"))
        with patch("gallery.MAX_IMAGE_PIXELS", 10), self.assertRaises(UploadError):
            normalize_image(png_bytes())

    def test_audio_is_recognised_by_its_header(self):
        self.assertEqual(audio_format(MP3), "mp3")
        self.assertEqual(audio_format(b"\xff\xfb\x90\x00"), "mp3")
        self.assertEqual(audio_format(WAV), "wav")
        self.assertEqual(audio_format(b"OggS\x00"), "ogg")
        self.assertEqual(audio_format(b"\x00\x00\x00\x20ftypM4A "), "m4a")
        with self.assertRaises(UploadError):
            audio_format(b"<html>no soy audio</html>")
        with self.assertRaises(UploadError):
            save_upload(png_bytes(), "imagen.png", "music")


if __name__ == "__main__":
    unittest.main()
