# sat-tariff-scraper

Packaged Python application for collecting SAT tariff portal data into a resumable SQLite store and exporting a four-sheet Excel workbook.

> This repository now uses `pyproject.toml` instead of `requirements.txt`. Review and confirm the included MIT `LICENSE` placeholder before publishing.

## Features

- Python 3.11+ `src/` package: `sat_tariff`
- Offline-safe commands: `validate-input`, `status`, `export`
- Browser-backed commands: `run`, `resume`, `retry-failed`
- SQLite persistence for resumable section-by-section scraping
- Pure HTML extractors with pytest coverage
- Manual-only CAPTCHA handling
- Rebuildable Excel output with four sheets:
  - `Derechos e impuestos`
  - `Nomenclatura`
  - `Restricciones`
  - `Cuotas`

## Installation

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
playwright install  # optional when a system Chrome/Edge/Chromium is installed
```

`playwright install` downloads browser binaries and may need to be run outside restricted CI/sandbox
environments. When that download is blocked or times out (the CDN redirects to
`storage.googleapis.com`), skip it and use a browser already installed on the system — see
[Using a system browser](#using-a-system-browser-without-downloading-chromium).

## Using a system browser without downloading Chromium

Check the environment first; `doctor` is offline, never opens the portal and never downloads a browser:

```bash
python -m sat_tariff doctor
```

Force Google Chrome (PowerShell):

```powershell
$env:SAT_BROWSER_CHANNEL="chrome"
python -m sat_tariff doctor
python -m sat_tariff run
```

Or point to the executable explicitly:

```powershell
$env:SAT_BROWSER_EXECUTABLE_PATH="C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m sat_tariff doctor
python -m sat_tariff run
```

Microsoft Edge works as well on Windows:

```powershell
$env:SAT_BROWSER_CHANNEL="msedge"
```

Launch precedence is unambiguous:

1. `SAT_BROWSER_EXECUTABLE_PATH`, when configured (a configured path that does not exist is a
   configuration error and is never silently ignored);
2. `SAT_BROWSER_CHANNEL`, when configured;
3. the Playwright-managed binary, but only when it is already installed;
4. an auto-detected system browser, when `SAT_BROWSER_FALLBACK_TO_SYSTEM=true`.

The managed binary is only attempted when it is already present on disk, so `run` never triggers a
browser download and never waits through repeated download timeouts.

`PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT` only enlarges the download timeout; it does not fix a
blocked domain. Do not disable TLS verification, firewalls or corporate controls to work around it.

## GitHub Copilot cloud agent limitation

The GitHub Copilot agent/app can install the project, run the offline commands and modify the code.
A real `run` needs a **visible** browser and a human solving the CAPTCHA. If the cloud environment
provides no interactive desktop/GUI, using a system Chrome avoids the download but still does not
make CAPTCHA solving possible there. Perform real runs on a local machine or a remote environment
with an interactive desktop. `SAT_HEADLESS=true` is not a workaround: it contradicts the manual
CAPTCHA flow.

## Configuration

Copy `.env.example` to `.env` if you want to override defaults. Useful settings include:

- `SAT_INPUT_FILE=HS_codes.txt`
- `SAT_SQLITE_DB=sat_tariff.db`
- `SAT_OUTPUT_XLSX=sat_tariff_example.xlsx`
- `SAT_HEADLESS=false`
- `SAT_BROWSER_CHANNEL=` (`chrome`, `msedge`, `chrome-beta`, ...)
- `SAT_BROWSER_EXECUTABLE_PATH=`
- `SAT_BROWSER_FALLBACK_TO_SYSTEM=true`
- `SAT_BROWSER_CANDIDATE_PATHS=` (extra executables, separated by the OS path separator or by commas)
- `SAT_INVALID_LINE_POLICY=skip`

Without a `.env`, offline commands still work with defaults.

## Input file

`HS_codes.txt` may contain any number of non-empty lines. Example values shipped here are fictional 10-digit numeric strings starting with `9999`.

Code files must use UTF-8, with or without a BOM. Other encodings such as UTF-16
produce a validation error explaining how to save the file.

A master file with **more than 500 codes** is split automatically by `run` into batches of
500 codes by default. All batches share one browser session and SQLite database.
The explicit `prepare-batches` / `run-batches` workflow remains available
(see [Batch processing for more than 500 HS codes](#batch-processing-for-more-than-500-hs-codes)).

Validation rules:

- preserves leading zeroes
- detects duplicates and processes each unique code once
- flags suspicious formats (characters other than ASCII digits `0-9`, or length outside 4-10)
- honors `SAT_INVALID_LINE_POLICY=skip|process`

## CLI usage

```bash
python -m sat_tariff validate-input
python -m sat_tariff status
python -m sat_tariff export
python -m sat_tariff repair-rights
python -m sat_tariff doctor
python -m sat_tariff run
python -m sat_tariff resume
python -m sat_tariff retry-failed
python -m sat_tariff prepare-batches
python -m sat_tariff run-batches
python -m sat_tariff resume-batches
```

### Command notes

- `validate-input`: validates `HS_codes.txt` only
- `status`: shows SQLite state counts only
- `export`: creates `sat_tariff_example.xlsx` from SQLite, even when the DB only has headers/no rows.
  It exits with code `3` when the database still holds rates saved with a positional label
  (`Tabla 14`, `Tabla 17`, …), because those rows cannot be attributed to a real agreement and are
  therefore omitted from the workbook
- `repair-rights`: lists the HS codes whose `rights` rows carry a positional label, deletes **only**
  those `rights_taxes_rows` and reopens their checkpoint so `resume` re-extracts the section.
  Nomenclature, restrictions and quotas rows are preserved. Use `--dry-run` to inspect first
- `doctor`: offline browser preflight; prints the Python version, Playwright import status, whether the
  Playwright-managed Chromium is present, the system browsers found and the strategy that would be
  used. It exits non-zero when no usable browser exists
- `run`: validates the whole input, generates batches and a manifest in `SAT_BATCH_DIRECTORY`,
  then processes them in one browser session without resetting existing checkpoints
- `resume`: verifies the saved manifest and resumes unfinished codes, including missing DB rows.
  If there is no manifest yet, prepares it first. Do not edit the master/batches while resuming
- `retry-failed`: reads recoverable failures and CAPTCHA-blocked codes directly from the configured
  SQLite database, regardless of `SAT_INPUT_FILE`, and retries them in one session without deleting
  saved sections. Permanent errors are reported but not retried; unstarted codes are left for `resume`
- `prepare-batches`: splits the master file into `HS_codes_001.txt`, `HS_codes_002.txt`, … plus a
  versioned `manifest.json` inside `SAT_BATCH_DIRECTORY`. Accepts `--batch-size` and `--directory`
- `run-batches`: processes every prepared batch in one run, with a single persistent browser session.
  Accepts `--directory` to point at a batch set outside `SAT_BATCH_DIRECTORY`
- `resume-batches`: same as `run-batches` but driven by the manifest plus SQLite state, so it resumes
  across batch boundaries without changing `SAT_INPUT_FILE`. Also accepts `--directory`
- Both batch commands accept repeated `--file PATH` options for existing TXT batches without a
  master file or manifest. The supplied files are validated and processed in order with the same
  SQLite database and browser session; do not combine `--file` with `--directory`.

## Batch processing for more than 500 HS codes

The 500-code limit applies to generated batches and explicit `--file` batches, not to the master
file used by `run` or `validate-input`. The simplest flow for any input size is:

```powershell
$env:SAT_BROWSER_CHANNEL="chrome"
python -m sat_tariff run
python -m sat_tariff export
```

Recovery after an interruption:

```powershell
python -m sat_tariff resume
python -m sat_tariff export
```

For TXT batch files already prepared independently, pass each file explicitly (repeat `--file` for
any number of files). This PowerShell example uses one configured database for all files:

```powershell
$env:SAT_SQLITE_DB="sat_tariff_prueba_30.db"
python -m sat_tariff run-batches `
  --file .\HS_codes_batch_01.txt `
  --file .\HS_codes_batch_02.txt `
  --file .\HS_codes_batch_03.txt
python -m sat_tariff export
```

