
from control.validator import validate_security


def test_allows_safe_code(tmp_path):
    file = tmp_path / "safe.py"
    file.write_text(
        "def get_product(product_id):\n"
        "    return {'id': product_id}\n",
        encoding="utf-8"
    )

    valid, message = validate_security(str(file))

    assert valid is True


def test_rejects_eval(tmp_path):
    file = tmp_path / "unsafe.py"
    file.write_text("result = eval('2 + 2')", encoding="utf-8")

    valid, message = validate_security(str(file))

    assert valid is False


def test_rejects_subprocess_import(tmp_path):
    file = tmp_path / "unsafe.py"
    file.write_text("import subprocess", encoding="utf-8")

    valid, message = validate_security(str(file))

    assert valid is False

