// Connects Pi to the framework: fitting notes before a task, and the session read after it.
// Try it for one run:  pi -e "$(aef extension)"
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { getAgentDir, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

// The `aef` of the same install: a virtual environment or pipx first, then a source checkout, then PATH.
const here = dirname(fileURLToPath(import.meta.url));
const beside = ["../../../../../../bin/aef", "../../../.venv/bin/aef"].map((path) => resolve(here, path)).find((path) => existsSync(path));
const program = process.env.AEF_BIN ?? beside ?? "aef";

// Said outright, because pi-mcp-adapter hides the tools of extensions, and what they take, behind its one `mcp` tool.
const GUIDE = `## Agent Evolution Framework
The MCP server "aef" is how you gain abilities here. When the user wants an MCP server or a skill found, tested, installed, changed or removed, use its tools, not a web search, a package manager or an edit of MCP settings. To propose means to file it with these tools. Only the owner approves, on the review page, which opens by itself.

A new MCP server, in this order (? means optional):
1. discover_mcp({ query }): one or two words
2. evaluate_mcp({ registry: "npm" | "pypi", identifier, version? }): registry and identifier come from "packages" in step 1, not from the server's name
3. propose_mcp_installation({ name, registry, identifier, version?, calls: [{ tool, arguments, expect }], reason, alternatives, permissions?: { network, folders: [{ path, write }], secrets: [NAME] } }): name is a short name you choose. Read the real tool names and inputs in the README of the repository from step 2 first. expect is a short text that is surely in a right answer, such as a field name or a value you passed in. alternatives says what else you looked at
4. After approval, test_mcp_server({ name }): waits for the result. If it says running, call it again, without sleeping. If only the test calls were wrong, test_mcp_server({ name, calls }) corrects them. That needs no approval unless the server has network, folders or secrets
5. propose_mcp_registration({ name, hosts: ["pi"], reason }): the test result is attached by itself
After the second approval the server is ready at the user's next message as aef-NAME. No restart is needed.
To write one yourself: create_mcp_server({ name, code, calls, why_not_existing, requirements?, permissions? }), then steps 4 and 5. To stop one: remove_mcp({ name, reason }).

- reason, alternatives and why_not_existing take 10 to 1000 characters each.
- evidence takes only ids of recorded failures (E-...) from review_past_failures. For servers, leave it out when there is none. Your own notes go in reason.
- Skills: search_skills, create_skill, test_skill, modify_skill. Repeated failures: review_past_failures, identify_capability_gap.
- Better versions: never claim one is better without a comparison. For a skill: propose_benchmark({ skill, tests, reason }), and after approval compare_skill_candidates({ skill, candidates: { LABEL: TEXT }, model, repeats? }), then list_experiments({}) for the result. For the memory settings min_tasks, recall_min_score and recall_limit: compare_settings({ candidates: { LABEL: { NAME: NUMBER } } }), which is free. Then promote_candidate({ experiment, candidate, reason, evidence? }) for a winner.
- Better ways for AEF itself to choose notes (recall) or rank problems (gaps): propose_history({ reason }), and after approval compare_methods({ slot, candidates: { LABEL: PYTHON } }), which is free, then promote_candidate for a winner. PYTHON is def choose(case) and returns a list of p["signature"] for p in case["problems"], best first. Each p has signature, title, lesson, sessions, times, recovered, last_seen, commands, and for recall similarity. case also has now, host, limit, and for recall prompt, min_score, past. There are no other fields. A raised error comes back as a note. Write the candidates yourself and do not ask the user for them. Improve them from the numbers, and stop when nothing beats today.
- Did an approved change help: evaluate_improvement({ proposal? }).
- If these tools are not in your tool list, reach them through the \`mcp\` tool: mcp({ server: "aef" }) lists them, mcp({ describe: TOOL, server: "aef" }) shows what one takes.`;

// pi-mcp-adapter takes the place of Pi's own MCP support. It ignores `exposure` and warns about it at every start.
// Read from the file, because Pi does not give out its settings while extensions load.
function adapted(): boolean {
  try {
    return JSON.parse(readFileSync(join(getAgentDir(), "settings.json"), "utf8")).extensions?.includes("-builtin:mcp") === true;
  } catch {
    return false;
  }
}

// "/aef ingest" runs `aef ingest` right here, without a model. Anything that is not a command goes to the agent with the text the other hosts use.
const SLASH = join(here, "..", "slash", "SKILL.md");
const ENDLESS = /^(tui|demo|mcp|ui serve|server run)\b/;
const OUTPUT_LIMIT = 20_000;

function split(line: string): string[] {
  return (line.match(/(?:"[^"]*"|'[^']*'|[^\s"']|["'])+/g) ?? []).map((word) => word.replace(/"([^"]*)"|'([^']*)'/g, (_, double, single) => double ?? single));
}

