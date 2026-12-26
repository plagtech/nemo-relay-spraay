# Changelog

## 2.0.0

**Breaking: Relay 0.11.x hosts are no longer supported.** This release targets the NeMo Relay 1.0
worker protocol, `nvidia.nemo.relay.worker.v1`, and requires Relay `>=1.0.0,<2.0`. A 0.11.x host
cannot load it. For a 0.11.x host, use version 1.0.0 from commit `92fcd75` on `main`.

### Changed

- The manifest declares `worker_protocol = "nvidia.nemo.relay.worker.v1"` (was `grpc-v1`) and
  `relay = ">=1.0.0,<2.0"`.
- The worker depends on `nemo-relay-plugin>=1.0.1,<2.0` and `httpx>=0.27,<0.30`. The worker code
  itself is unchanged; the SDK calls it uses are the same in 1.0.1.
- Installation uses Relay 1.0's managed flow: `nemo-relay plugins install` from a GitHub release or
  a local archive, with the archive digest reviewed and approved, instead of `plugins add` and a
  host-wide `integrity_only` policy.
- Release archives are published for linux-x86_64, linux-arm64, macos-arm64 and windows-x86_64,
  the platforms CI installs and runs on.
- `examples/x402_callback.py` pays only Spraay's current Base fee address,
  `0x86e43BD1d94802bcF431707b67ff4c8F5B7267Ec`, and declines the retired one.

### Added

- `forward_env = ["SPRAAY_GATEWAY_URL"]`: a Relay 1.0 worker sees no host environment variables
  unless the manifest names them, so the gateway URL override is forwarded explicitly. The
  `gateway_url` config value still takes precedence.
- `scripts/build_release.py`, which builds reproducible release archives, `.sha256` files and JSON
  metadata from a commit, and checks each archive with the Relay CLI.
- `scripts/smoke_installed.py` and a CI workflow that installs, validates and starts the worker on
  each release platform.
- Tests for the 1.0 contract: tool execution context variants, downstream error propagation,
  isolated-mode imports, gateway URL forwarding, and manifest validation with the Relay CLI.
- `docs/live-execute-proof-relay-1.0.1.json`, a paid call through a Relay 1.0.1 host with its
  on-chain receipt check.
- `RELEASE.md`, the signing and release steps.

## 1.0.0

Not tagged or published as a release; the version on `main` up to commit `92fcd75`.

- The `spraay_build_batch` worker for Relay 0.11 (`grpc-v1`).
