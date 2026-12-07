
import ast
from pathlib import Path


def _read_python_file(file_path: str):
    """Read and parse a Python file."""
    path = Path(file_path)

    if not path.is_file():
        return None, None, f"File not found: {file_path}"

    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        return source, tree, None

    except SyntaxError as error:
        return None, None, (
            f"Syntax error on line {error.lineno}: {error.msg}"
        )

    except UnicodeDecodeError:
        return None, None, "File is not valid UTF-8 text."

    except OSError as error:
        return None, None, f"Could not read file: {error}"


def validate_syntax(file_path: str) -> tuple[bool, str]:
    """Check whether a Python file has valid syntax."""

    _, tree, error = _read_python_file(file_path)

    if error:
        return False, error

    return True, "Python syntax is valid."


def _get_top_level_functions(tree):
    """Return top-level functions indexed by name."""
    return {
        node.name: ast.dump(node, include_attributes=False)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _get_non_target_structure(tree, allowed_function):
    """
    Capture everything except the approved top-level function.

    Imports, classes, global statements, and other functions
    remain part of the protected structure.
    """
    protected_nodes = []

    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == allowed_function
        ):
            continue

        protected_nodes.append(
            ast.dump(node, include_attributes=False)
        )

    return protected_nodes


def validate_patch_scope(
    original_file: str,
    patched_file: str,
    allowed_function: str
) -> tuple[bool, str]:
    """
    Ensure that only the approved top-level function changes.
    """

    _, original_tree, error = _read_python_file(original_file)

    if error:
        return False, f"Original file: {error}"

    _, patched_tree, error = _read_python_file(patched_file)

    if error:
        return False, f"Patched file: {error}"

    original_functions = _get_top_level_functions(original_tree)
    patched_functions = _get_top_level_functions(patched_tree)



    def get_function_contract(tree, function_name):
        """Capture the signature and decorators of a function."""

        for node in tree.body:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function_name
            ):
                return {
                    "signature": ast.dump(
                        node.args,
                        include_attributes=False
                    ),
                    "return_annotation": (
                        ast.dump(node.returns, include_attributes=False)
                        if node.returns is not None
                        else None
                    ),
                    "decorators": [
                        ast.dump(decorator, include_attributes=False)
                        for decorator in node.decorator_list
                    ],
                    "type_comment": node.type_comment,
                    "type_params": [
                        ast.dump(param, include_attributes=False)
                        for param in getattr(node, "type_params", [])
                    ],
                }

        return None

    original_contract = get_function_contract(
        original_tree, allowed_function
    )

    patched_contract = get_function_contract(
        patched_tree, allowed_function
    )

    if original_contract != patched_contract:
        return False, (
            "Patch modified the approved function's signature, "
            "return annotation, or decorators."
        )

    if allowed_function not in original_functions:
        return False, (
            f"Approved function '{allowed_function}' "
            "not found in original file."
        )

    if allowed_function not in patched_functions:
        return False, (
            f"Approved function '{allowed_function}' "
            "missing from patched file."
        )

    original_protected = _get_non_target_structure(
        original_tree, allowed_function
    )

    patched_protected = _get_non_target_structure(
        patched_tree, allowed_function
    )

    if original_protected != patched_protected:
        return False, (
            "Patch modified code outside the approved function."
        )

    return True, f"Only '{allowed_function}' was modified."


def validate_security(file_path: str) -> tuple[bool, str]:
    """
    Reject selected dangerous Python operations.

    This is a static AST check, not a security sandbox.
    """

    _, tree, error = _read_python_file(file_path)

    if error:
        return False, error

    dangerous_calls = {
        "eval",
        "exec",
        "compile",
        "__import__",
        "breakpoint",
    }

    dangerous_modules = {
        "subprocess",
        "ctypes",
        "importlib",
        "multiprocessing",
    }

    dangerous_attributes = {
        "system",
        "popen",
        "remove",
        "unlink",
        "rmdir",
    }

    for node in ast.walk(tree):

        # Check dangerous direct function calls.
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in dangerous_calls:
                    return False, (
                        f"Prohibited function call: {node.func.id}"
                    )

            # Check selected dangerous attribute calls.
            if isinstance(node.func, ast.Attribute):
                if node.func.attr in dangerous_attributes:
                    return False, (
                        f"Prohibited operation: {node.func.attr}"
                    )

        # Check imports.
        if isinstance(node, ast.Import):
            for alias in node.names:
                module = alias.name.split(".")[0]

                if module in dangerous_modules:
                    return False, (
                        f"Prohibited module import: {module}"
                    )

        if isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".")[0]

            if module in dangerous_modules:
                return False, (
                    f"Prohibited module import: {module}"
                )

    return True, "Security validation passed."
