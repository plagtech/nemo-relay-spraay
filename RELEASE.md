# Releasing nemo-relay-spraay

Version 2.0.0, tag `nemo-relay-spraay-2.0.0`. Relay requires the tag to equal `<name>-<version>`
from the archive metadata.

The maintainer generates and holds the Ed25519 signing key. The private key never goes into this
repository, CI, or any automated tool. Every command below runs from the repository root in a
POSIX shell (Linux, macOS, or Git Bash on Windows) with OpenSSL 3.x.

## What Relay 1.0.1 checks

Read from the Relay 1.0.1 source (`crates/plugin-host/src/dynamic/trust.rs`,
`crates/cli/src/plugins/lifecycle/installation.rs`):

- **Worker signature.** `integrity.signature` in `relay-plugin.toml` names a file, relative to the
  manifest, holding the base64 of a 64-byte Ed25519 signature over the exact bytes of
  `nemo_relay_spraay/worker.py`. An `ed25519:` prefix is allowed.
- **Trusted keys.** Host policy lists keys as `ed25519:<base64 of the raw 32-byte public key>`.
- **Archive signature.** For a Python worker installed from a `github:` release without
  `--approve-sha256`, Relay downloads `<asset>.sig` and verifies it as an Ed25519 signature over
  the UTF-8 string `sha256:<archive hex digest>`, in the same encoding.
- Once the manifest declares `integrity.signature`, Relay refuses to install the plugin, even with
  `--approve-sha256`, unless host policy trusts the signing key. The CI workflow handles this by
  reading `keys/release-ed25519.pub`.

## Signing order

1. Generate the key and record the public key.
2. Sign `worker.py`, add the signature to the manifest, commit.
3. Push and wait for CI to pass on that commit.
4. Build the archives from that commit.
5. Sign each archive digest.
6. Tag and publish.
7. Check the published release.

The worker signature is inside every archive, so the archives can only be built after step 2.
Archives built earlier, including any from before the signature commit, must not be published.

### 1. Generate the key (maintainer, outside the repository)

```bash
KEY=/path/outside/the/repo/spraay-release-ed25519.pem
openssl genpkey -algorithm ed25519 -out "$KEY"
chmod 600 "$KEY"

# The public key in the format Relay reads. This file is public and is committed.
mkdir -p keys
echo "ed25519:$(openssl pkey -in "$KEY" -pubout -outform DER | tail -c 32 | openssl base64 -A)" \
  > keys/release-ed25519.pub
cat keys/release-ed25519.pub
```

The public key lives in `keys/release-ed25519.pub` and in the README's "Release public key"
section. Users copy it into their host policy:

```toml
[plugins.policy.overrides."plagtech.spraay_batch"]
trusted_public_keys = ["ed25519:/bvIHGe/15C4LT0cKF51jcAP75E+YErFsxWPJhCQuYQ="]
```

### 2. Sign worker.py

Sign the committed bytes rather than the working tree file, so line-ending conversion cannot
change what is signed. Check that the digest matches the manifest first:

```bash
git show HEAD:nemo_relay_spraay/worker.py > /tmp/worker.py
sha256sum /tmp/worker.py        # must equal integrity.sha256 in relay-plugin.toml (shasum -a 256 on macOS)
grep '^sha256' relay-plugin.toml

openssl pkeyutl -sign -inkey "$KEY" -rawin -in /tmp/worker.py -out /tmp/worker.sig.bin
{ printf 'ed25519:'; openssl base64 -A -in /tmp/worker.sig.bin; printf '\n'; } \
  > nemo_relay_spraay/worker.py.sig

# Verify before committing.
openssl pkey -in "$KEY" -pubout -out /tmp/release-pub.pem
openssl pkeyutl -verify -pubin -inkey /tmp/release-pub.pem -rawin -in /tmp/worker.py \
  -sigfile /tmp/worker.sig.bin
```

Then add the signature line under `[integrity]` in `relay-plugin.toml`:

```toml
[integrity]
signature = "nemo_relay_spraay/worker.py.sig"
sha256 = "sha256:44140c6c474b39588f9a3dc8249af59970aa0753716e993f6f0c75f65b224adc"
```

Commit `nemo_relay_spraay/worker.py.sig`, `relay-plugin.toml`, `keys/release-ed25519.pub` and the
README public-key section together, with `git commit -s`. Then run the suite:

```bash
uv run --locked pytest -q -rs
```

`test_a_declared_signature_file_is_shipped` runs instead of skipping. The CLI manifest test now
expects the "no trusted_public_keys" error, because its throwaway config trusts no key.

If `worker.py` ever changes, its digest and this signature must both be redone before a release.

### 3. CI on the signature commit

Push the branch. On a signed manifest, CI writes `keys/release-ed25519.pub` into a throwaway host
policy, installs the archive, and requires `authenticity_state` to be `valid`. A missing key file
or a wrong key fails the job. Do not build release archives until all jobs pass.

### 4. Build the archives

From a clean checkout of the signature commit, with the locked environment (`uv sync --locked
--all-groups`) and the Relay 1.0.1 CLI on PATH:

