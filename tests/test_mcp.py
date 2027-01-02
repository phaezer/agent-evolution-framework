"""A real client over stdio, as a coding agent would connect."""

import asyncio
import os
import sys
from typing import get_args

from mcp import Client, StdioServerParameters

from aef.core.mcp.rules import HOSTS
from aef.mcp.self_evolution.server import Hosts

EXPECTED = {
    "discover_mcp",
    "evaluate_mcp",
    "propose_mcp_installation",
    "create_mcp_server",
    "test_mcp_server",
    "propose_mcp_registration",
    "remove_mcp",
    "list_skills",
    "search_skills",
    "read_skill",
    "create_skill",
    "modify_skill",
    "test_skill",
    "version_skill",
    "rollback_skill",
    "deprecate_skill",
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
    "evaluate_improvement",
    "propose_benchmark",
    "compare_skill_candidates",
    "compare_settings",
    "propose_history",
    "compare_methods",
    "list_experiments",
    "promote_candidate",
}


def test_every_tool_works_and_none_decides(service):
    env = {**os.environ, "AEF_HOME": str(service.home)}

    async def session():
        async with Client(StdioServerParameters(command=sys.executable, args=["-m", "aef", "mcp"], env=env)) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert tools == EXPECTED
            assert not [t for t in tools if any(word in t for word in ("approve", "reject", "revoke", "config"))]

            async def call(name, /, **arguments):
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

            skill = "---\nname: word-files\ndescription: Make Word files without pandoc. Use for docx files.\n---\nUse textutil.\n"
            tests = [{"name": "one", "prompt": "Make a docx", "check": "test -f a.docx"}]
            made = await call("create_skill", text=skill, tests=tests, reason="pandoc is missing here", evidence=ids)
            assert (await call("list_skills"))[0]["proposal"] == made["id"]
            assert await call("search_skills", query="word files")
            assert (await call("read_skill", name="word-files"))["in_use"] is False
            assert (await call("version_skill", name="word-files", first=1, second=1))["difference"] == ""
            for name, arguments in {
                "modify_skill": {"text": skill, "reason": "A better way to do it"},
                "rollback_skill": {"name": "word-files", "version": 1, "reason": "It was better before"},
                "deprecate_skill": {"name": "word-files", "reason": "Not needed any more"},
                "test_skill": {"proposal": waiting["id"], "model": "x/y"},
            }.items():
                answer = await client.call_tool(name, arguments)
                assert answer.is_error and ("No approved skill" in str(answer.content) or "not a skill draft" in str(answer.content))

            calls = [{"tool": "count", "arguments": {}, "expect": "1"}]
            for name, arguments, why in (
                ("discover_mcp", {"query": "a"}, "3 or more letters"),
                ("evaluate_mcp", {"registry": "pypi", "identifier": "--pre"}, "Name a registry"),
                ("propose_mcp_installation", {"name": "aef", "registry": "pypi", "identifier": "x", "calls": calls, "reason": "It would help", "alternatives": "None was found"}, "server name"),
                ("create_mcp_server", {"name": "count", "code": "x", "calls": calls, "why_not_existing": "None was found"}, "discover_mcp first"),
                ("test_mcp_server", {"name": "count"}, "nothing to test"),
                ("propose_mcp_registration", {"name": "count", "reason": "It would help", "hosts": ["pi"]}, "nothing to test"),
                ("remove_mcp", {"name": "count", "reason": "Not needed any more"}, "No approved server"),
            ):
                answer = await client.call_tool(name, arguments)
                assert answer.is_error and why in str(answer.content), name

            assert (await call("evaluate_improvement"))["experiments"] == []
            assert (await call("propose_benchmark", skill="word-files", tests=tests, reason="Judge every version alike"))["id"]
            tried = await call("compare_settings", candidates={"strict": {"recall_min_score": 1.0}})
            assert (await call("list_experiments"))["experiments"][0]["id"] == tried["id"]
            assert (await call("list_experiments", experiment=tried["id"]))["intact"]
            for name, arguments in {
                "compare_skill_candidates": {"skill": "word-files", "candidates": {"a": skill}, "model": "x/y"},
                "promote_candidate": {"experiment": tried["id"], "candidate": "strict", "reason": "I prefer silence"},
            }.items():
                answer = await client.call_tool(name, arguments)
                assert answer.is_error and ("no approved benchmark" in str(answer.content) or "not better" in str(answer.content))

            refused = await client.call_tool("propose_improvement", {"signature": "access:gh"})
            assert refused.is_error and "two distinct tasks" in str(refused.content)

    asyncio.run(asyncio.wait_for(session(), 90))
    assert service.verify() == []


def test_a_server_can_be_proposed_for_every_host():
    assert get_args(get_args(get_args(Hosts)[0])[0]) == HOSTS
