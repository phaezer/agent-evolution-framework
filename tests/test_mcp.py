"""A real client over stdio, as a coding agent would connect."""

import asyncio
import os
import sys

from mcp import Client, StdioServerParameters

EXPECTED = {
    "reflect_on_session",
    "identify_capability_gap",
    "evaluate_approach",
    "identify_reusable_knowledge",
    "review_past_failures",
    "propose_improvement",
    "create_improvement_proposal",
    "list_improvement_proposals",
    "prioritize_improvements",
    "compare_improvement_versions",
    "search_experiences",
    "store_experience",
    "update_knowledge",
    "identify_contradictions",
    "consolidate_memories",
    "prune_memory",
}


def test_every_tool_works_and_none_decides(service):
    env = {**os.environ, "AEF_HOME": str(service.home)}

    async def session():
        async with Client(StdioServerParameters(command=sys.executable, args=["-m", "aef", "mcp"], env=env)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert tools == EXPECTED
            assert not [t for t in tools if any(word in t for word in ("approve", "reject", "revoke", "config"))]

            async def call(name, **arguments):
                result = await client.call_tool(name, arguments)
                assert not result.is_error, (name, result.content)
                value = result.structured_content or {}
                return value.get("result", value)

            gaps = await call("identify_capability_gap")
            assert [g["signature"] for g in gaps] == ["missing-command:pandoc", "edit-mismatch:edit"]
            ids = gaps[0]["evidence"]
            assert (await call("reflect_on_session", session="pi:s01"))["missing_capabilities"] == ["missing-command:pandoc"]
            assert len(await call("review_past_failures", signature="missing-command:pandoc")) == 4
            await call("evaluate_approach", first="pandoc", second="npm")
            assert await call("identify_reusable_knowledge")
            waiting = await call("propose_improvement", signature="missing-command:pandoc")
            await call("create_improvement_proposal", title="Use textutil", solution="Use textutil", benefit="It works", evidence=ids)
            assert len(await call("list_improvement_proposals", status="proposed")) == 3
            assert (await call("prioritize_improvements"))[0]["priority"] > 0
            assert len(await call("compare_improvement_versions", proposal=waiting["id"])) == 1
            first = await call("store_experience", title="Docs", lesson="pandoc is missing for word files", evidence=ids)
            second = await call("store_experience", title="Docs", lesson="pandoc is missing for docx files", evidence=ids)
            assert await call("search_experiences", query="pandoc is missing for word files")
            await call("update_knowledge", title="Docs", statement="Use textutil", evidence=ids)
            await call("identify_contradictions")
            await call("consolidate_memories", memories=[first["id"], second["id"]], title="Docs", statement="pandoc is missing")
            await call("prune_memory", memories=[first["id"]], reason="Old")
            assert await call("list_improvement_proposals", status="approved") == []

            refused = await client.call_tool("propose_improvement", {"signature": "access:gh"})
            assert refused.is_error and "two distinct tasks" in str(refused.content)

    asyncio.run(asyncio.wait_for(session(), 90))
    assert service.verify() == []