```bash
git status --porcelain            # must print nothing
rm -rf dist/release
uv run --locked python scripts/build_release.py --commit <signature commit> --out dist/release
```

This writes, for each of linux-x86_64, linux-arm64, macos-arm64 (`.tar.gz`) and windows-x86_64
(`.zip`):

- `nemo-relay-spraay-2.0.0-<platform>.<ext>`
- `nemo-relay-spraay-2.0.0-<platform>.<ext>.sha256`
- `nemo-relay-spraay-2.0.0-<platform>.<ext>.json`

Check that every `.json` has `"repository_dirty": false` and the signature commit as
`repository_commit`. The archives are reproducible: rebuilding the same commit gives the same
digests.

### 5. Sign each archive digest

```bash
cd dist/release
ls nemo-relay-spraay-2.0.0-*.sha256    # must list exactly four files
for sum in nemo-relay-spraay-2.0.0-*.sha256; do
  asset="${sum%.sha256}"
  digest="$(cut -d' ' -f1 "$sum" 2>/dev/null)"
  # Refuse a missing file or anything that is not a 64-character hex digest.
  if [ ! -f "$asset" ] || ! printf '%s' "$digest" | grep -qE '^[0-9a-f]{64}$'; then
    echo "STOP: no valid digest for $sum"; break
  fi
  printf 'sha256:%s' "$digest" > /tmp/msg
  openssl pkeyutl -sign -inkey "$KEY" -rawin -in /tmp/msg -out /tmp/sig.bin
  openssl pkeyutl -verify -pubin -inkey /tmp/release-pub.pem -rawin -in /tmp/msg -sigfile /tmp/sig.bin
  { printf 'ed25519:'; openssl base64 -A -in /tmp/sig.bin; printf '\n'; } > "$asset.sig"
done
ls nemo-relay-spraay-2.0.0-*.sig       # must list exactly four files
cd ../..
```

The signed message is `sha256:` followed by the lowercase hex digest, with no trailing newline.

Remove the temporary files (`/tmp/worker.py`, `/tmp/*.bin`, `/tmp/msg`, `/tmp/release-pub.pem`).
None of them is secret, but none belongs in a release.

### 6. Tag and publish

Tag the signature commit `nemo-relay-spraay-2.0.0` and create the GitHub release for that tag with
exactly these 16 assets:

```
nemo-relay-spraay-2.0.0-linux-x86_64.tar.gz        (+ .sha256, .json, .sig)
nemo-relay-spraay-2.0.0-linux-arm64.tar.gz         (+ .sha256, .json, .sig)
nemo-relay-spraay-2.0.0-macos-arm64.tar.gz         (+ .sha256, .json, .sig)
nemo-relay-spraay-2.0.0-windows-x86_64.zip         (+ .sha256, .json, .sig)
```

Relay requires exactly one archive, `.sha256` and `.json` per platform, and at most one `.sig`.

### 7. Check the published release

In a throwaway Relay config whose `plugins.toml` trusts `keys/release-ed25519.pub`, install from
the release without `--approve-sha256`. This is the signed path, and it needs `gh` on PATH:

```bash
# gh also reads XDG_CONFIG_HOME, so pin it to its existing login first.
export GH_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/gh"   # Windows (Git Bash): "$APPDATA/GitHub CLI"
export XDG_CONFIG_HOME="$(mktemp -d)"      # on Windows, a short directory such as C:/nr-check
mkdir -p "$XDG_CONFIG_HOME/nemo-relay"
printf '[plugins.policy.overrides."plagtech.spraay_batch"]\ntrusted_public_keys = ["%s"]\n' \
  "$(cat keys/release-ed25519.pub)" > "$XDG_CONFIG_HOME/nemo-relay/plugins.toml"
nemo-relay plugins install github:plagtech/nemo-relay-spraay@nemo-relay-spraay-2.0.0 --user --no-enable
nemo-relay plugins enable plagtech.spraay_batch
nemo-relay plugins validate --json plagtech.spraay_batch    # authenticity_state must be "valid"
```

`plugins validate` exits 0 even when signature verification fails, so read `valid` and
`authenticity_state` in the JSON rather than relying on the exit code.

Set `GH_CONFIG_DIR` before changing `XDG_CONFIG_HOME`. `gh` keeps its login under
`$XDG_CONFIG_HOME/gh` when that variable is set, so pointing it at a throwaway directory hides the
login. Relay's `github:` install then fails before downloading anything, with `GitHub CLI failed:
To get started with GitHub CLI, please run: gh auth login`. `GH_CONFIG_DIR` only tells `gh` where
its existing config is; Relay's own config still goes to the throwaway directory.

Steps 1–5 were rehearsed with a throwaway key on a local clone. The signed `github:` install path
was first run against the published release `nemo-relay-spraay-2.0.0` on Windows x86_64 and passed:
`valid` was `true` and `authenticity_state` was `valid`. The same install on a host that trusts no
key was refused with `archive signature check failed: ... no trusted_public_keys are configured in
host policy`. The Windows `GH_CONFIG_DIR` line above was tested; the Linux and macOS line is
untested.
