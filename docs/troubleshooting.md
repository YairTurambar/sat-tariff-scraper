# Troubleshooting

## Playwright import errors

Install the package dependencies:

```bash
pip install -e .[dev]
```

If the Python package is installed but the browser binaries are missing, run:

```bash
playwright install
```

## `playwright install chromium` times out or is blocked

The Playwright CDN redirects to `storage.googleapis.com`. In sandboxes such as the GitHub Copilot
cloud agent that host is blocked or too slow, so every attempt exhausts
`PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT`. Raising that timeout does not fix a blocked domain, and
disabling TLS verification, firewalls or corporate controls is not an acceptable workaround.

The download is optional. Use a Chrome/Edge/Chromium already installed on the machine:

```bash
python -m sat_tariff doctor        # offline preflight, no download, no portal, no CAPTCHA
```

```powershell
$env:SAT_BROWSER_CHANNEL="chrome"   # or "msedge"
python -m sat_tariff run
```

```powershell
$env:SAT_BROWSER_EXECUTABLE_PATH="C:\Program Files\Google\Chrome\Application\chrome.exe"
python -m sat_tariff run
```

`run` only tries the Playwright-managed binary when it already exists on disk, so it fails fast
instead of retrying downloads.

## "No se encontró un navegador utilizable."

No managed binary, no configured channel/path and no system browser was detected. Set
`SAT_BROWSER_CHANNEL=chrome`, set `SAT_BROWSER_EXECUTABLE_PATH=...`, install Chrome/Edge/Chromium,
or (only if the download works in your network) run `playwright install chromium`. Check
`SAT_BROWSER_FALLBACK_TO_SYSTEM=true` if auto-detection is expected.

## "SAT_BROWSER_EXECUTABLE_PATH apunta a ... que no es un archivo existente"

Explicit configuration is never ignored silently. Correct the path, use `SAT_BROWSER_CHANNEL`, or
unset the variable to auto-detect a system browser.

## Running from the GitHub Copilot cloud agent

The agent can install the project, run the offline commands (`validate-input`, `status`, `export`,
`doctor`) and change the code. It cannot complete a real `run`: the flow needs a visible browser
and a human solving the CAPTCHA. Using a system Chrome avoids the download but does not provide an
interactive desktop. Run the scraper locally or on a remote machine with a GUI. Do not set
`SAT_HEADLESS=true` to bypass this.

## CAPTCHA blocks progress

This project intentionally stops for manual CAPTCHA solving. Keep the browser visible, solve **and
submit** the challenge there and do nothing in the terminal: the application polls the DOM and
restarts the extraction by itself when `frmBuscar:txtCodigo` becomes visible and enabled.

## The extraction does not continue after solving the CAPTCHA

1. Confirm the query form really became usable in the browser (the HS field must be editable).
2. Increase `SAT_CAPTCHA_TIMEOUT_SECONDS` if you need more time; the default is 300 seconds.
3. Inspect the newest `artifacts/<code>-<section>-<timestamp>.json`. It records the current URL,
   the frame URLs and whether the CAPTCHA, the `frmBuscar` form and the HS input were detected.
   The matching `.png` and sanitized `.html` files show what the browser displayed.
4. Typical causes: the landing page was loaded instead of `SAT_CONSULTA_URL`, the CAPTCHA was still
   active, the SAT portal returned an error page, or a selector became obsolete.
5. Nothing is lost: already stored sections stay in SQLite, the code remains in `captcha_required`
   or `retryable_error` and `python -m sat_tariff resume` continues where it stopped.

## `export` exits with code 3 / warnings about `Tabla 14`, `Tabla 17`

**Root cause**: an older version of the extractor fell back to the position of the table in the HTML
(`Tabla N`) when it could not find a visible title, and persisted that label as `agreement_name`.
A table number is not a trade agreement, so the exporter cannot rebuild the real agreement and the
rate would otherwise be dropped silently.

**How to identify a contaminated database**:

```bash
python -m sat_tariff repair-rights --dry-run
```

It prints every HS code and positional label found in `rights_taxes_rows`. `python -m sat_tariff
export` reports the same codes on stderr and exits with code `3`.

**How to repair it**:

```bash
python -m sat_tariff repair-rights   # deletes only the corrupted rights rows and reopens checkpoints
python -m sat_tariff resume          # re-extracts the rights section from the portal
python -m sat_tariff export          # must now exit 0
```

Nomenclature, restrictions and quotas rows are untouched by the repair.

**How to verify the result**: the first row of the `Derechos e impuestos` sheet must show
`DAI_GENERAL`, `IVA_GENERAL` and one semantic column per agreement (`DAI_BZ`, `DAI_MX`, …). No
`DAI_TABLA_*` or `IVA_TABLA_*` header is accepted; `validate_workbook_structure()` rejects the
workbook if one appears.

## A section is announced as "incompleto"

`parse_rights_taxes()` could not resolve the official agreement name of one of the rates tables and
refused to store a positional identity. The message contains the duty codes and an HTML snippet as
evidence. Re-run the section (`python -m sat_tariff resume`); if it persists, the portal markup
changed and `resolve_rights_table_agreement_name()` needs a new structural strategy.