function slash(pi: ExtensionAPI) {
  let known: Promise<string[]> | undefined;
  const commands = () => (known ??= pi.exec(program, ["--help"], { timeout: 10000 }).then((help) => help.stdout.match(/\{([\w,-]+)\}/)?.[1].split(",") ?? [], () => []));
  pi.registerCommand("aef", {
    description: "Run an aef command, such as /aef ingest, or ask in plain words",
    getArgumentCompletions: async (prefix) => {
      const fitting = (await commands()).filter((name) => name.startsWith(prefix));
      return fitting.length ? fitting.map((name) => ({ value: name, label: name })) : null;
    },
    handler: async (args, ctx) => {
      const line = args.trim();
      const words = split(line);
      if (ENDLESS.test(words.join(" "))) {
        ctx.ui.notify(`Run this in a terminal of your own: aef ${line}`, "warning");
        return;
      }
      if (words.length && (await commands()).includes(words[0])) {
        ctx.ui.setStatus("aef", `aef ${words[0]} is running`);
        const done = await pi.exec(program, words).finally(() => ctx.ui.setStatus("aef", undefined));
        // 2 means the words after the command made no sense to it, so they were meant for the agent.
        if (done.code !== 2) {
          const [out, err] = [done.stdout.trim(), done.stderr.trim()];
          // After a failure only the reason is shown. Below a long printout it was read as a success.
          const all = (done.code && err ? `Failed. ${err}` : [out, err].filter(Boolean).join("\n")) || "Done. It printed nothing.";
          const shown = all.length > OUTPUT_LIMIT ? `${all.slice(0, OUTPUT_LIMIT)}\n[cut, ${all.length - OUTPUT_LIMIT} more characters]` : all;
          pi.sendMessage({ customType: "aef-output", content: `\`aef ${line}\`\n\n\`\`\`\`\`text\n${shown}\n\`\`\`\`\``, display: true });
          return;
        }
      }
      const text = readFileSync(SLASH, "utf8").replace(/^---\n[\s\S]*?\n---\n/, "").replace("$ARGUMENTS", () => line);
      pi.sendUserMessage(text.trim(), ctx.isIdle() ? undefined : { deliverAs: "followUp" });
    },
  });
}

export default function (pi: ExtensionAPI) {
  slash(pi);
  const shown = adapted() ? {} : ({ exposure: "direct" } as const);
  // Registered here, not at session_start, so that it is connected before the first message.
  pi.registerMcpServer("aef", { command: program, args: ["mcp"], ...shown });

  // Only servers the owner signed. `aef server run` checks the signature again when one starts and on every call.
  const servers = new Map<string, string>();
  const refresh = async () => {
    const found = await pi.exec(program, ["server", "names", "--host", "pi"], { timeout: 5000 }).catch(() => undefined);
    if (found?.code !== 0) return;
    const now = new Map(found.stdout.split("\n").filter(Boolean).map((line) => line.split(" ") as [string, string]));
    for (const [name, version] of servers) {
      if (now.get(name) === version) continue;
      pi.unregisterMcpServer(`aef-${name}`);
      servers.delete(name);
    }
    for (const [name, version] of now) {
      if (servers.has(name)) continue;
      pi.registerMcpServer(`aef-${name}`, { command: program, args: ["server", "run", name], description: `Approved by the owner, version ${version}`, ...shown });
      servers.set(name, version);
    }
  };
  pi.on("session_start", refresh);

  // Only skills whose files are exactly what the owner signed. No answer means no skills.
  pi.on("resources_discover", async () => {
    const found = await pi.exec(program, ["skill", "paths"], { timeout: 5000 }).catch(() => undefined);
    return { skillPaths: found?.code === 0 ? found.stdout.split("\n").filter(Boolean) : [] };
  });

  pi.on("before_agent_start", async (event) => {
    // Memory is a help, never a blocker: a failure or a slow answer leaves the prompt as it was.
    const [found] = await Promise.all([
      event.prompt?.trim() ? pi.exec(program, ["recall", "--host", "pi", "--", event.prompt.slice(0, 4000)], { timeout: 5000 }).catch(() => undefined) : undefined,
      refresh(),
    ]);
    const names = [...servers.keys()].map((name) => `aef-${name}`);
    const ready = names.length
      ? `\nApproved servers right now: ${names.join(", ")}. Any other aef- server named earlier is gone. Look up what a tool takes before its first use: mcp({ connect: "aef-NAME" }) lists the tools, then mcp({ describe: TOOL, server: "aef-NAME" }).`
      : "\nApproved servers right now: none. Any aef- server named earlier in this conversation is gone.";
    const systemPrompt = `${event.systemPrompt}\n\n${GUIDE}${ready}`;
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
