"""Discover tools and invoke a read via the official SDK. Run from the trusted project root."""

import argparse
import asyncio
import json
import os
import sys

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


async def invoke(session: ClientSession, repo: str, symbol: str) -> None:
    await session.initialize()
    discovered = await session.list_tools()
    print("Discovered", sorted(t.name for t in discovered.tools))
    response = await session.call_tool(
        "find_symbol", {"repository": repo, "symbol": symbol}
    )
    if response.isError or not response.structuredContent:
        raise RuntimeError(
            "Symbol lookup failed. Check repository grant and publication."
        )
    result = response.structuredContent
    print(json.dumps(result, indent=2))
    if result["items"]:
        match = result["items"][0]
        context = await session.call_tool(
            "get_file_context",
            {
                "repository": repo,
                "commit": result["commit"],
                "path": match["path"],
                "start": match["start"],
                "end": min(match["end"], match["start"] + 19),
            },
        )
        if context.isError:
            raise RuntimeError("Source context unavailable. Check commit and range.")
        print(json.dumps(context.structuredContent, indent=2))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repository")
    parser.add_argument("symbol")
    parser.add_argument("--http", action="store_true")
    args = parser.parse_args()
    key = os.environ["ATLAS_CLIENT_KEY"]
    if args.http:
        async with httpx.AsyncClient(
            headers={"X-API-Key": key}, timeout=60, trust_env=False
        ) as client:
            async with (
                streamable_http_client(
                    "http://127.0.0.1:8000/mcp/", http_client=client
                ) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await invoke(session, args.repository, args.symbol)
    else:
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            in ("ATLAS_CLIENT_KEY", "ATLAS_REPOS", "ATLAS_GRANTS", "HF_HUB_OFFLINE")
        }
        config = StdioServerParameters(
            command=sys.executable, args=["-m", "codeatlas.api.mcp"], env=env
        )
        async with (
            stdio_client(config) as (read, write),
            ClientSession(read, write) as session,
        ):
            await invoke(session, args.repository, args.symbol)


if __name__ == "__main__":
    asyncio.run(main())
