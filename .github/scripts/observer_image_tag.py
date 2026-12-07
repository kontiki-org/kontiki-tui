"""Resolve an observer release for the publish workflow.

A tag observer-x.y.z publishes ghcr.io/<owner>/kontiki-observer:<version>
and the PyPI package kontiki-observer at that version. The prefix keeps the
tag off a kontiki-tui release.

workflow_dispatch sets INPUT_VERSION to the same tag. The checkout is that
tag, so observer/pyproject.toml still has to carry the same version.

GITHUB_REPOSITORY_OWNER and GITHUB_OUTPUT are set by Actions.
"""

import os
import re
import sys

TAG_RE = re.compile(r"^observer-[0-9]+\.[0-9]+\.[0-9]+$")
NAME_RE = re.compile(r'^name = "([^"]+)"', re.M)
VERSION_RE = re.compile(r'^version = "([^"]+)"', re.M)


def main():
    ref = os.environ.get("INPUT_VERSION") or os.environ["GITHUB_REF_NAME"]
    if not TAG_RE.match(ref):
        print(f"Tag must be observer-x.y.z, got: {ref}", file=sys.stderr)
        sys.exit(1)
    version = ref.removeprefix("observer-")
    text = open("observer/pyproject.toml", encoding="utf-8").read()
    match = NAME_RE.search(text)
    if match is None:
        print("observer/pyproject.toml has no package name", file=sys.stderr)
        sys.exit(1)
    name = match.group(1)
    pkg_version = VERSION_RE.search(text)
    if pkg_version is None:
        print("observer/pyproject.toml has no package version", file=sys.stderr)
        sys.exit(1)
    if pkg_version.group(1) != version:
        print(
            f"observer/pyproject.toml version {pkg_version.group(1)!r} "
            f"!= git tag {version!r}",
            file=sys.stderr,
        )
        sys.exit(1)
    command = f"{name} ="
    if not any(line.startswith(command) for line in text.splitlines()):
        print(f"No {name} console script in observer/pyproject.toml", file=sys.stderr)
        sys.exit(1)
    owner = os.environ["GITHUB_REPOSITORY_OWNER"].lower()
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
        handle.write(f"name={name}\n")
        handle.write(f"version={version}\n")
        handle.write(f"image=ghcr.io/{owner}/{name}:{version}\n")


if __name__ == "__main__":
    main()
