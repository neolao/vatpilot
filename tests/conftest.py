import zipfile
from pathlib import Path

import pytest
import trimesh

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def box_project(tmp_path: Path) -> Path:
    """A minimal PrusaSlicer project holding a 20 x 10 x 6 mm box, as `vatpilot prepare` would write it."""
    box = trimesh.creation.box(extents=(20, 10, 6))
    vertices = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in box.vertices + (50, 30, 3))
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in box.faces)
    model = (
        '<model><resources><object id="1"><mesh><vertices>'
        f"{vertices}</vertices><triangles>{triangles}</triangles></mesh></object></resources>"
        '<build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 50 30 0"/></build></model>'
    )
    project = tmp_path / "box.3mf"
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("3D/3dmodel.model", model)
    return project
