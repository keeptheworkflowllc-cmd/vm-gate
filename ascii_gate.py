#!/usr/bin/env python3
"""Shared ASCII gate for PowerShell deploy sets.

Scans files for bytes above 0x7F. Files with a fail extension
(.ps1, .cmd, .bat) fail the gate on any such byte. Files with a warn
extension only print warnings and never change the exit code.

Usage:
    python3 ascii_gate.py [--warn-extensions .py,.js,.html] <path>...

Each path is a file or a directory. Directories are scanned
recursively. Exit 0 when clean, 1 on any failing hit, 2 on a usage
error. Stdlib only.
"""
import argparse
import os
import sys

FAIL_EXTENSIONS = {".ps1", ".cmd", ".bat"}


def parse_extensions(value):
    extensions = set()
    for part in value.split(","):
        part = part.strip().lower()
        if not part:
            continue
        if not part.startswith("."):
            part = "." + part
        extensions.add(part)
    return extensions


def collect_files(paths):
    files = []
    for path in paths:
        if os.path.isfile(path):
            files.append(path)
        elif os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs.sort()
                for name in sorted(names):
                    files.append(os.path.join(root, name))
        else:
            raise ValueError("no such file or directory: " + path)
    return files


def scan_file(path):
    """Return a list of (line, byte value) for each byte above 0x7F."""
    hits = []
    with open(path, "rb") as handle:
        data = handle.read()
    line = 1
    for byte in data:
        if byte == 0x0A:
            line += 1
            continue
        if byte > 0x7F:
            hits.append((line, byte))
    return hits


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fail on non-ASCII bytes in PowerShell deploy sets.")
    parser.add_argument(
        "--warn-extensions", default="",
        help="Comma-separated extensions that warn only, for example .py,.js,.html")
    parser.add_argument(
        "paths", nargs="+", help="Files or directories to scan")
    args = parser.parse_args(argv)
    warn_extensions = parse_extensions(args.warn_extensions)
    try:
        files = collect_files(args.paths)
    except ValueError as exc:
        print("ascii_gate: " + str(exc), file=sys.stderr)
        return 2
    scanned = 0
    warnings = 0
    failures = 0
    for path in files:
        ext = os.path.splitext(path)[1].lower()
        if ext in FAIL_EXTENSIONS:
            kind = "FAIL"
        elif ext in warn_extensions:
            kind = "WARN"
        else:
            continue
        try:
            hits = scan_file(path)
        except OSError as exc:
            print("ERROR " + path + ": " + str(exc), file=sys.stderr)
            return 1
        scanned += 1
        for line, byte in hits:
            print(kind + " " + path + ":" + str(line)
                  + ": byte 0x" + format(byte, "02X"))
            if kind == "FAIL":
                failures += 1
            else:
                warnings += 1
    if failures:
        return 1
    if warnings:
        print("PASS: " + str(scanned) + " files scanned, "
              + str(warnings) + " warnings, no failing hits")
    else:
        print("PASS: " + str(scanned)
              + " files scanned, no non-ASCII bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
