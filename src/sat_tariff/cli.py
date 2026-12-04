"""Command-line interface for the SAT tariff application."""

from __future__ import annotations

import argparse
from pathlib import Path
import platform
import sys
from typing import TYPE_CHECKING

from .config import AppConfig, ConfigurationError, load_config
from .extractors.rights_taxes import is_positional_identity
from .exporters.excel import collect_positional_rights_issues, export_workbook
from .models import HsCodeEntry, ProcessingState
from .storage import Storage
from .validation.input_validator import InputValidationError, validate_hs_code_file

if TYPE_CHECKING:
    from .batches import BatchInfo


class SpanishHelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix="Uso: " if prefix is None else prefix)


class SpanishArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", SpanishHelpFormatter)
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = "Comandos y argumentos"
        self._optionals.title = "Opciones"
        self.add_argument("-h", "--help", action="help", help="Mostrar esta ayuda y salir")



def build_parser() -> argparse.ArgumentParser:
    parser = SpanishArgumentParser(prog="python -m sat_tariff", description="Extractor arancelario del SAT")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("validate-input", help="Validar HS_codes.txt sin abrir el navegador")
    subparsers.add_parser("status", help="Mostrar el resumen de estados de SQLite")
    subparsers.add_parser("export", help="Generar el Excel desde SQLite")
    repair_parser = subparsers.add_parser(
        "repair-rights",
        help="Eliminar filas de derechos con identidad posicional ('Tabla N') y reabrir su checkpoint",
    )
    repair_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo informar los códigos afectados, sin modificar SQLite",
    )
    subparsers.add_parser("doctor", help="Comprobar el navegador sin abrir el portal")
    subparsers.add_parser("run", help="Generar lotes automáticamente y procesar todos los códigos")
    subparsers.add_parser("resume", help="Reanudar lotes y checkpoints guardados en SQLite")
    subparsers.add_parser("retry-failed", help="Reintentar errores recuperables y CAPTCHA desde SQLite")
    prepare_parser = subparsers.add_parser(
        "prepare-batches",
        help="Dividir el archivo maestro en lotes de hasta 500 códigos y un manifiesto",
    )
    prepare_parser.add_argument("--batch-size", type=int, default=None, help="Códigos por lote (1-500)")
    prepare_parser.add_argument("--directory", default=None, help="Directorio de los lotes generados")
    run_batches_parser = subparsers.add_parser(
        "run-batches",
        help="Procesar lotes preparados o TXT explícitos en una sola sesión de navegador",
    )
    run_batches_parser.add_argument("--directory", default=None, help="Directorio de lotes preparados")
    run_batches_parser.add_argument(
        "--file",
        action="append",
        default=None,
        metavar="PATH",
        help="TXT explícito; repetir para procesar archivos en el orden indicado",
    )
    resume_batches_parser = subparsers.add_parser(
        "resume-batches",
        help="Reanudar lotes preparados o TXT explícitos en una sola sesión de navegador",
    )
    resume_batches_parser.add_argument("--directory", default=None, help="Directorio de lotes preparados")
    resume_batches_parser.add_argument(
        "--file",
        action="append",
        default=None,
        metavar="PATH",
        help="TXT explícito; repetir para procesar archivos en el orden indicado",
    )
    return parser



def _validated_entries(config):
    result = validate_hs_code_file(config.input_file, invalid_policy=config.invalid_line_policy, max_lines=None)
    return result.entries, result



def _print_status(storage: Storage) -> None:
    summary = storage.get_status_summary()
    if not summary:
        print("Todavía no hay códigos almacenados.")
        return
    for state, total in summary.items():
        label = {
            "pending": "Pendientes", "in_progress": "En proceso",
            "completed": "Completados", "retryable_error": "Errores recuperables",
            "permanent_error": "Errores permanentes", "captcha_required": "Pendientes de CAPTCHA",
            "rights_completed": "Derechos completados", "nomenclature_completed": "Nomenclatura completada",
            "restrictions_completed": "Restricciones completadas", "quotas_completed": "Cuotas completadas",
        }.get(state, "Estado desconocido")
        print(f"{label} ({state}): {total}")



