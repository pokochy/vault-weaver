"""Offline unit tests for the pure-code core (no network, no LLM, no notion-client).

Run with `pytest` or directly: `python tests/test_core.py`. Only PyYAML is required.
"""

import os
import pathlib
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from vaultweaver import cache as cachemod  # noqa: E402
from vaultweaver import config, content_map, digest, frontmatter  # noqa: E402
from vaultweaver.notion import NotionClient, safe_filename, safe_name  # noqa: E402


def _client():
    c = object.__new__(NotionClient)  # avoid constructing the real Notion API client
    c.assets_subdir = "_assets"
    return c


def test_config_load_and_env_interpolation():
    os.environ["NOTION_TOKEN"] = "secret-xyz"
    cfg = config.load_config(str(REPO / "config.example.yaml"))
    assert cfg.notion.token == "secret-xyz"
    assert cfg.notion.roots[0].name == "Docs"
    assert cfg.wiki.assets_subdir == "_assets"
    assert cfg.llm.content_map is True


def test_frontmatter_roundtrip():
    fm = frontmatter.build(title="Hello", notion_url="https://n/abc", tags=["a", "b"])
    back, body = frontmatter.split(frontmatter.dump(fm) + "\nbody text\n")
    assert back["title"] == "Hello" and back["tags"] == ["a", "b"]
    assert body.strip() == "body text"
    assert frontmatter.merge_tags(["a"], ["a", "c"]) == ["a", "c"]


def test_frontmatter_crlf_preserved():
    crlf = "---\r\ntitle: X\r\ntags:\r\n- keep\r\n---\r\nbody\r\n"
    fm, body = frontmatter.split(crlf)
    assert fm.get("tags") == ["keep"]
    assert body.strip() == "body"


def test_notion_block_rendering():
    c = _client()
    blocks = [
        {"type": "heading_1", "heading_1": {"rich_text": [{"type": "text", "plain_text": "Title", "annotations": {}}]}},
        {"type": "paragraph", "paragraph": {"rich_text": [
            {"type": "text", "plain_text": "bold", "annotations": {"bold": True}},
            {"type": "text", "plain_text": " and ", "annotations": {}},
            {"type": "text", "plain_text": "link", "annotations": {}, "href": "https://x"},
        ]}},
        {"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"type": "text", "plain_text": "item1", "annotations": {}}]}},
        {"type": "numbered_list_item", "numbered_list_item": {"rich_text": [{"type": "text", "plain_text": "first", "annotations": {}}]}},
        {"type": "numbered_list_item", "numbered_list_item": {"rich_text": [{"type": "text", "plain_text": "second", "annotations": {}}]}},
        {"type": "code", "code": {"language": "python", "rich_text": [{"type": "text", "plain_text": "x=1", "annotations": {}}]}},
    ]
    md = c._render(blocks, [], [])
    assert "# Title" in md
    assert "**bold**" in md and "[link](https://x)" in md
    assert "- item1" in md
    assert "1. first" in md and "2. second" in md
    assert "```python\nx=1\n```" in md


def test_child_page_and_external_media():
    c = _client()
    child_pages, assets = [], []
    blocks = [
        {"type": "child_page", "id": "pageid123", "child_page": {"title": "Sub Page"}},
        {"type": "image", "image": {"type": "external", "external": {"url": "https://img/x.png"}}},
    ]
    md = c._render(blocks, child_pages, assets)
    assert child_pages == ["pageid123"]
    assert "[[Sub Page]]" in md
    assert "![](https://img/x.png)" in md


def test_safe_filename_traversal_guard():
    assert safe_name("a/b:c?") == "a-b-c"
    assert safe_filename("..") == "asset"
    assert safe_filename("....") == "asset"
    assert safe_filename(".env") == "env"
    assert safe_filename("photo.png") == "photo.png"


def test_asset_names_are_hash_unique():
    c = _client()
    # different pages (fresh lists) -> same file maps to the same name (sharing _assets is safe)
    a, b = [], []
    assert c._asset_name("https://s3/abc/image.png?sig=1", a) == c._asset_name("https://s3/abc/image.png?sig=2", b)
    # same page, two different files sharing a basename -> different names (no overwrite)
    lst = []
    n1 = c._asset_name("https://s3/abc/image.png", lst)
    lst.append({"url": "x", "name": n1})
    n2 = c._asset_name("https://s3/def/image.png", lst)
    assert n1 != n2
    assert n1.endswith(".png") and "-" in n1


def test_content_map_build_and_idempotent():
    os.environ.setdefault("NOTION_TOKEN", "x")
    cfg = config.load_config(str(REPO / "config.example.yaml"))
    with tempfile.TemporaryDirectory() as td:
        wiki = pathlib.Path(td)
        frontmatter.write(wiki / "Docs" / "Setup.md", frontmatter.build(title="Setup Guide"), "# Setup Guide\nFirst line about setup.")
        frontmatter.write(wiki / "Docs" / "API.md", frontmatter.build(title="API"), "Reference for the API endpoints.")
        cpath = wiki / "cache.json"
        c = cachemod.Cache.load(cpath)
        n = content_map.build_content_map(wiki, cfg.llm, c, "_assets", use_llm=False)
        readme = (wiki / "README.md").read_text(encoding="utf-8")
        assert n == 2
        assert content_map.MARK_START in readme and content_map.MARK_END in readme
        assert "### Docs" in readme
        assert "[Setup Guide](<Docs/Setup.md>)" in readme
        assert "First line about setup." in readme
        content_map.build_content_map(wiki, cfg.llm, cachemod.Cache.load(cpath), "_assets", use_llm=False)
        readme2 = (wiki / "README.md").read_text(encoding="utf-8")
        assert readme.count(content_map.MARK_START) == readme2.count(content_map.MARK_START) == 1


def test_digest_template():
    assert digest._template(["Docs/Setup.md", "Docs/API.md"]).startswith("sync 2 change(s):")


def test_cache_tolerates_non_dict_json():
    with tempfile.TemporaryDirectory() as td:
        cp = pathlib.Path(td) / "c.json"
        cp.write_text("[]", encoding="utf-8")
        c = cachemod.Cache.load(cp)
        assert c.get("anything") is None
        c.update("k", "v")
        c.save()


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"[ok] {fn.__name__}")
    print(f"\nALL {len(fns)} TESTS PASSED")
