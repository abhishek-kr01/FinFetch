"""Scan publishable working-tree files without opening ignored local secrets."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args])


def main() -> int:
    scanner = sys.argv[1] if len(sys.argv) > 1 else "gitleaks"
    files = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split(
        b"\0"
    )
    with tempfile.TemporaryDirectory(prefix="finfetch-gitleaks-") as directory:
        snapshot = Path(directory) / "files"
        snapshot.mkdir()
        count = 0
        for name in sorted(set(files) - {b""}):
            relative = Path(name.decode("utf-8"))
            if relative.is_symlink():
                raise ValueError(f"Review symlink before scanning: {relative}")
            if not relative.is_file():
                continue
            target = snapshot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(relative, target)
            count += 1
        print(f"Scanning {count} publishable files with full redaction.", flush=True)
        report = Path(directory) / "findings.json"
        status = subprocess.call(
            [
                scanner,
                "dir",
                "--redact=100",
                "--no-banner",
                "--report-format",
                "json",
                "--report-path",
                str(report),
                str(snapshot),
            ]
        )
        if report.is_file():
            for finding in json.loads(report.read_text(encoding="utf-8")):
                location = Path(finding["File"])
                if location.is_absolute():
                    location = location.relative_to(snapshot)
                print(f"{location}:{finding['StartLine']} [{finding['RuleID']}]")
        return status


if __name__ == "__main__":
    raise SystemExit(main())
