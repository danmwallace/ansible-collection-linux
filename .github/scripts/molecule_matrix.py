#!/usr/bin/env python3
"""Emit the molecule scenario matrix for the CI workflow.

Every roles/<role>/molecule/<scenario>/molecule.yml is a candidate. On a pull
request only the scenarios of roles the PR touches run, plus the scenarios of
roles that call a touched role (found by its FQCN, e.g. danmwallace.docker.common,
anywhere under the calling role). A change outside roles/ that can affect a run
(galaxy.yml, plugins/, .config/molecule/, the CI workflow, this script, ...)
runs everything. Pushes to main and manual runs always run everything.

Scenarios that cannot run on a GitHub-hosted runner are listed, with the
reason, in .github/molecule-exclude.txt as "<role>/<scenario>: <reason>".

This file is kept identical across the danmwallace.* collections; per-repo
differences belong in molecule-exclude.txt.

Writes `scenarios=<json list of {"role", "scenario"}>` to $GITHUB_OUTPUT and a
short table to $GITHUB_STEP_SUMMARY.
"""

import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]

# Changed paths outside roles/ that cannot change a molecule result.
IRRELEVANT = re.compile(
    r"""^(
        [^/]+\.md
      | docs/.*
      | changelogs/.*
      | renovate\.json
      | .*\.tar\.gz
      | \.github/workflows/release\.yml
      | \.github/scripts/(sync_tags|release_guard)\.py
      | \.github/(ISSUE_TEMPLATE|PULL_REQUEST_TEMPLATE).*
    )$""",
    re.VERBOSE,
)


def collection_name():
    text = (ROOT / "galaxy.yml").read_text()
    namespace = re.search(r"^namespace:\s*['\"]?([\w]+)", text, re.M).group(1)
    name = re.search(r"^name:\s*['\"]?([\w]+)", text, re.M).group(1)
    return f"{namespace}.{name}"


def all_scenarios():
    for mol in sorted(ROOT.glob("roles/*/molecule/*/molecule.yml")):
        yield mol.parts[-4], mol.parts[-2]


def excluded():
    path = ROOT / ".github" / "molecule-exclude.txt"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, reason = line.partition(":")
        out[key.strip()] = reason.strip()
    return out


def role_references(fqcn_prefix):
    """Map each role to the set of collection roles it names by FQCN (itself included)."""
    pattern = re.compile(re.escape(fqcn_prefix) + r"\.([a-z0-9_]+)")
    refs = {}
    for role_dir in sorted((ROOT / "roles").iterdir()):
        if not role_dir.is_dir():
            continue
        names = {role_dir.name}
        for f in role_dir.rglob("*"):
            if f.is_file() and f.suffix in {".yml", ".yaml", ".j2"}:
                names.update(pattern.findall(f.read_text(errors="ignore")))
        refs[role_dir.name] = names
    return refs


def changed_files(base):
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def select(scenarios, event, base):
    if event != "pull_request" or not base:
        return scenarios, "full run"
    files = changed_files(base)
    touched = set()
    for f in files:
        m = re.match(r"roles/([^/]+)/", f)
        if m:
            touched.add(m.group(1))
        elif not IRRELEVANT.match(f):
            return scenarios, f"full run ({f} changed)"
    refs = role_references(collection_name())
    keep = [s for s in scenarios if refs.get(s["role"], {s["role"]}) & touched]
    return keep, f"roles touched: {', '.join(sorted(touched)) or 'none'}"


def main():
    skip = excluded()
    unknown = set(skip) - {f"{r}/{s}" for r, s in all_scenarios()}
    if unknown:
        sys.exit(f"molecule-exclude.txt names scenarios that do not exist: {sorted(unknown)}")
    scenarios = [
        {"role": r, "scenario": s} for r, s in all_scenarios() if f"{r}/{s}" not in skip
    ]
    chosen, why = select(scenarios, os.environ.get("EVENT_NAME", ""), os.environ.get("BASE_SHA", ""))

    lines = [f"### Molecule scenarios: {len(chosen)} ({why})", ""]
    lines += [f"- `{s['role']}/{s['scenario']}`" for s in chosen]
    if skip:
        lines += ["", "Excluded on GitHub runners:", ""]
        lines += [f"- `{k}`: {v}" for k, v in sorted(skip.items())]
    report = "\n".join(lines) + "\n"
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write(report)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"scenarios={json.dumps(chosen)}\n")


if __name__ == "__main__":
    main()