## Export contains headers only

The SQLite database has no stored rows yet, or only empty section data.

## Resume did not restart a completed code

`completed` and `permanent_error` rows are not resumed automatically.

## "El archivo supera el máximo de 500 líneas no vacías."

The limit applies only to explicit `--file` batch files. `run` and `validate-input` accept a master
file of any size. To generate and execute 500-code batches automatically:

```powershell
python -m sat_tariff run
python -m sat_tariff export
```

## `Error en el manifiesto de lotes: ... Vuelve a ejecutar 'python -m sat_tariff prepare-batches'.`

`run-batches`/`resume-batches` refuse to process a stale or damaged batch set and fail **before**
opening the browser. Causes:

- `manifest.json` is missing, corrupt or uses an incompatible version;
- the master file changed after the batches were prepared (SHA-256 mismatch);
- a batch file is missing or was edited by hand.

Run `python -m sat_tariff prepare-batches` again and then `python -m sat_tariff run-batches`.
`run` regenerates managed batches automatically; `resume`, `run-batches` and `resume-batches`
never regenerate an existing manifest or its batches.

## `Error de configuración: SAT_BATCH_SIZE debe estar entre 1 y 500`

`SAT_BATCH_SIZE` cannot exceed the per-file limit. Unset it or lower it:

```powershell
Remove-Item Env:SAT_BATCH_SIZE -ErrorAction SilentlyContinue
```

## Chrome closed between batches / SAT asks for the CAPTCHA again

Chrome stays open only while the same `run`, `resume`, `run-batches` or `resume-batches` process keeps running. If the
command ended, the terminal was closed or the machine rebooted, the browser was closed too and SAT
may show a new CAPTCHA. Checkpoints are preserved; run `python -m sat_tariff resume-batches`, solve
the CAPTCHA once in the browser and the remaining batches continue in the same session.

For independent TXT files, pass each one to the same resume command instead of creating a manifest:

```powershell
python -m sat_tariff resume-batches `
  --file .\HS_codes_batch_01.txt `
  --file .\HS_codes_batch_02.txt `
  --file .\HS_codes_batch_03.txt
```

`run-batches` accepts the same repeated `--file` options. All listed files use the configured
`SAT_SQLITE_DB`; completed codes and section checkpoints are preserved. A single browser session
normally lets the initial manual CAPTCHA cover all files, but SAT can demand another one due to
expiration or its own policy. Create the consolidated Excel after processing with
`python -m sat_tariff export`.

## `run-batches` reports `Procesados en esta ejecución: 0`

Every code in the active manifest or supplied `--file` list is already `completed` (or
`permanent_error`) in SQLite, so the browser is not opened. Build the workbook with
`python -m sat_tariff export`.

## CAPTCHA sound or focus does not work

The application requests a system beep on Windows or emits a terminal bell elsewhere, and calls
Playwright's `bring_to_front()` on the existing page. Muted audio, terminal bell settings, headless
environments and OS focus restrictions may prevent a visible/audible alert. Keep a visible desktop
and monitor the console; failed alert/focus requests are logged without cancelling manual resolution.

## Summary shows failures or CAPTCHA-pending codes

Read `<database_stem>_fallidos.txt` next to the SQLite file and run
`python -m sat_tariff retry-failed` with the same `SAT_SQLITE_DB`. It uses persisted failures,
not the current input file, and preserves section checkpoints. Permanent errors need manual review.
Use `resume` (automatic master flow) or the original `resume-batches` command (explicit files)
for codes not yet started. A nonzero extraction exit code means the run is not fully complete.

## Visual comparison is skipped

`tests/visual/` self-skips with the exact reason. The usual fixes:

```bash
pip install -e ".[visual]"                              # Pillow, numpy, scikit-image
sudo apt-get install -y libreoffice-calc poppler-utils  # soffice + pdftoppm
```

The design test also needs the four screenshots under `references/`, and the
baseline tests need `tests/visual/baselines/libreoffice/manifest.json`.

## "No renderer baseline manifest" / "does not match its manifest hash"

The approved LibreOffice baseline is missing, incomplete, corrupted or was
generated at a different DPI. Review the design-mode diff first and then
regenerate it deliberately:

```bash
python scripts/compare_excel_visual.py --mode design
python scripts/update_visual_baseline.py --confirm
```

Never regenerate the baseline just to make a failing test pass: a baseline
failure means the rendered workbook changed.

## Baseline comparison fails after an intentional format change

That is the expected signal. Inspect `artifacts/visual/diffs/baseline-*.png`
and the normalized pairs in `artifacts/visual/normalized/`. If the change is
intended, re-approve the baseline with `python scripts/update_visual_baseline.py
--confirm` and commit the regenerated PNGs plus `manifest.json`.

## Design SSIM looks "low" (0.4–0.6)

Design mode compares an Excel screenshot with a LibreOffice render. Different
font rasterization and anti-aliasing cap SSIM well below 1.0 even when the
layout is correct, so the thresholds are tolerant (mean ≤ 0.18, SSIM ≥ 0.35)
and are paired with exact `openpyxl` structural assertions. Use baseline mode
when you need a strict, pixel-level regression signal.