def cmd_validate_input(config) -> int:
    try:
        entries, result = _validated_entries(config)
    except InputValidationError as exc:
        print(f"No se pudo validar la entrada: {exc}", file=sys.stderr)
        return 1
    print(f"Códigos válidos únicos: {len(entries)}")
    print(f"Total de líneas no vacías: {result.total_lines}")
    if result.duplicate_codes:
        print(f"Duplicados omitidos: {', '.join(result.duplicate_codes)}")
    if result.suspicious_codes:
        print(f"Códigos sospechosos (política {config.invalid_line_policy}): {', '.join(result.suspicious_codes)}")
    return 0



def cmd_status(config) -> int:
    storage = Storage(config.sqlite_db)
    try:
        _print_status(storage)
    finally:
        storage.close()
    return 0



def cmd_export(config) -> int:
    storage = Storage(config.sqlite_db)
    try:
        bundles = storage.load_all_for_export()
    finally:
        storage.close()
    issues = collect_positional_rights_issues(bundles)
    path = export_workbook(bundles, config)
    print(f"Excel guardado en {path}")
    if issues:
        print(
            "Exportación INCOMPLETA: la base contiene tasas guardadas con etiquetas posicionales "
            "('Tabla N'), que no identifican ningún acuerdo comercial y por lo tanto fueron "
            "omitidas del libro.",
            file=sys.stderr,
        )
        for hs_code, labels in issues.items():
            print(f"  HS {hs_code}: {', '.join(labels)}", file=sys.stderr)
        print(
            "Repara la base con 'python -m sat_tariff repair-rights' y vuelve a extraer con "
            "'python -m sat_tariff resume' antes de usar el archivo.",
            file=sys.stderr,
        )
        return 3
    return 0


def cmd_repair_rights(config, *, dry_run: bool = False) -> int:
    storage = Storage(config.sqlite_db)
    try:
        rows_by_code = storage.get_section_rows_by_code("rights")
        affected = {
            code: sorted(
                {
                    row.get("agreement_name", "")
                    for row in rows
                    if is_positional_identity(row.get("agreement_name", ""))
                }
            )
            for code, rows in rows_by_code.items()
        }
        affected = {code: labels for code, labels in affected.items() if labels}
        if not affected:
            print("No se encontraron filas de 'rights' con identidad posicional.")
            return 0
        for code, labels in affected.items():
            print(f"HS {code}: {', '.join(labels)}")
        if dry_run:
            print(f"{len(affected)} código(s) requieren reextracción de 'rights' (dry-run).")
            return 0
        storage.reset_section(affected, "rights")
    finally:
        storage.close()
    print(
        f"Se eliminaron las filas de 'rights' de {len(affected)} código(s) y se reabrió su checkpoint. "
        "Las secciones Nomenclatura, Restricciones y Cuotas se conservaron. "
        "Ejecuta 'python -m sat_tariff resume' para reextraerlas y luego 'python -m sat_tariff export'."
    )
    return 0



def cmd_doctor(config) -> int:
    from .browser import NO_USABLE_BROWSER_MESSAGE, BrowserConfigurationError, build_launch_strategies
    from .browser_discovery import discover_system_browsers, find_managed_chromium

    print(f"Python: {platform.python_version()} ({sys.executable})")
    try:
        import playwright  # noqa: F401

        try:
            from importlib.metadata import version as package_version

            version = package_version("playwright")
        except Exception:
            version = getattr(playwright, "__version__", "unknown")
        print(f"Importación de Playwright: correcta (versión {version})")
    except Exception as exc:
        print(f"No se pudo importar Playwright: {exc}", file=sys.stderr)
        print("Instala las dependencias con 'pip install -e .[dev]'.", file=sys.stderr)
        return 1

    managed = find_managed_chromium()
    print(f"Chromium administrado por Playwright: {managed if managed else 'no instalado (sin intentar descargarlo)'}")

    system_browsers = discover_system_browsers(extra_candidates=config.browser_candidate_paths)
    if system_browsers:
        print("Navegadores del sistema encontrados:")
        for path in system_browsers:
            print(f"  - {path}")
    else:
        print("No se encontraron navegadores del sistema.")

    try:
        strategies = build_launch_strategies(
            config, managed_browser=managed, system_browsers=system_browsers
        )
    except BrowserConfigurationError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if not strategies:
        print(NO_USABLE_BROWSER_MESSAGE, file=sys.stderr)
        return 1

    print(f"Estrategia que se usaría: {strategies[0].description}")
    if len(strategies) > 1:
        print(f"Estrategias alternativas disponibles: {len(strategies) - 1}")
    print("Una ejecución real requiere navegador visible, escritorio interactivo y CAPTCHA manual.")
    return 0



