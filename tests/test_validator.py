
from control.validator import validate_syntax


def test_valid_python_file(tmp_path):
    file = tmp_path / "valid.py"
    file.write_text("x = 10\nprint(x)\n", encoding="utf-8")

    valid, message = validate_syntax(str(file))

    assert valid is True


def test_invalid_python_file(tmp_path):
    file = tmp_path / "invalid.py"
    file.write_text("def hello(\n", encoding="utf-8")

    valid, message = validate_syntax(str(file))

    assert valid is False


def test_missing_file():
    valid, message = validate_syntax("missing_file.py")

    assert valid is False
