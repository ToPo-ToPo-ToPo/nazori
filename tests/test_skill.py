"""手順書と例が、今のコマンドとレシピに合っていることを確かめる。"""
import re
from pathlib import Path

import pytest

import nazori
from nazori.cli import build_parser

ROOT = Path(__file__).parent.parent
SKILL = ROOT / "skills" / "nazori" / "SKILL.md"


def test_skill_has_name_and_description():
    text = SKILL.read_text(encoding="utf-8")
    head = text.split("---")[1]
    assert re.search(r"^name: nazori$", head, re.M)
    assert re.search(r"^description: .{20,}", head, re.M)


@pytest.mark.parametrize("path", sorted((ROOT / "skills" / "nazori" / "examples").glob("*.json")), ids=lambda p: p.name)
def test_examples_are_valid(path):
    _, doc = nazori.recipes.load(path)
    assert nazori.recipes.validate(doc) == []


def test_flags_in_skill_exist():
    """手順書に書いたオプションが、本当にコマンドにあるか。"""
    text = SKILL.read_text(encoding="utf-8")
    flags = set(re.findall(r"(--[a-z][a-z-]+)", text))
    known = set()
    parser = build_parser()
    for action in parser._subparsers._group_actions[0].choices.values():  # noqa: SLF001
        for a in action._actions:  # noqa: SLF001
            known.update(a.option_strings)
    known.update({"--project", "--no-sync", "--extra"})  # uv のオプション
    assert flags <= known, sorted(flags - known)
