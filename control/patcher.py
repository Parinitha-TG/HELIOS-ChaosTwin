
import difflib
import os
import shutil
import tempfile
from pathlib import Path

from control.validator import (
    validate_syntax,
    validate_security,
    validate_patch_scope,
)


def _validate_shadow_path(file_path: str, shadow_root: str) -> Path:
    """Ensure the target exists inside the Shadow Twin."""

    root = Path(shadow_root).resolve(strict=True)
    target = Path(file_path).resolve(strict=True)

    if not root.is_dir():
        raise ValueError("Shadow Twin path must be a directory.")

    try:
        target.relative_to(root)
    except ValueError:
        raise ValueError(
            "Blocked: file is outside the Shadow Twin directory."
        )

    if not target.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    return target


def create_backup(file_path: str, shadow_root: str) -> Path:
    """Create a backup without overwriting an existing backup."""

    source = _validate_shadow_path(file_path, shadow_root)

    backup = source.with_suffix(source.suffix + ".backup")

    if backup.exists():
        raise FileExistsError(
            f"Backup already exists: {backup}. "
            "Preserve it before creating another backup."
        )

    shutil.copy2(source, backup)

    return backup


def generate_diff(
    original_content: str,
    patched_content: str
) -> str:
    """Generate a unified diff between original and patched code."""

    diff = difflib.unified_diff(
        original_content.splitlines(keepends=True),
        patched_content.splitlines(keepends=True),
        fromfile="original",
        tofile="patched",
    )

    return "".join(diff)


def rollback(
    shadow_root: str,
    file_path: str,
    backup_file: str
) -> str:
    """Restore a Shadow Twin file from its own backup."""

    target = _validate_shadow_path(file_path, shadow_root)
    backup = _validate_shadow_path(backup_file, shadow_root)

    expected_backup = target.with_suffix(
        target.suffix + ".backup"
    )

    if backup != expected_backup:
        raise ValueError("Backup does not belong to the target file.")

    if backup.is_symlink():
        raise ValueError("Symbolic-link backups are not allowed.")

    shutil.copy2(backup, target)

    return "Rollback completed successfully."


def _atomic_write(target: Path, content: str) -> None:
    """
    Write through a temporary file and replace the target atomically
    on the same filesystem.
    """

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)

        os.replace(temporary_path, target)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _apply_patch_unchecked(
    shadow_root: str,
    file_path: str,
    patched_content: str
) -> str:
    """Apply already-validated code inside the Shadow Twin."""

    target = _validate_shadow_path(file_path, shadow_root)

    backup = create_backup(str(target), shadow_root)

    try:
        _atomic_write(target, patched_content)

        return f"Patch applied successfully. Backup: {backup}"

    except Exception:
        rollback(shadow_root, str(target), str(backup))
        raise


def apply_validated_patch(
    shadow_root: str,
    file_path: str,
    patched_content: str,
    allowed_function: str
) -> str:
    """Validate proposed code before applying it to the Shadow Twin."""

    target = _validate_shadow_path(file_path, shadow_root)
    candidate_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".py",
            dir=target.parent,
            delete=False,
        ) as candidate:
            candidate.write(patched_content)
            candidate_path = Path(candidate.name)

        valid, message = validate_syntax(str(candidate_path))
        if not valid:
            raise ValueError(f"Syntax validation failed: {message}")

        valid, message = validate_security(str(candidate_path))
        if not valid:
            raise ValueError(f"Security validation failed: {message}")

        valid, message = validate_patch_scope(
            str(target),
            str(candidate_path),
            allowed_function,
        )
        if not valid:
            raise ValueError(f"Scope validation failed: {message}")

        return _apply_patch_unchecked(
            shadow_root,
            str(target),
            patched_content,
        )

    finally:
        if candidate_path is not None:
            candidate_path.unlink(missing_ok=True)
