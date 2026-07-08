from xcode_agent.config import ProductInitializer


def test_init_force_refreshes_generated_templates_without_backup(tmp_path):
    initializer = ProductInitializer(tmp_path)
    initializer.initialize()

    result = initializer.initialize(force=True)

    assert not (tmp_path / "XCODE.md.bak").exists()
    assert {file_result.status for file_result in result.files} == {"overwritten_template"}


def test_init_does_not_modify_source_test_doc_or_unknown_files(tmp_path):
    source = tmp_path / "src" / "app.py"
    test_file = tmp_path / "tests" / "test_app.py"
    docs = tmp_path / "docs" / "README.md"
    unknown = tmp_path / ".xcode-agent" / "custom.toml"
    for path in [source, test_file, docs, unknown]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"original {path.name}\n", encoding="utf-8")

    ProductInitializer(tmp_path).initialize(force=True)

    assert source.read_text(encoding="utf-8") == "original app.py\n"
    assert test_file.read_text(encoding="utf-8") == "original test_app.py\n"
    assert docs.read_text(encoding="utf-8") == "original README.md\n"
    assert unknown.read_text(encoding="utf-8") == "original custom.toml\n"


def test_init_rejects_missing_workspace_root(tmp_path):
    missing = tmp_path / "missing"

    try:
        ProductInitializer(missing).initialize()
    except FileNotFoundError as exc:
        assert "Workspace root does not exist" in str(exc)
    else:
        raise AssertionError("Expected missing root to fail")