To resume those same files, use `resume-batches` with the same repeated `--file` options. Completed
and permanently failed codes are skipped; missing or unfinished codes resume from their persisted
section checkpoints. The application opens one browser session for the command, so resolving the
initial CAPTCHA normally covers all files. SAT may still request another CAPTCHA because of its
own expiration or policies. Export one consolidated workbook afterward with
`python -m sat_tariff export`.

- Chrome is opened **once** and closed once; it is never restarted between batches, so cookies, the
  persistent profile, the validated `frmBuscar` form and the solved CAPTCHA survive batch boundaries.
- Chrome stays open only while the same `run-batches`/`resume-batches` command keeps running. If the
  process ends or the machine reboots, the browser closes and SAT may ask for a CAPTCHA again on
  resume. The CAPTCHA is always solved manually in the browser.
- `run-batches`/`resume-batches` verify the SHA-256 of the master file and of every batch before
  opening the browser; a stale manifest fails with an actionable message instead of processing old
  batches. They never regenerate batches on their own.
- Codes already `completed` in SQLite are not re-extracted, and manifest codes still missing from
  SQLite are processed. When nothing is pending, the browser is not opened at all.
- Export stays an explicit step: `python -m sat_tariff export`.

Progress mixes global and per-batch counters:

```text
Lote 2/16 — 500 códigos
[global 501/7578 | lote 1/500] HS 1234567890
```

