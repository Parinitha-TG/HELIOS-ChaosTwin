
import pytest

from control.patcher import (
    create_backup,
    apply_validated_patch,
    generate_diff,
    rollback,
)


def make_shadow_file(tmp_path):
    shadow = tmp_path / "shadow"
    app = shadow / "store_app"
    app.mkdir(parents=True)

    file = app / "sample.py"
    file.write_text("x = 10\n", encoding="utf-8")

    return shadow, file


def test_create_backup(tmp_path):
    shadow, file = make_shadow_file(tmp_path)

    backup = create_backup(str(file), str(shadow))

    assert backup.exists()
    assert backup.read_text(encoding="utf-8") == "x = 10\n"



def test_apply_patch(tmp_path):
    shadow, file = make_shadow_file(tmp_path)

    original = (
        "def get_product():\n"
        "    return None\n\n"
        "def calculate_total():\n"
        "    return 100\n"
    )

    patched = (
        "def get_product():\n"
        "    return {'cached': True}\n\n"
        "def calculate_total():\n"
        "    return 100\n"
    )

    file.write_text(original, encoding="utf-8")

    result = apply_validated_patch(
        str(shadow),
        str(file),
        patched,
        "get_product"
    )

    assert file.read_text(encoding="utf-8") == patched
    assert "Patch applied successfully" in result



def test_generate_diff():
    diff = generate_diff("x = 10\n", "x = 20\n")

    assert "-x = 10" in diff
    assert "+x = 20" in diff


def test_rollback(tmp_path):
    shadow, file = make_shadow_file(tmp_path)

    backup = create_backup(str(file), str(shadow))
    file.write_text("x = 20\n", encoding="utf-8")

    result = rollback(str(shadow), str(file), str(backup))

    assert file.read_text(encoding="utf-8") == "x = 10\n"
    assert result == "Rollback completed successfully."



def test_rejects_invalid_syntax(tmp_path):
    shadow, file = make_shadow_file(tmp_path)

    file.write_text(
        "def get_product():\n    return None\n",
        encoding="utf-8"
    )

    invalid_patch = "def get_product(\n"

    with pytest.raises(ValueError, match="Syntax validation failed"):
        apply_validated_patch(
            str(shadow),
            str(file),
            invalid_patch,
            "get_product"
        )

    # Original file must remain unchanged.
    assert file.read_text(encoding="utf-8") == (
        "def get_product():\n    return None\n"
    )


def test_rejects_unapproved_function_change(tmp_path):
    shadow, file = make_shadow_file(tmp_path)

    original = (
        "def get_product():\n"
        "    return None\n\n"
        "def calculate_total():\n"
        "    return 100\n"
    )

    patched = (
        "def get_product():\n"
        "    return {'cached': True}\n\n"
        "def calculate_total():\n"
        "    return 0\n"
    )

    file.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="Scope validation failed"):
        apply_validated_patch(
            str(shadow),
            str(file),
            patched,
            "get_product"
        )

    assert file.read_text(encoding="utf-8") == original


def test_backup_does_not_overwrite_existing_backup(tmp_path):
    shadow_root, target = make_shadow_file(tmp_path)

    backup = create_backup(str(target), str(shadow_root))
    original_backup_content = backup.read_text(encoding="utf-8")

    import pytest

    with pytest.raises(FileExistsError):
        create_backup(str(target), str(shadow_root))

    assert backup.read_text(encoding="utf-8") == original_backup_content


def test_atomic_write_replaces_file(tmp_path):
    from control.patcher import _atomic_write

    shadow_root, target = make_shadow_file(tmp_path)

    _atomic_write(target, "def sample():\n    return 20\n")

    assert target.read_text(encoding="utf-8") == (
        "def sample():\n    return 20\n"
    )
