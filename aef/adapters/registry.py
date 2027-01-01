"""The one list of supported hosts. Add a host here."""

from aef.adapters.base import RuntimeAdapter
from aef.adapters.claude_code import ClaudeCodeAdapter
from aef.adapters.github_copilot_chat import GitHubCopilotChatAdapter
from aef.adapters.opencode import OpenCodeAdapter
from aef.adapters.pi import PiAdapter

ADAPTERS: dict[str, type] = {"pi": PiAdapter, "claude-code": ClaudeCodeAdapter, "opencode": OpenCodeAdapter, "github-copilot-chat": GitHubCopilotChatAdapter}


def adapter(name: str) -> RuntimeAdapter:
    if name not in ADAPTERS:
        raise ValueError(f"Unknown host {name!r}. Known hosts: {', '.join(ADAPTERS)}")
    return ADAPTERS[name]()