### Progreso, avisos y resumen

La barra de Rich muestra códigos recorridos, lote y tiempo estimado restante (ETA), por ejemplo
`1,240/7,598 · lote 3/16 · ETA 4h 10m`. Incluye los intentos agotados, no solo éxitos.
Al reanudar, el contador y la ETA corresponden únicamente a los códigos pendientes de esa ejecución,
manteniendo la numeración original de los lotes. La ETA excluye las esperas manuales de CAPTCHA.
Con salida redirigida se conservan los contadores de consola y se imprimen instantáneas de la barra
aproximadamente cada 30 segundos, al terminar un código, sin secuencias de control de terminal.

Cada nuevo CAPTCHA emite un aviso sonoro (sonido del sistema en Windows, campana de terminal en
otros sistemas) y solicita traer la página del navegador al frente. El sonido y el foco dependen de
la configuración del sistema operativo; un fallo se registra sin impedir la resolución manual.
No se automatiza la resolución ni se reinicia la sesión entre lotes.

Al finalizar, incluso con un error, timeout de CAPTCHA o `Ctrl+C`, se muestran los completados,
fallidos, bloqueados por CAPTCHA y otros pendientes del conjunto solicitado. Junto a la base se
escribe `<nombre_base>_fallidos.txt` en UTF-8, un código por línea, con los fallidos y CAPTCHA
(sin incluir códigos todavía no iniciados). Es una instantánea del último comando: se actualiza
atómicamente y queda vacía si se recuperan todos los fallos de ese conjunto. SQLite conserva el
estado operativo y los checkpoints; no se borran datos extraídos.

`retry-failed` usa todos los fallos de la base configurada, incluso si provienen de TXT explícitos:

```powershell
python -m sat_tariff retry-failed
```

Los comandos de extracción devuelven `0` solo si todos los códigos solicitados están completados,
`1` si hay errores o pendientes, `2` si no puede abrirse el navegador y `130` tras `Ctrl+C`.
La exportación sigue siendo explícita. Los mensajes propios de la aplicación están en español;
los nombres de comandos, estados internos y columnas del Excel se conservan.

Settings: `SAT_BATCH_DIRECTORY` (default `batches`) and `SAT_BATCH_SIZE` (default and maximum 500).
Full details in [docs/procesamiento-por-lotes.md](docs/procesamiento-por-lotes.md).

## Manual CAPTCHA flow

CAPTCHA handling is manual-only, but the extraction restarts by itself.

1. Run `python -m sat_tariff run`
2. The direct query page (`SAT_CONSULTA_URL`) opens in the visible browser
3. When the portal shows a CAPTCHA, solve **and submit** it in the browser window only
4. Do **not** press Enter in the terminal: the application polls the DOM on its own
5. As soon as the CAPTCHA disappears and `frmBuscar:txtCodigo` is visible and enabled,
   the pending code is processed automatically and the rest of `HS_codes.txt` follows
