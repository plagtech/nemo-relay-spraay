# nemo-relay-spraay

A [NeMo Relay](https://github.com/NVIDIA/NeMo-Relay) worker plugin for multi-recipient stablecoin
payouts through the [Spraay](https://gateway.spraay.app) gateway. It installs and runs on a Relay
1.0.1 host.

**The plugin builds an unsigned batch transaction; the app signs and broadcasts it.** The worker
holds no key, depends on no signing library, and never moves batch funds. The x402 access fee is
paid by a callback in your application, so the key that pays it stays in your application too.

It runs as a separate process, built on `nemo-relay-plugin`, so it isn't tied to the host's language.

## How it works

A host runs the managed tool `spraay_build_batch` and the worker handles it:

| Order | Surface | What it does |
|---|---|---|
| 1 | Conditional-execution guardrail | Refuses malformed batches before any network call: chain, recipient count, addresses, amounts. |
| 2 | Request intercept | Converts human amounts to raw base units, exactly once. |
| 3 | Sanitizers | Keep recipient addresses, the sender, and calldata out of emitted events. |
| 4 | Execution intercept | Runs the free checks, calls the gateway, verifies the response, and returns it. |
| 5 | Metadata injector and subscriber | Put human and raw amounts, protocol fee, and access-fee receipt on events, and emit a `spraay.batch.built` mark. |

Other tools pass through untouched.

## Costs

- **Access fee:** $0.02 per `batch/execute` call, charged by the Spraay gateway over x402 and paid
  by your callback, not by the worker. The worker offers the callback only payment options within
  `max_access_fee_raw` (default 20000, which is $0.02 in USDC). On Base, the gateway currently
  quotes `0x86e43BD1d94802bcF431707b67ff4c8F5B7267Ec` as the fee address.
- **Protocol fee:** 0.3% of the batch total, included in the transaction the app signs.
- **Gas:** paid by the app when it broadcasts.

Validation and estimate calls are free, and a declined payment spends nothing.

## Platforms

| Platform | Status |
|---|---|
| linux-x86_64 | Tested in CI (Python 3.11, 3.14) |
| linux-arm64 | Tested in CI (Python 3.11, 3.14) |
| macos-arm64 | Tested in CI (Python 3.11, 3.14) |
| windows-x86_64 | Tested in CI (Python 3.11, 3.14); tested locally |

The [CI workflow](https://github.com/plagtech/nemo-relay-spraay/actions/workflows/ci.yml)
([source](.github/workflows/ci.yml)) runs lint and the test suite, builds the platform's release
archive, installs, enables and validates it with the Relay 1.0.1 CLI, and starts the worker through
the Relay host. Release archives are published for these four platforms only.

## Install

Requires a Relay 1.0.1 host and CLI (`pip install "nemo-relay[cli]>=1.0.1,<2.0"`). Relay builds the
worker's own Python environment from the release archive, so review the archive digest before you
approve it:

```bash
nemo-relay plugins install github:plagtech/nemo-relay-spraay@nemo-relay-spraay-2.0.0 --user --print-sha256
# Compare the printed digest with the release's .sha256 file, then:
nemo-relay plugins install github:plagtech/nemo-relay-spraay@nemo-relay-spraay-2.0.0 --user --no-enable \
  --approve-sha256 sha256:<printed digest>
nemo-relay plugins enable plagtech.spraay_batch
nemo-relay plugins validate plagtech.spraay_batch
```

Installing from a `github:` source needs the GitHub CLI (`gh`) on PATH; Relay uses it to download
the release assets. To install a downloaded archive instead, use `file:<path to archive>` as the
source with the same `--print-sha256` and `--approve-sha256` steps.

### Release public key

The worker is signed with the release key, and Relay will not install a signed worker unless host
policy trusts that key. Before installing, add this to your `plugins.toml`:

```toml
[plugins.policy.overrides."plagtech.spraay_batch"]
trusted_public_keys = ["ed25519:/bvIHGe/15C4LT0cKF51jcAP75E+YErFsxWPJhCQuYQ="]
```

The same key is in [`keys/release-ed25519.pub`](keys/release-ed25519.pub). Relay uses it to check
the signature in `nemo_relay_spraay/worker.py.sig` against `worker.py`.

### Windows setup

- **`NEMO_RELAY_PYTHON`:** set it to the `python.exe` of a full CPython 3.11+ install. Relay
  creates the worker's environment from that interpreter. In local testing, the Microsoft Store
  `python` alias and a virtual environment's `python.exe` both failed at that step.
- **Short config path:** with Windows long paths disabled, environment setup failed under a deep
  Relay config directory. Either enable long paths or point `XDG_CONFIG_HOME` at a short directory,
  for example `C:\nr`.

## Use

The host runs the tool through a managed wrapper. In Python:

```python
import nemo_relay
from nemo_relay import plugin, tools


def decline_payment(args):
    # Only called when the gateway asks for x402 payment. Returning no headers spends nothing.
    # See examples/x402_callback.py for a callback that pays.
    return nemo_relay.ToolExecutionResult({}, None)


async with await plugin.initialize(plugin.PluginConfig(components=[])):
    outcome = await tools.execute(
        "spraay_build_batch",
        {
            "chain": "base",
            "token": "USDC",
            "sender": "0x000000000000000000000000000000000000dEaD",
            "payments": [
                {"to": "0x1111111111111111111111111111111111111111", "amount": "1.50"},
                {"to": "0x2222222222222222222222222222222222222222", "amount": "2.25"},
            ],
        },
        decline_payment,
    )

# With a callback that pays, outcome.result holds the unsigned transaction. For ERC-20 tokens,
# the app first approves outcome.result["approval_required"], then signs and broadcasts
# outcome.result["transaction"].
```

Amounts are decimal strings in human units. Pass `decimals` for any token that isn't one of the
gateway's popular symbols.

Building a batch relies on an execution intercept, so it needs a host that runs the tool through a
managed wrapper (`tools.execute`, `toolCallExecute`, `tool_call_execute`). Hosts that only report
tool activity through hooks own the tool call themselves, so expect the guardrail and events to be
the most that can apply there.

### The payment callback

The tool's callback is the payment hook. A Python function can't cross a process boundary, but the
worker can call back into the host, so this works from any language and the key never leaves your app.

- The callback receives `{"spraay_payment_challenge": {"url", "accepts", "body"}}`, holding only options within the fee cap.
- Return `{"headers": {...}}` to pay. The worker retries once and never retries a rejected payment.
- Return anything else to decline. The tool then returns `{"status": "payment_required", "challenge": ...}`, with nothing spent.

`examples/x402_callback.py` is a runnable host with a paying callback built on the x402 SDK. It spends
nothing unless you pass `--pay`, and that callback signs only the expected fee (Base USDC, 20000 raw
units, to the fee address above), once per run. Its dependencies are in the `example` group
(`uv sync --group example`), not in the plugin's own, because the callback and its key belong to your
application.

## Safety checks

- Floats and amounts with too many decimal places are refused rather than rounded.
- Free validation and estimate calls run before any paid call. `estimate.supported` decides whether a chain can be used.
- The response is checked before you get it: decimals, chain id, recipient count, totals, approval
  amount, and that the calldata encodes every requested recipient and amount.

## Configuration

Set under `[plugins.dynamic.config]` in `plugins.toml`.

| Field | Default | Meaning |
|---|---|---|
| `chains` | `["base", "peaq"]` | Enabled chains, a subset of the defaults. |
| `max_recipients` | `200` | Recipient limit, from 1 to 200. |
| `redact_recipients` | `true` | Remove addresses and calldata from emitted events. |
| `priority` | `10` | Middleware priority. |
| `max_access_fee_raw` | `20000` | Largest access fee, in raw units, offered to the callback. |
| `gateway_url` | `https://gateway.spraay.app` | Gateway base URL. When unset, the worker uses `SPRAAY_GATEWAY_URL` if set, else the default. |

Relay passes no host environment variables to a worker unless its manifest names them. This
manifest sets `forward_env = ["SPRAAY_GATEWAY_URL"]` and names nothing else, so that is the only
host variable the worker can read. Restart or reactivate the plugin after changing it.

## Development

```bash
uv sync --all-groups
uv run pytest
```

Tests run offline and replay `docs/live-execute-proof.json`, a recorded response from one real paid
`batch/execute` call. `docs/live-execute-proof-relay-1.0.1.json` records a later paid call through a
Relay 1.0.1 host and the installed worker, with its on-chain receipt check. Neither unsigned batch
transaction in `docs/` was ever signed or broadcast.

All logic stays in `nemo_relay_spraay/worker.py` because the manifest digest covers only that file.
If you change it, update `integrity.sha256` in `relay-plugin.toml`; a test fails until you do. A
signed release also needs a new signature; see [RELEASE.md](RELEASE.md).

`scripts/build_release.py` builds the release archives, checksum files and metadata from a commit,
and `scripts/smoke_installed.py` starts an installed worker through the Relay host.

## License

Apache-2.0
