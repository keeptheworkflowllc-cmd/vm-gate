#!/usr/bin/env python3
"""VM verification gate suite runner.

Runs, in order:
  1. Non-ASCII scan (shared ascii_gate.py helper, by full path, subprocess)
  2. PSScriptAnalyzer through ~/pwsh/pwsh with the committed settings file
  3. ruff check on .py files

Usage:
    python3 gate.py --target <dir>

Prints a PASS n/n verdict. Exit 0 when every gate passes, 1 when any gate
finds problems, 2 when a required tool is missing or the target is unusable.
A missing tool is a loud failure: the gate is reported MISSING and the run
still executes the other gates, but the verdict is never a pass.

Read-only on the target: no gate modifies, moves, or deletes anything under
--target (ruff runs with --no-cache; the other gates only read).

Stdlib only. This file is ASCII-only.

Test hooks (env vars, for testing missing-tool behaviour only):
    VM_GATE_ASCII_HELPER  path to the ASCII helper (default: the frozen path)
    VM_GATE_PWSH          path to the pwsh binary (default: ~/pwsh/pwsh)
    VM_GATE_RUFF          path to the ruff binary (default: PATH, then
                          ~/.local/bin/ruff)
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GATE_DIR = Path(__file__).resolve().parent
HOME = Path.home()

DEFAULT_ASCII_HELPER = GATE_DIR / "ascii_gate.py"
SHARED_ASCII_HELPER = (
    HOME / "workspace" / "custom-skills" / "powershell-51-authoring"
    / "scripts" / "ascii_gate.py"
)
DEFAULT_PWSH = HOME / "pwsh" / "pwsh"
SETTINGS = GATE_DIR / "PSScriptAnalyzerSettings.psd1"
RUFF_CONFIG = GATE_DIR / "ruff.toml"

WARN_EXTENSIONS = ".py,.js,.html,.pyw"


def resolve_ruff():
    """Find the ruff binary: env override, PATH, then ~/.local/bin/ruff."""
    override = os.environ.get("VM_GATE_RUFF")
    if override:
        return override
    found = shutil.which("ruff")
    if found:
        return found
    local = HOME / ".local" / "bin" / "ruff"
    if local.is_file():
        return str(local)
    return None


def ps_quote(text):
    """Quote a string for a PowerShell single-quoted literal."""
    return "'" + text.replace("'", "''") + "'"


def run_gate_ascii(target):
    """Gate 1: non-ASCII scan through the shared helper."""
    helper = os.environ.get("VM_GATE_ASCII_HELPER")
    if not helper:
        # Vendored copy next to this file first (self-contained repo),
        # then the shared copy owned by the powershell-51-authoring skill.
        if DEFAULT_ASCII_HELPER.is_file():
            helper = str(DEFAULT_ASCII_HELPER)
        else:
            helper = str(SHARED_ASCII_HELPER)
    if not Path(helper).is_file():
        return "MISSING", [
            "MISSING TOOL: ASCII helper not found at " + helper,
            "The ASCII gate was NOT run. Expected the shared helper at the "
            "frozen path above (owned by the powershell-51-authoring skill).",
        ]
    cmd = [
        sys.executable, helper,
        "--warn-extensions", WARN_EXTENSIONS,
        str(target),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    if proc.returncode == 0:
        return "PASS", lines or ["ASCII gate: no output (clean)."]
    return "FAIL", lines or ["ASCII gate failed with no output."]


def run_gate_pssa(target):
    """Gate 2: PSScriptAnalyzer, Error + Warning as failures."""
    pwsh = os.environ.get("VM_GATE_PWSH") or str(DEFAULT_PWSH)
    if not Path(pwsh).is_file():
        return "MISSING", [
            "MISSING TOOL: pwsh not found at " + pwsh,
            "The PSScriptAnalyzer gate was NOT run.",
        ]
    ps_files = sorted(target.rglob("*.ps1")) + sorted(target.rglob("*.psm1"))
    if not ps_files:
        return "PASS", ["PSScriptAnalyzer: no .ps1/.psm1 files under target."]
    script = (
        "$ErrorActionPreference = 'Stop'\n"
        "$results = Invoke-ScriptAnalyzer -Path " + ps_quote(str(target))
        + " -Recurse -Settings " + ps_quote(str(SETTINGS))
        + " -Severity Error,Warning\n"
        "foreach ($r in $results) {\n"
        "    \"$($r.Severity): $($r.ScriptName):$($r.Line): "
        "$($r.RuleName): $($r.Message)\"\n"
        "}\n"
        "if ($results.Count -gt 0) { exit 1 } else { exit 0 }\n"
    )
    with tempfile.NamedTemporaryFile(
        "w", suffix=".ps1", prefix="vm-gate-pssa-", delete=False
    ) as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", tmp_path],
            capture_output=True, text=True,
        )
    finally:
        os.unlink(tmp_path)
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    if proc.returncode == 0:
        return "PASS", lines or ["PSScriptAnalyzer: no findings."]
    return "FAIL", lines or ["PSScriptAnalyzer failed with no output."]


def run_gate_ruff(target):
    """Gate 3: ruff check on .py files."""
    ruff = resolve_ruff()
    if not ruff or not Path(ruff).is_file():
        return "MISSING", [
            "MISSING TOOL: ruff binary not found "
            "(checked VM_GATE_RUFF, PATH, and ~/.local/bin/ruff).",
            "The ruff gate was NOT run. Install with: "
            "pip install --user --break-system-packages ruff",
        ]
    py_files = sorted(target.rglob("*.py"))
    pyw_files = sorted(target.rglob("*.pyw"))
    if not py_files and not pyw_files:
        return "PASS", ["ruff: no .py/.pyw files under target."]
    # Ruff's directory discovery skips .pyw, so pass those files
    # explicitly; the directory argument still covers the .py files.
    cmd = [
        ruff, "check",
        "--config", str(RUFF_CONFIG),
        "--no-cache",
        str(target),
    ] + [str(p) for p in pyw_files]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    if proc.returncode == 0:
        return "PASS", lines or ["ruff: no findings."]
    return "FAIL", lines or ["ruff failed with no output."]


GATES = [
    ("1. ASCII scan", run_gate_ascii),
    ("2. PSScriptAnalyzer", run_gate_pssa),
    ("3. ruff check", run_gate_ruff),
]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="VM verification gate suite: ASCII scan, "
        "PSScriptAnalyzer (5.1 target), ruff."
    )
    parser.add_argument("--target", required=True,
                        help="Directory to check (read-only).")
    args = parser.parse_args(argv)

    target = Path(args.target).expanduser()
    if not target.is_dir():
        print("ERROR: --target is not an existing directory: " + str(target),
              file=sys.stderr)
        return 2

    print("VM gate suite, target: " + str(target))
    passed = 0
    failed_names = []
    missing_names = []
    for name, fn in GATES:
        print("--- " + name + " ---")
        try:
            status, lines = fn(target)
        except Exception as exc:  # fail loudly, never silently skip
            status, lines = "FAIL", [
                "Gate runner error: " + type(exc).__name__ + ": " + str(exc)
            ]
        for line in lines:
            print("    " + line)
        print("    => " + status)
        if status == "PASS":
            passed += 1
        elif status == "MISSING":
            missing_names.append(name)
            failed_names.append(name + " (MISSING TOOL)")
        else:
            failed_names.append(name)

    total = len(GATES)
    if passed == total:
        print("PASS %d/%d" % (passed, total))
        return 0
    print("FAIL %d/%d - failed gates: %s"
          % (passed, total, "; ".join(failed_names)))
    if missing_names:
        print("MISSING TOOL(S): %s - a gate that cannot run is a failure, "
              "never a skip." % "; ".join(missing_names))
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
