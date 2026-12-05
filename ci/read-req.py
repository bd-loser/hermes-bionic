#!/usr/bin/env python3
"""Print the requirement a pinned dependency resolves to in THIS container.

Upstream keeps moving these between bare `==` pins, marker-gated pins
(`python_version >= '3.14'`) and source (git) pins. A literal grep matches
only the first form and then silently rots — that is how two separate builds
died, one at "could not parse psutil== pin" and one at "MISSING compatible
wheel for primp==2.0.2". So evaluate the markers against the *running*
interpreter, which is the one that will do the resolving, and print what
actually applies:

    pin<TAB><specifier>   e.g.  pin -> ==2.0.2
    url<TAB><url>                url -> git+https://github.com/...@<sha>

Usage: read-req.py <pyproject.toml> <distribution-name>
"""

from __future__ import annotations

import sys
import tomllib

from pip._vendor.packaging.markers import default_environment
from pip._vendor.packaging.requirements import Requirement


def applicable(project: dict, want: str, env: dict) -> Requirement | None:
    """The requirement for `want` whose marker this environment satisfies."""
    pool = list(project["dependencies"])
    for extra in project.get("optional-dependencies", {}).values():
        pool.extend(extra)
    for raw in pool:
        req = Requirement(raw)
        if req.name.lower() != want:
            continue
        if req.marker and not req.marker.evaluate(env):
            continue
        return req
    return None


def main(pyproject_path: str, name: str) -> None:
    project = tomllib.load(open(pyproject_path, "rb"))["project"]
    env = default_environment()
    req = applicable(project, name.lower(), env)
    if req is None:
        sys.exit(
            f"no {name} requirement applies to "
            f"{env['sys_platform']}/py{env['python_version']}"
        )
    print(f"url\t{req.url}" if req.url else f"pin\t{req.specifier}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: read-req.py <pyproject.toml> <distribution-name>")
    main(sys.argv[1], sys.argv[2])