def _run_browser_command(config, *, resume_only: bool = False, retry_failed: bool = False) -> int:
    from .batches import BatchError, BatchInfo, chunk_entries, manifest_path_for, prepare_batches

    if retry_failed:
        storage = Storage(config.sqlite_db)
        try:
            entries = [
                HsCodeEntry(raw_code=row["raw_code"], normalized_code=row["code"])
                for row in storage.get_failed_codes()
            ]
        finally:
            storage.close()
        chunks = chunk_entries(entries, config.batch_size)
        loaded = [
            (BatchInfo(number, "", len(chunk), ""), chunk)
            for number, chunk in enumerate(chunks, start=1)
        ]
        return _execute_batches(config, loaded, mode="retry-failed")
    try:
        if not resume_only or not manifest_path_for(config.batch_directory).exists():
            manifest = prepare_batches(config)
            print(f"Lotes generados: {len(manifest.batches)} en {manifest.directory}")
    except (BatchError, InputValidationError, OSError) as exc:
        print(f"No se pudieron preparar los lotes: {exc}", file=sys.stderr)
        return 1
    return _run_batches_command(config, resume=resume_only)



def cmd_prepare_batches(config, *, batch_size: int | None = None, directory: str | None = None) -> int:
    from .batches import BatchError, prepare_batches

    try:
        manifest = prepare_batches(config, batch_size=batch_size, directory=directory)
    except (BatchError, InputValidationError, OSError) as exc:
        print(f"No se pudieron preparar los lotes: {exc}", file=sys.stderr)
        return 1
    target_dir = manifest.directory
    print(f"Archivo maestro: {manifest.master_file}")
    print(f"SHA-256 del maestro: {manifest.master_sha256}")
    print(f"Total de líneas no vacías: {manifest.total_lines}")
    print(f"Códigos procesables únicos: {manifest.total_codes}")
    print(f"Duplicados omitidos: {len(manifest.duplicates_skipped)}")
    print(f"Códigos sospechosos (política {manifest.invalid_line_policy}): {len(manifest.suspicious_codes)}")
    print(f"Tamaño de lote: {manifest.batch_size}")
    print(f"Lotes creados: {len(manifest.batches)} en {target_dir}")
    for batch in manifest.batches:
        print(f"  {batch.number:03d}: {batch.path} ({batch.count} códigos)")
    print(f"Manifiesto guardado en {target_dir / 'manifest.json'}")
    print("Ejecuta 'python -m sat_tariff run-batches' y luego 'python -m sat_tariff export'.")
    return 0


