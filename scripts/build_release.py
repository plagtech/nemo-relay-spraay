# SPDX-License-Identifier: Apache-2.0
"""Build the release archives that `nemo-relay plugins install github:...` expects.

For each platform this writes, into the output directory:

    <tag>-<platform>.tar.gz (or .zip on Windows)   the bundle, one root directory
    <tag>-<platform>.tar.gz.sha256                 "<hex>  <asset>\\n"
    <tag>-<platform>.tar.gz.json                   name, version, platform, sha256, verified

``<tag>`` is ``nemo-relay-spraay-<version>``. The installer requires the release tag to equal
``<name>-<version>`` from the JSON. The worker is pure Python, so every archive has the same
contents; the installer still picks an asset by platform name.

Archives come from ``git archive`` of a commit, so untracked files such as ``.env`` can never be
packaged. ``verified`` is set only after a Relay 1.x CLI has opened the archive, checked its
manifest, Relay range and artifact digest, and printed the same archive digest. Pass ``--cli``
when ``nemo-relay`` is not on PATH.

Signing is a separate, manual step: see RELEASE.md. This script never touches a key.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "nemo-relay-spraay"
# Only the platforms the CI workflow installs and runs on. Relay also names linux-musl-x86_64 and
# linux-musl-arm64, which are not built until CI covers them. Relay does not support Python workers
# on native Windows ARM64, so no asset is built for it.
PLATFORMS = ("linux-x86_64", "linux-arm64", "macos-arm64", "windows-x86_64")


def run(args: list[str], **kwargs: object) -> str:
    result = subprocess.run(args, capture_output=True, text=True, **kwargs)  # type: ignore[call-overload]
    if result.returncode != 0:
        raise SystemExit(f"{' '.join(args[:3])} ... failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def package_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def relay_digest(cli: str, archive: Path) -> str:
    """Let the Relay CLI open the archive and report the digest it would ask a user to approve."""
    with tempfile.TemporaryDirectory() as config_home:
        env = {**os.environ, "XDG_CONFIG_HOME": config_home}
        output = run([cli, "plugins", "install", f"file:{archive}", "--user", "--print-sha256"], env=env)
    return output.strip().splitlines()[-1]


def build(commit: str, out: Path, platforms: list[str], cli: str) -> list[Path]:
    version = package_version()
    tag = f"{NAME}-{version}"
    resolved = run(["git", "-C", str(ROOT), "rev-parse", "--verify", f"{commit}^{{commit}}"]).strip()
    committed = run(["git", "-C", str(ROOT), "show", "-s", "--format=%cI", resolved]).strip()
    dirty = bool(run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"]).strip())
    relay_version = run([cli, "--version"]).strip()
    if not relay_version.startswith("nemo-relay 1."):
        raise SystemExit(f"needs a Relay 1.x CLI, found {relay_version!r}")
    out.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for platform in platforms:
        if platform not in PLATFORMS:
            raise SystemExit(f"unknown platform {platform!r}; choose from {', '.join(PLATFORMS)}")
        extension = "zip" if platform.startswith("windows-") else "tar.gz"
        asset = f"{tag}-{platform}.{extension}"
        archive = out / asset
        # Archive the commit's tree, not the commit: a commit adds a pax global header to the tar,
        # which Relay refuses as a special file. --mtime keeps the bytes reproducible per commit.
        # autocrlf=false keeps worker.py byte-identical to the digest in relay-plugin.toml.
        run(
            [
                "git", "-C", str(ROOT), "-c", "core.autocrlf=false", "archive", f"--mtime={committed}",
                f"--format={extension}", f"--prefix={tag}/", f"--output={archive}", f"{resolved}^{{tree}}",
            ]
        )  # fmt: skip
        digest = sha256_file(archive)
        reported = relay_digest(cli, archive)
        if reported != f"sha256:{digest}":
            raise SystemExit(f"{asset}: Relay reported {reported}, expected sha256:{digest}")
        (out / f"{asset}.sha256").write_bytes(f"{digest}  {asset}\n".encode())
        metadata = {
            "name": NAME,
            "version": version,
            "platform": platform,
            "repository_commit": resolved,
            "repository_dirty": dirty,
            "relay": {"version_output": relay_version},
            "sha256": digest,
            "verified": True,
        }
        (out / f"{asset}.json").write_bytes((json.dumps(metadata, indent=2) + "\n").encode())
        written.append(archive)
        print(f"{asset}  sha256:{digest}")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--commit", default="HEAD", help="commit to package (default: HEAD)")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "release", help="output directory")
    parser.add_argument("--platform", action="append", dest="platforms", help="repeatable; default: all four")
    parser.add_argument("--cli", default=shutil.which("nemo-relay"), help="path to a Relay 1.x nemo-relay CLI")
    args = parser.parse_args()
    cli = shutil.which(args.cli) if args.cli else None
    if not cli:
        raise SystemExit("nemo-relay CLI not found; install nemo-relay[cli] or pass --cli")
    build(args.commit, args.out.resolve(), args.platforms or list(PLATFORMS), str(Path(cli).resolve()))


if __name__ == "__main__":
    sys.exit(main())
