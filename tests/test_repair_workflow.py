
from pathlib import Path

from control.patcher import apply_validated_patch
from control.verifier import verify_patch


def test_complete_repair_and_automatic_rollback(tmp_path, monkeypatch):
    # 1. Create an isolated Shadow Twin.
    shadow_root = tmp_path / "shadow"
    project_root = shadow_root

    store_folder = shadow_root / "store_app"
    store_folder.mkdir(parents=True)

    target = store_folder / "sample.py"

    original_code = (
        "def get_product():\n"
        "    return 10\n"
    )

    patched_code = (
        "def get_product():\n"
        "    return 20\n"
    )

    target.write_text(original_code, encoding="utf-8")

    # 2. Apply a validated patch.
    patch_message = apply_validated_patch(
        str(shadow_root),
        str(target),
        patched_code,
        "get_product",
    )

    assert "Patch applied successfully" in patch_message
    assert target.read_text(encoding="utf-8") == patched_code

    backup = target.with_suffix(target.suffix + ".backup")
    assert backup.exists()

    # 3. Simulate a failed test run.
    import control.verifier as verifier

    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": False,
            "return_code": 1,
            "stdout": "Simulated test failure",
            "stderr": "",
        },
    )

    # 4. Verify the patch and trigger rollback.
    result = verify_patch(
        str(project_root),
        str(shadow_root),
        str(target),
        str(backup),
    )

    # 5. Confirm rollback restored the original code.
    assert result["success"] is False
    assert result["rollback_attempted"] is True
    assert result["rollback_success"] is True
    assert target.read_text(encoding="utf-8") == original_code
