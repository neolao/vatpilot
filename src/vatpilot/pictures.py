"""Pictures of the part and its supports: four Blender views, a contact sheet and the printer thumbnail."""

import tempfile
import zipfile
from pathlib import Path

import trimesh
from PIL import Image, ImageDraw, ImageFont

from vatpilot import holes
from vatpilot.orientation import Zone, object_frame
from vatpilot.tools import blender, run

RENDER_SCRIPT = Path(__file__).parent / "blender" / "render.py"
ZONES_SCRIPT = Path(__file__).parent / "blender" / "zones.py"
ZONE_VIEWS = [
    ("front", "Front (-y)"),
    ("right", "Right (+x)"),
    ("back", "Back (+y)"),
    ("left", "Left (-x)"),
    ("top", "Top (+z)"),
    ("below", "Below (-z)"),
]
KEEP_CLEAR_COLOUR = "0.9,0.1,0.1"
FEW_SUPPORTS_COLOUR = "0.1,0.75,0.2"
MEDIUM_TIPS_COLOUR = "0.2,0.4,0.95"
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


def _spheres(zones: list[str]) -> trimesh.Trimesh:
    spheres = []
    for text in zones:
        zone = Zone.parse(text)
        sphere = trimesh.creation.icosphere(subdivisions=3, radius=zone.radius)
        sphere.apply_translation(zone.centre)
        spheres.append(sphere)
    return trimesh.util.concatenate(spheres)


def _in_object_frame(part: Path) -> trimesh.Trimesh:
    if part.suffix == ".3mf":
        return holes.object_mesh(part)
    return object_frame(trimesh.load(part, force="mesh"))


def draw_zones(
    part: Path, picture: Path, keep_clear: list[str], few_supports: list[str], medium_tips: list[str]
) -> None:
    """The part in the object frame, keep-clear zones in red, few-supports in green, medium tips in blue, six sides."""
    mesh = _in_object_frame(part)
    with tempfile.TemporaryDirectory(prefix=".vatpilot.", dir=picture.parent) as directory:
        work = Path(directory)
        mesh.export(work / "part.stl")
        command = [blender(), "-b", "--python", str(ZONES_SCRIPT), "--", str(work / "view"), str(work / "part.stl")]
        for name, zones, colour in (
            ("clear", keep_clear, KEEP_CLEAR_COLOUR),
            ("few", few_supports, FEW_SUPPORTS_COLOUR),
            ("medium", medium_tips, MEDIUM_TIPS_COLOUR),
        ):
            if zones:
                _spheres(zones).export(work / f"{name}.stl")
                command += [str(work / f"{name}.stl"), colour]
        run(command, quiet=True)
        images = [Image.open(work / f"view-{name}.png").convert("RGB") for name, _ in ZONE_VIEWS]
    width, height = images[0].size
    header = 100
    sheet = Image.new("RGB", (3 * width, 2 * height + header), "white")
    drawing = ImageDraw.Draw(sheet)
    font = _font(30)
    for rank, (image, (_, caption)) in enumerate(zip(images, ZONE_VIEWS, strict=True)):
        x = (rank % 3) * width
        y = (rank // 3) * height + header
        sheet.paste(image, (x, y))
        drawing.text((x + 15, y + 10), caption, fill="black", font=font)
    title = f"{part.stem}, object frame\nred: keep clear of supports, green: few supports, blue: medium tips"
    drawing.text((15, 12), title, fill="black", font=font)
    sheet.save(picture)


def add_thumbnail(sl1: Path, front_view: Path) -> None:
    """Puts the front view in the .sl1, where UVtools takes the printer thumbnail from."""
    image = Image.open(front_view).convert("RGB").resize((400, 400), Image.LANCZOS)
    png = sl1.with_suffix(".thumbnail.png")
    image.save(png)
    with zipfile.ZipFile(sl1, "a") as archive:
        archive.write(png, THUMBNAIL)
    png.unlink()
