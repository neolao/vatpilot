"""Pictures of the part and its supports: four Blender views, a contact sheet and the printer thumbnail."""

import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from vatpilot.tools import blender, run

RENDER_SCRIPT = Path(__file__).parent / "blender" / "render.py"
VIEWS = [("front", "Front"), ("side", "Side"), ("back", "Back"), ("below", "Below (3/4)")]
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
# Read by UVtools from the .sl1: the image shown on the printer screen. Without it, UVtools draws a top view of
# the layers.
THUMBNAIL = "thumbnail/thumbnail400x400.png"


def render(part_stl: Path, supports_stl: Path, prefix: Path) -> None:
    run(
        [blender(), "-b", "--python", str(RENDER_SCRIPT), "--", str(part_stl), str(supports_stl), str(prefix)],
        quiet=True,
    )


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default(size)


def contact_sheet(prefix: Path, title: str, output: Path) -> None:
    images = [Image.open(f"{prefix}-{name}.png").convert("RGB") for name, _ in VIEWS]
    width, height = images[0].size
    sheet = Image.new("RGB", (2 * width, 2 * height + 60), "white")
    drawing = ImageDraw.Draw(sheet)
    font = _font(34)
    for rank, (image, (_, caption)) in enumerate(zip(images, VIEWS, strict=True)):
        x = (rank % 2) * width
        y = (rank // 2) * height + 60
        sheet.paste(image, (x, y))
        drawing.text((x + 20, y + 10), caption, fill="black", font=font)
    drawing.text((20, 12), f"{title} — yellow: part, blue: supports", fill="black", font=font)
    sheet.save(output)


def add_thumbnail(sl1: Path, front_view: Path) -> None:
    """Puts the front view in the .sl1, where UVtools takes the printer thumbnail from."""
    image = Image.open(front_view).convert("RGB").resize((400, 400), Image.LANCZOS)
    png = sl1.with_suffix(".thumbnail.png")
    image.save(png)
    with zipfile.ZipFile(sl1, "a") as archive:
        archive.write(png, THUMBNAIL)
    png.unlink()