def _run_batches_command(
    config,
    *,
    resume: bool = False,
    directory: str | None = None,
    files: list[str] | None = None,
) -> int:
    from .batches import (
        BatchError,
        BatchInfo,
        load_batch_entries,
        load_manifest,
        verify_manifest,
    )

    if directory is not None and files:
        print(
            "--directory no se puede combinar con --file; usa uno de los dos modos.",
            file=sys.stderr,
        )
        return 1

    batch_directory = Path(directory) if directory else config.batch_directory
    manifest = None
    try:
        if files:
            loaded = []
            seen = set()
            explicit_duplicates = []
            suspicious_codes = []
            for number, filename in enumerate(files, start=1):
                path = Path(filename)
                result = validate_hs_code_file(path, invalid_policy=config.invalid_line_policy)
                if not result.entries:
                    raise BatchError(f"El archivo '{path}' no contiene códigos procesables.")
                suspicious_codes.extend(result.suspicious_codes)
                explicit_duplicates.extend(result.duplicate_codes)
                for entry in result.entries:
                    if entry.normalized_code in seen:
                        explicit_duplicates.append(entry.normalized_code)
                    else:
                        seen.add(entry.normalized_code)
                loaded.append(
                    (
                        BatchInfo(number=number, path=str(path), count=result.total_lines, sha256=""),
                        result.entries,
                    )
                )
        else:
            manifest = load_manifest(batch_directory)
            verify_manifest(manifest)
            # The policy recorded in the manifest is authoritative: changing
            # SAT_INVALID_LINE_POLICY afterwards must not silently change which
            # codes belong to the prepared set.
            loaded = load_batch_entries(manifest)
    except (BatchError, InputValidationError, OSError, UnicodeError) as exc:
        error_kind = "Error en archivo de lote explícito" if files else "Error en el manifiesto de lotes"
        print(f"{error_kind}: {exc}", file=sys.stderr)
        return 1

    if manifest:
        print(f"Lotes en el manifiesto: {len(manifest.batches)}")
        if manifest.duplicates_skipped:
            print(f"Duplicados omitidos al preparar: {len(manifest.duplicates_skipped)}")
        if manifest.suspicious_codes:
            print(f"Códigos sospechosos ({manifest.invalid_line_policy}): {', '.join(manifest.suspicious_codes)}")
    else:
        print(f"Archivos explícitos: {len(files)}")
        if explicit_duplicates:
            print(f"Duplicados omitidos: {len(explicit_duplicates)} ({', '.join(explicit_duplicates)})")
        if suspicious_codes:
            print(f"Códigos sospechosos ({config.invalid_line_policy}): {', '.join(suspicious_codes)}")
    return _execute_batches(config, loaded, mode="resume-batches" if resume else "run-batches")


def _print_run_summary(config: AppConfig, storage: Storage, codes: list[str]) -> int:
    from .batches import _atomic_write_text

    states = storage.get_states(codes)
    completed = sum(states.get(code) == ProcessingState.completed.value for code in codes)
    failures = [
        code for code in codes
        if states.get(code) in {ProcessingState.retryable_error.value, ProcessingState.permanent_error.value}
    ]
    captcha = [code for code in codes if states.get(code) == ProcessingState.captcha_required.value]
    pending = len(codes) - completed - len(failures) - len(captcha)
    print("\nResumen final:")
    print(f"Total de códigos: {len(codes)}")
    print(f"Completados: {completed}")
    print(f"Fallidos: {len(failures)}")
    print(f"Pendientes de CAPTCHA: {len(captcha)}")
    print(f"Otros pendientes: {pending}")
    print(f"Fallidos/pendientes: {len(codes) - completed}")
    failure_path = config.sqlite_db.with_name(f"{config.sqlite_db.stem}_fallidos.txt")
    failed_set = set(failures + captcha)
    _atomic_write_text(failure_path, "".join(f"{code}\n" for code in codes if code in failed_set))
    print(f"Archivo de códigos fallidos y CAPTCHA: {failure_path}")
    recoverable = sum(
        states.get(code) in {ProcessingState.retryable_error.value, ProcessingState.captcha_required.value}
        for code in codes
    )
    if recoverable:
        print(f"{recoverable} fallaron: ejecuta 'python -m sat_tariff retry-failed' (incluye CAPTCHA).")
    permanent = len(failures) + len(captcha) - recoverable
    if permanent:
        print(f"{permanent} tienen error permanente y requieren revisión manual; retry-failed no los reintenta.")
    if pending:
        print("Hay códigos sin terminar: reanuda con 'resume' o 'resume-batches' según el modo usado.")
    print("Consolida el Excel con 'python -m sat_tariff export'.")
    return 0 if completed == len(codes) else 1


