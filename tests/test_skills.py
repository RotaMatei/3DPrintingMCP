"""Skills stay small and separate, so that only the one in use fills the conversation."""

import re
from pathlib import Path

import pytest
from mcp import Client

from print_prep.server import server

SKILLS = sorted((Path(__file__).parents[1] / "skills").iterdir())


@pytest.mark.parametrize("folder", SKILLS, ids=lambda p: p.name)
def test_skill_is_short_and_its_links_work(folder):
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    assert len(text) < 3200 and re.search(rf"^name: {folder.name}$", text, re.M)
    assert len(re.search(r"^description: (.*)$", text, re.M)[1]) < 340  # this part is in every conversation
    linked = set(re.findall(r"\]\((references/[^)]+)\)", text))
    assert linked == {p.relative_to(folder).as_posix() for p in folder.glob("references/*")}


async def test_skills_name_real_tools():
    async with Client(server) as client:
        tools = {t.name for t in (await client.list_tools()).tools}
    text = "".join(p.read_text(encoding="utf-8") for f in SKILLS for p in f.rglob("*.md"))
    named = set(re.findall(r"`([a-z]+_[a-z_]+)[`(]", text))
    verbs = ("set_", "load_", "inspect_", "render_", "check_", "repair_", "assign_", "optimize_", "slice_", "export_", "arrange_", "edit_", "smooth_", "split_", "add_", "make_", "design_", "revise_")
    assert {n for n in named if n.startswith(verbs)} <= tools
