# VM gate suite

One runner that runs the three VM-side static gates over a directory, prints a
`PASS n/n` verdict, and exits non-zero on any failure. Read-only on the
target: it never modifies, moves, or deletes anything under `--target`.

## Gates, in run order

1. **ASCII scan**  -  the helper `ascii_gate.py`, vendored in this
   repo (byte-identical to the copy owned by the
   powershell-51-authoring skill) and used by default; set
   `VM_GATE_ASCII_HELPER` to point at another copy if you prefer.
   Fails on any byte above 0x7F in `.ps1`/`.cmd`/`.bat` files; warns only on `.py`/`.js`/`.html`/`.pyw`.
   This is the gate that closes the em-dash hole: PSScriptAnalyzer alone
   does not flag an em dash as an error, it only surfaces indirectly as a
   BOM warning. `.pyw` is warn-only because Python reads UTF-8 fine; the
   warning still surfaces smart characters in widget sources.
2. **PSScriptAnalyzer**  -  through `~/pwsh/pwsh` with the committed
   `PSScriptAnalyzerSettings.psd1` on `.ps1` and `.psm1` files under the
   target. Severity Error plus Warning are failures. The settings file enables
   `PSUseCompatibleSyntax` with `TargetVersions @('5.1')`, so PS 7-only
   syntax (ternary, `??`, `ForEach-Object -Parallel`) is flagged as an error.
3. **ruff check**  -  on `.py` files under the target, with `ruff.toml`
   (`target-version = "py311"`, matching the laptop's Python 3.11). Catches
   undefined names, unused imports, syntax errors, and bug-prone patterns.
   `.pyw` files are passed to ruff explicitly, because ruff's directory
   discovery skips them and the widget lives in a `.pyw` file.

## How to run

```sh
python3 ~/workspace/dev-tools/vm-gate/gate.py --target <dir>
```

Exit codes: `0` every gate passed; `1` a gate found problems; `2` a required
tool is missing or the target is unusable. A missing tool is a loud failure:
the gate is reported `MISSING`, the other gates still run, and the verdict is
never a pass. Nothing is ever silently skipped.

## What each gate catches

- ASCII scan: the exact em-dash / smart-quote / non-breaking-space class that
  broke all three deployed KTSF launchers under PowerShell 5.1 (a BOM-less
  `.ps1` is read as CP1252 on US Windows, and UTF-8 byte 0x94 becomes a
  curly closing quote the parser treats as a string terminator).
- PSScriptAnalyzer: style and bug rules (aliases, unused variables,
  `Write-Host`, plain-text passwords), parse errors, and PS 7-only syntax
  via the 5.1 compatibility rule.
- ruff: the Python equivalent  -  undefined names, unused imports/variables,
  syntax errors, mutable default args, bare `except`, `os.system`.

## Honest limit

A VM pass means **"passed 5.1-target static checks"**, never "verified for
5.1". PSScriptAnalyzer runs under PowerShell 7 on Linux: it cannot catch
Windows-only cmdlets, COM / .NET Framework-only APIs, or runtime encoding
behaviour, and its compatibility rules are a heuristic, not a proof. The
only true 5.1 test is running the script on the laptop.

## Config choice

Ruff config lives in its own `ruff.toml` (not `pyproject.toml`) because the
gate suite is a tool, not a Python package  -  one file, one purpose, and the
runner passes it explicitly with `--config`, so a target directory's own
config can never change what the gate checks.

## Test hooks

For missing-tool testing only, the runner honours `VM_GATE_ASCII_HELPER`,
`VM_GATE_PWSH`, and `VM_GATE_RUFF` environment variables to override the
tool paths. Pointing one at a nonexistent path must make the run fail loudly
with exit code 2 and name the missing tool.
