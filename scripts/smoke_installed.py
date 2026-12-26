# SPDX-License-Identifier: Apache-2.0
"""Start an installed and enabled worker through the Relay Python host, without network access.

Run after `nemo-relay plugins install` and `plugins enable`, with the same XDG_CONFIG_HOME. It
checks that Relay selects the plugin, starts the worker in its verified environment, completes
the nvidia.nemo.relay.worker.v1 handshake, and that the guardrail refuses a malformed batch
before the app callback runs. Needs the `example` dependency group (nemo-relay).
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import nemo_relay
from nemo_relay import plugin, tools

PLUGIN_ID = "plagtech.spraay_batch"
TOOL = "spraay_build_batch"


async def main() -> int:
    called: list[Any] = []

    async def app_callback(args: Any) -> nemo_relay.ToolExecutionResult:
        called.append(args)
        return nemo_relay.ToolExecutionResult({}, None)

    malformed = {"chain": "ethereum", "token": "USDC", "sender": "0x" + "1" * 40, "payments": []}
    async with await plugin.initialize(plugin.PluginConfig(components=[])) as activation:
        selected = [item["plugin_id"] for item in activation.report["dynamic_plugins"] if item["selected"]]
        if PLUGIN_ID not in selected:
            print(f"{PLUGIN_ID} was not selected: {activation.report['dynamic_plugins']}", file=sys.stderr)
            return 1
        try:
            outcome = await tools.execute(TOOL, malformed, app_callback)
        except Exception as error:  # noqa: BLE001 - Relay surfaces the guardrail denial as an exception
            message = str(error)
        else:
            print(f"guardrail did not block the malformed batch: {outcome.result}", file=sys.stderr)
            return 1
    if "guardrail rejected" not in message or called:
        print(f"unexpected outcome: {message!r}, app callback calls: {len(called)}", file=sys.stderr)
        return 1
    print(f"worker started and selected; guardrail blocked: {message}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
