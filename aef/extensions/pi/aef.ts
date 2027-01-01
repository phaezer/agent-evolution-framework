// Connects Pi to the framework: fitting notes before a task, and the session read after it.
// Try it for one run:  pi -e "$(aef extension)"
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// The `aef` of the same install: a virtual environment or pipx first, then a source checkout, then PATH.
const here = dirname(fileURLToPath(import.meta.url));
const beside = ["../../../../../../bin/aef", "../../../.venv/bin/aef"].map((path) => resolve(here, path)).find((path) => existsSync(path));
const program = process.env.AEF_BIN ?? beside ?? "aef";

// Said outright, because pi-mcp-adapter hides the tools of extensions behind its one `mcp` tool, where a search for a task does not find them.
const GUIDE = `## Agent Evolution Framework
The MCP server "aef" is how you gain abilities here. When the user wants an MCP server or a skill found, tested, installed, changed or removed, use its tools, not a web search, a package manager or an edit of MCP settings:
- MCP servers: discover_mcp, evaluate_mcp, propose_mcp_installation, create_mcp_server, test_mcp_server, propose_mcp_registration, remove_mcp
- Skills: search_skills, create_skill, test_skill, modify_skill
- Repeated failures: review_past_failures, identify_capability_gap
To propose means to file it with these tools. Only then can the owner see and approve it on the review page. Servers the owner approved are named aef-NAME.
If these tools are not in your tool list, reach them through the \`mcp\` tool: mcp({ server: "aef" }) lists them, and mcp({ server: "aef-NAME" }) lists those of an approved server.`;

export default function (pi: ExtensionAPI) {
  pi.registerMcpServer("aef", { command: program, args: ["mcp"], exposure: "direct" });

  // Only servers the owner signed. `aef server run` checks the signature again when one starts and on every call.
  pi.on("session_start", async () => {
    const found = await pi.exec(program, ["server", "names", "--host", "pi"], { timeout: 5000 }).catch(() => undefined);
    for (const name of found?.code === 0 ? found.stdout.split("\n").filter(Boolean) : []) pi.registerMcpServer(`aef-${name}`, { command: program, args: ["server", "run", name], exposure: "direct" });
  });

  // Only skills whose files are exactly what the owner signed. No answer means no skills.
  pi.on("resources_discover", async () => {
    const found = await pi.exec(program, ["skill", "paths"], { timeout: 5000 }).catch(() => undefined);
    return { skillPaths: found?.code === 0 ? found.stdout.split("\n").filter(Boolean) : [] };
  });

  pi.on("before_agent_start", async (event) => {
    const systemPrompt = `${event.systemPrompt}\n\n${GUIDE}`;
    if (!event.prompt?.trim()) return { systemPrompt };
    // Memory is a help, never a blocker: a failure or a slow answer leaves the prompt as it was.
    const found = await pi.exec(program, ["recall", "--host", "pi", "--", event.prompt.slice(0, 4000)], { timeout: 5000 }).catch(() => undefined);
    const notes = found?.code === 0 ? found.stdout.trim() : "";
    return notes ? { systemPrompt, message: { customType: "aef-notes", content: notes, display: true } } : { systemPrompt };
  });

  pi.on("agent_settled", async (_event, ctx) => {
    const file = ctx.sessionManager.getSessionFile();
    if (!file) return;
    const done = await pi.exec(program, ["ingest", "--host", "pi", "--file", file], { timeout: 30000 }).catch(() => undefined);
    if (ctx.hasUI && done?.code !== 0) ctx.ui.notify("AEF could not read this session. Run `aef up`.", "warning");
  });
}