6. If the CAPTCHA reappears later, the checkpoint is kept, the same message is printed again
   and processing continues with the pending section/code

The console prints:

```text
CAPTCHA detectado; esperando resolución manual en el navegador…
CAPTCHA resuelto; iniciando extracción automática.
[1/N] HS 0101210000
  Buscando código…
  Derechos e impuestos: completado
  Nomenclatura: completado
  Restricciones: completado
  Cuotas: completado/sin cuotas
Checkpoint guardado.
```

Relevant settings (see `.env.example`):

- `SAT_CONSULTA_URL`: direct JSF query page used for automation; a landing page with the
  form inside an iframe is also supported
- `SAT_CAPTCHA_TIMEOUT_SECONDS=300`: how long the application waits for the manual resolution
- `SAT_CAPTCHA_POLL_INTERVAL_SECONDS=1`: DOM polling interval
- `SAT_CAPTCHA_REQUIRE_ENTER=false`: optional legacy fallback that asks for Enter; leave it off

A real run requires an interactive desktop with a visible browser. If the extraction does not
continue, the application stores a screenshot, sanitized HTML and a JSON diagnostic (URL, frames,
CAPTCHA/form state) under `artifacts/`, and the code stays in `captcha_required` or
`retryable_error` so `python -m sat_tariff resume` can continue.

No OCR, no external solving service, and no automatic bypass are implemented.

## Resume and export

Defensive navigation and selector fallbacks emit `DEBUG` records with exception
tracebacks through the `sat_tariff.navigation` and `sat_tariff.selectors` Python
loggers. Enable a Python logging handler at that level when diagnosing browser
errors; fallback behavior and section checkpoints remain unchanged.

- Scrape progress is stored in `sat_tariff.db`
- Per-section raw rows are stored so Excel can be regenerated without re-scraping
- Existing output workbooks are backed up before overwrite when `SAT_BACKUP_OUTPUT=true`
- Exported strings are stored as literal Excel text, including values starting with `=`;
  external data is never interpreted as a spreadsheet formula. Re-export existing SQLite
  data with the updated exporter to apply this protection to older workbooks.

### Agreement identity in `Derechos e impuestos`

Each rate keeps the official agreement name from the SAT HTML all the way to SQLite and Excel:
`TRATAMIENTO GENERAL` becomes `DAI_GENERAL`/`IVA_GENERAL`, the Belize agreement becomes `DAI_BZ`,
the Mexico treaty becomes `DAI_MX`, and so on. Table numbers (`Tabla 14`, `Tabla 17`, …) describe a
position in the HTML document and **never** identify an agreement, so they are never stored and
never become columns.

### Repairing a database scraped with an older version

Databases created before this fix may contain `agreement_name="Tabla 14"`. The real name cannot be
reconstructed from a table number (SQLite only keeps the parsed rows, not the source HTML), so those
rows must be re-extracted:

```bash
python -m sat_tariff repair-rights --dry-run   # lists the affected HS codes
python -m sat_tariff repair-rights             # deletes only their rights rows
python -m sat_tariff resume                    # re-extracts them from the portal
python -m sat_tariff export                    # exits 0 when no positional label remains
```

Verify the final headers of the `Derechos e impuestos` sheet: they must contain `DAI_GENERAL`,
`IVA_GENERAL` and one `DAI_XX` column per agreement, and no `DAI_TABLA_*`/`IVA_TABLA_*` column.

## Reference screenshots

Expected local screenshot filenames are documented in `references/README.md`:

- `references/derechos_e_impuestos.png`
- `references/nomenclatura.png`
- `references/restricciones.png`
- `references/cuotas.png`

The four real files are present under `references/` using their original
display names. The comparison code resolves those names to the canonical
lowercase mapping and never compares a workbook against generated output.
Their inspected dimensions are recorded in `references/README.md`.

## Visual comparison (dual reference)

Two different questions are answered by two explicit modes:

| Mode | Compares against | Engine | Tolerance | Purpose |
| --- | --- | --- | --- | --- |
| `design` | `references/*.png` (original Excel screenshots) | Excel capture vs LibreOffice render | tolerant | Is the layout still what a human approved? |
| `baseline` | `tests/visual/baselines/libreoffice/*.png` | LibreOffice vs LibreOffice | strict | Did *our* output change at all? |

`scripts/compare_excel_visual.py` renders a deterministic fixture workbook
(the real exporter with controlled test data — see `scripts/sample_workbook.py`)
with LibreOffice headless → PDF → `pdftoppm` at 200 dpi, one page per sheet.

Install the tooling once:

```bash
pip install -e ".[visual]"                              # Pillow, numpy, scikit-image
sudo apt-get install -y libreoffice-calc poppler-utils  # soffice + pdftoppm
```

Run either mode:

```bash
python scripts/compare_excel_visual.py --mode design
python scripts/compare_excel_visual.py --mode baseline
```

Approve/regenerate the renderer baseline explicitly (never automatic, never as
a side effect of a test):

```bash
python scripts/update_visual_baseline.py --confirm
```

### Normalization

Images are never cropped to the smaller of the pair. `scripts/visual_normalization.py`

1. composites RGBA over white,
2. trims only uniform outer margins (white or the light-grey Excel background),
3. scales both proportionally to a shared width (aspect ratio preserved),
4. pastes both on equally sized **white canvases** (padding instead of cropping),
5. and runs a bounded coarse-to-fine translation search (±12 px) so different
   outer margins do not count as differences.

Every step's dimensions are reported, and normalized pairs plus diff images are
written under `artifacts/visual/` (git-ignored).

### Interpreting the metrics

- **SSIM** (structural similarity, −1…1): 1.0 means structurally identical.
  Across engines (design mode) it stays well below 1.0 even for a correct
  sheet, because fonts, hinting and anti-aliasing differ.
- **Mean absolute difference** (0…1): average per-channel pixel error. It is
  the primary signal for colour/content regressions.

### Measured results

Design mode, real screenshots, LibreOffice 24.2.7.2 + poppler 24.02.0
(thresholds: mean ≤ 0.18, SSIM ≥ 0.35):

| Sheet | mean abs diff (before → after) | SSIM (before → after) |
| --- | --- | --- |
| Derechos e impuestos | 0.2017 → **0.1124** | 0.0762 → **0.4912** |
| Nomenclatura | 0.1540 → **0.0973** | 0.2190 → **0.5391** |
| Restricciones | 0.1805 → **0.1179** | 0.1303 → **0.4775** |
| Cuotas | 0.2593 → **0.1295** | 0.0818 → **0.5341** |

Baseline mode reports `mean=0.0000`, `SSIM=1.0000` for the four sheets, which
*is* pixel equality against the approved LibreOffice baseline. No pixel
equivalence is claimed against the Excel screenshots.

The tests run the same code and skip, with an explicit reason, only when the
tools, the optional dependencies, the screenshots or the baseline are missing:

```bash
python -m pytest tests/visual -v
```

Structural assertions (headers, order, styles, text formats) stay
unconditional in `tests/unit/`.

## Tests

```bash
python -m pytest tests/unit -v
```

Integration/manual tests live under `tests/integration/` and are skipped by default.

## Troubleshooting basics

- `Playwright is not installed`: run `pip install -e .[dev]`
- Browser package imported but no browsers installed: run `python -m sat_tariff doctor`, then either
  `playwright install` or set `SAT_BROWSER_CHANNEL=chrome` / `SAT_BROWSER_EXECUTABLE_PATH=...`
- `validate-input` fails: fix empty input, invalid encoding, or suspicious data depending on your chosen policy
- `status` shows nothing: no rows have been stored yet
- `export` creates headers only: the SQLite database does not yet contain scraped rows

See `docs/troubleshooting.md` for more detail.

## Responsible automation

Use this tool only if you are authorized to access and collect data from the SAT portal. Throttle requests responsibly and do not overload the portal. This repository does **not** claim SAT terms of service were reviewed or verified in this environment.
