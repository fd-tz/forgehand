"""R80：DSH skill L2 安装与提示词注入。"""
from src.harness import dsh_skills


def test_install_and_prompt(tmp_path):
    folder = tmp_path / ".dsh" / "skills" / "demo"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: demo\n---\n\n按步骤执行。",
        encoding="utf-8")
    data = dsh_skills.install(tmp_path, str(folder / "SKILL.md"))
    assert data["name"] == "demo-skill"
    assert dsh_skills.listing(tmp_path)[0]["id"] == data["id"]
    text = dsh_skills.prompt(tmp_path, [data["id"]])
    assert "按步骤执行" in text