def _execute_batches(
    config: AppConfig,
    loaded: list[tuple[BatchInfo, list[HsCodeEntry]]],
    *,
    mode: str,
) -> int:
    from .batches import build_batch_plans

    storage = Storage(config.sqlite_db)
    try:
        all_entries: list[HsCodeEntry] = []
        seen: set[str] = set()
        for _batch, entries in loaded:
            for entry in entries:
                if entry.normalized_code in seen:
                    continue
                seen.add(entry.normalized_code)
                all_entries.append(entry)
        # Manifest codes missing from SQLite are registered as pending without
        # touching the state or the sections of codes stored by previous runs.
        storage.register_codes([(entry.normalized_code, entry.raw_code) for entry in all_entries])
        states = storage.get_states(entry.normalized_code for entry in all_entries)
        finished = {ProcessingState.completed.value, ProcessingState.permanent_error.value}
        already_completed = sum(
            states.get(entry.normalized_code) == ProcessingState.completed.value for entry in all_entries
        )
        pending_codes = {
            entry.normalized_code
            for entry in all_entries
            if states.get(entry.normalized_code) not in finished
        }
        plans = build_batch_plans(loaded, pending_codes)
        total_pending = sum(len(plan.entries) for plan in plans)

        print(f"Total de códigos: {len(all_entries)}")
        print(f"Completados previamente: {already_completed}")
        if not plans:
            print("Procesados en esta ejecución: 0")
            print("No quedan códigos pendientes; el navegador no se abrió.")
            return _print_run_summary(config, storage, [entry.normalized_code for entry in all_entries])

        print(f"{mode}: {total_pending} código(s) pendientes en {len(plans)} lote(s).")
        exit_code = 0
        try:
            from .navigation import run_navigation_batches

            run_navigation_batches(plans, config, storage, force_restart=False)
        except KeyboardInterrupt:
            print("Ejecución interrumpida. Los checkpoints se conservaron.", file=sys.stderr)
            exit_code = 130
        except Exception as exc:
            browser_unavailable = getattr(sys.modules.get("sat_tariff.browser"), "BrowserUnavailableError", None)
            exit_code = 2 if browser_unavailable and isinstance(exc, browser_unavailable) else 1
            print(f"No se pudo completar la ejecución: {exc}", file=sys.stderr)
        finally:
            states_after = storage.get_states(entry.normalized_code for entry in all_entries)
            processed_now = sum(
                1
                for entry in all_entries
                if entry.normalized_code in pending_codes
                and states_after.get(entry.normalized_code) == ProcessingState.completed.value
            )
            print(f"Procesados en esta ejecución: {processed_now}")
            summary_code = _print_run_summary(config, storage, [entry.normalized_code for entry in all_entries])
        return exit_code or summary_code
    finally:
        storage.close()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config()
    except ConfigurationError as exc:
        print(f"Error de configuración: {exc}", file=sys.stderr)
        return 1

    commands = {
        "validate-input": lambda: cmd_validate_input(config),
        "status": lambda: cmd_status(config),
        "export": lambda: cmd_export(config),
        "repair-rights": lambda: cmd_repair_rights(config, dry_run=getattr(args, "dry_run", False)),
        "doctor": lambda: cmd_doctor(config),
        "run": lambda: _run_browser_command(config),
        "resume": lambda: _run_browser_command(config, resume_only=True),
        "retry-failed": lambda: _run_browser_command(config, retry_failed=True),
        "prepare-batches": lambda: cmd_prepare_batches(
            config,
            batch_size=getattr(args, "batch_size", None),
            directory=getattr(args, "directory", None),
        ),
        "run-batches": lambda: _run_batches_command(
            config,
            directory=getattr(args, "directory", None),
            files=getattr(args, "file", None),
        ),
        "resume-batches": lambda: _run_batches_command(
            config,
            resume=True,
            directory=getattr(args, "directory", None),
            files=getattr(args, "file", None),
        ),
    }
    try:
        return commands[args.command]()
    except OSError as exc:
        print(f"No se pudo acceder a un archivo o recurso: {exc}", file=sys.stderr)
        return 1
