
from control.validator import validate_patch_scope


def test_allows_only_approved_function(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "def get_product():\n    return None\n\n"
        "def calculate_total():\n    return 100\n",
        encoding="utf-8"
    )

    patched.write_text(
        "def get_product():\n    return {'cached': True}\n\n"
        "def calculate_total():\n    return 100\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original), str(patched), "get_product"
    )

    assert valid is True


def test_rejects_unexpected_function_change(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "def get_product():\n    return None\n\n"
        "def calculate_total():\n    return 100\n",
        encoding="utf-8"
    )

    patched.write_text(
        "def get_product():\n    return {'cached': True}\n\n"
        "def calculate_total():\n    return 0\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original), str(patched), "get_product"
    )

    assert valid is False


def test_rejects_import_change(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "import math\n"
        "def get_product():\n"
        "    return 10\n",
        encoding="utf-8"
    )

    patched.write_text(
        "import os\n"
        "def get_product():\n"
        "    return 20\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original),
        str(patched),
        "get_product"
    )

    assert valid is False


def test_rejects_class_change(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "class Product:\n"
        "    pass\n"
        "def get_product():\n"
        "    return 10\n",
        encoding="utf-8"
    )

    patched.write_text(
        "class Product:\n"
        "    def delete(self):\n"
        "        pass\n"
        "def get_product():\n"
        "    return 20\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original),
        str(patched),
        "get_product"
    )

    assert valid is False


def test_rejects_function_signature_change(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "def get_product_details(product_id: int):\n"
        "    return 10\n",
        encoding="utf-8"
    )

    patched.write_text(
        "def get_product_details(product_id: str):\n"
        "    return 20\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original),
        str(patched),
        "get_product_details"
    )

    assert valid is False
    assert "signature" in message.lower()


def test_rejects_decorator_change(tmp_path):
    original = tmp_path / "original.py"
    patched = tmp_path / "patched.py"

    original.write_text(
        "@app.get('/products/{product_id}')\n"
        "def get_product_details(product_id):\n"
        "    return 10\n",
        encoding="utf-8"
    )

    patched.write_text(
        "@app.post('/products/{product_id}')\n"
        "def get_product_details(product_id):\n"
        "    return 20\n",
        encoding="utf-8"
    )

    valid, message = validate_patch_scope(
        str(original),
        str(patched),
        "get_product_details"
    )

    assert valid is False
    assert "decorators" in message.lower()
