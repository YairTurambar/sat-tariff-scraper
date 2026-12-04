"""Input validation for HS code files."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..models import HsCodeEntry

MIN_HS_LENGTH = 4
MAX_HS_LENGTH = 10
MAX_LINES = 500


class InputValidationError(ValueError):
    pass


@dataclass(slots=True)
class InputValidationResult:
    entries: list[HsCodeEntry]
    duplicate_codes: list[str] = field(default_factory=list)
    suspicious_codes: list[str] = field(default_factory=list)
    total_lines: int = 0



def classify_hs_code(raw_code: str) -> tuple[str, bool, list[str]]:
    normalized = raw_code.strip()
    notes: list[str] = []
    suspicious = False
    if not (normalized.isascii() and normalized.isdigit()):
        suspicious = True
        notes.append("contiene caracteres distintos de los dígitos ASCII 0-9")
    if not (MIN_HS_LENGTH <= len(normalized) <= MAX_HS_LENGTH):
        suspicious = True
        notes.append(f"longitud fuera del intervalo esperado {MIN_HS_LENGTH}-{MAX_HS_LENGTH}")
    return normalized, suspicious, notes



def validate_hs_codes(
    lines: list[str],
    invalid_policy: str = "skip",
    *,
    max_lines: int | None = MAX_LINES,
) -> InputValidationResult:
    """Validate HS code lines.

    ``max_lines`` keeps the per-file limit of :data:`MAX_LINES` for the regular
    commands. Batch preparation reads a master file that is intentionally larger
    than a single batch and passes ``max_lines=None``; the generated batch files
    are validated again with the default limit.
    """

    stripped = [line.strip() for line in lines if line.strip()]
    total_lines = len(stripped)
    if total_lines == 0:
        raise InputValidationError("El archivo debe contener al menos 1 línea no vacía.")
    if max_lines is not None and total_lines > max_lines:
        raise InputValidationError(f"El archivo supera el máximo de {max_lines} líneas no vacías.")

    duplicate_codes: list[str] = []
    suspicious_codes: list[str] = []
    entries: list[HsCodeEntry] = []
    seen: set[str] = set()

    for raw_code in stripped:
        normalized, suspicious, notes = classify_hs_code(raw_code)
        if normalized in seen:
            duplicate_codes.append(normalized)
            continue
        seen.add(normalized)
        if suspicious:
            suspicious_codes.append(raw_code)
            if invalid_policy == "skip":
                continue
        entries.append(HsCodeEntry(raw_code=raw_code, normalized_code=normalized, is_suspicious=suspicious, notes=notes))

    return InputValidationResult(
        entries=entries,
        duplicate_codes=duplicate_codes,
        suspicious_codes=suspicious_codes,
        total_lines=total_lines,
    )



def validate_hs_code_file(
    path: str | Path,
    invalid_policy: str = "skip",
    *,
    max_lines: int | None = MAX_LINES,
) -> InputValidationResult:
    file_path = Path(path)
    try:
        lines = file_path.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeDecodeError as exc:
        raise InputValidationError(
            f"No se puede decodificar '{file_path}'. Guarda el archivo como UTF-8 (con o sin BOM); "
            "UTF-16 y otras codificaciones no son compatibles."
        ) from exc
    return validate_hs_codes(lines, invalid_policy=invalid_policy, max_lines=max_lines)
