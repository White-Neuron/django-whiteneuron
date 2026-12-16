"""#110: the Image model's Pillow pipeline (EXIF orientation, resize, JPEG/PNG encode).

``_derivative_url`` swallows every exception and returns None, so a Pillow upgrade that
breaks an API used here would only show up as missing thumbnails: these tests make it fail.
"""
import shutil
import tempfile
from io import BytesIO

from django.test import TestCase, override_settings
from PIL import Image as PILImage

from .models import MAX_SIZE, THUMBNAIL_SIZE, Image, handle_orientation, save_pilimage_to_imagefield

EXIF_ORIENTATION = 0x0112


def rotated_photo(width=2000, height=1000):
    """A landscape image whose EXIF says "rotate 90° clockwise" (Orientation 6)."""
    img = PILImage.new("RGB", (width, height), "red")
    exif = img.getexif()
    exif[EXIF_ORIENTATION] = 6
    buffer = BytesIO()
    img.save(buffer, format="JPEG", exif=exif.tobytes())
    buffer.seek(0)
    return PILImage.open(buffer)


class ImagePipelineTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        settings = override_settings(MEDIA_ROOT=self.media)
        settings.enable()
        self.addCleanup(settings.disable)

    def open_field(self, field):
        with field.open("rb") as fh, PILImage.open(fh) as img:
            img.load()
            return img.format, img.size

    def test_handle_orientation_applies_exif(self):
        img = handle_orientation(rotated_photo())
        self.assertEqual(img.size, (1000, 2000))

    def test_saved_image_is_rotated_resized_and_has_derivatives(self):
        image = Image()
        image.set_image_from_pilimage(rotated_photo(), fname="photo.jpg")
        image.refresh_from_db()

        self.assertEqual(self.open_field(image.image), ("JPEG", (640, 1280)))
        self.assertEqual(self.open_field(image.preview), ("JPEG", (640, 1280)))
        fmt, (width, height) = self.open_field(image.thumbnail)
        self.assertEqual(fmt, "JPEG")
        self.assertEqual(max(width, height), max(THUMBNAIL_SIZE))
        self.assertLess(width, height)  # still portrait
        self.assertTrue(image.getImgThumbnailUrl())
        self.assertEqual((image.width(), image.height()), (640, 1280))

    def test_png_name_keeps_png_and_alpha(self):
        image = Image()
        img = PILImage.new("RGBA", (300, 200), (0, 0, 255, 128))
        save_pilimage_to_imagefield(img, image.image, new_name="logo.png", save=False)
        with image.image.open("rb") as fh, PILImage.open(fh) as saved:
            saved.load()
            self.assertEqual((saved.format, saved.mode, saved.size), ("PNG", "RGBA", (300, 200)))

    def test_small_image_is_not_upscaled(self):
        image = Image()
        save_pilimage_to_imagefield(PILImage.new("RGB", (100, 50)), image.image,
                                    max_size=MAX_SIZE, new_name="small.jpg", save=False)
        self.assertEqual(self.open_field(image.image), ("JPEG", (100, 50)))
