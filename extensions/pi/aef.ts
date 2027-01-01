// Connects Pi to the framework: fitting notes before a task, and the session read after it.
// Try it for one run:  pi -e ./extensions/pi/aef.ts
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const project = process.env.AEF_PROJECT ?? resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const aef = (...args: string[]): [string, string[]] => ["uv", ["run", "--quiet", "--no-sync", "--project", project, "aef", ...args]];

export default function (pi: ExtensionAPI) {
  const [command, args] = aef("mcp");
  pi.registerMcpServer("aef", { command, args, exposure: "direct" });

  pi.on("before_agent_start", async (event) => {
    if (!event.prompt?.trim()) return;
    // Memory is a help, never a blocker: a failure or a slow answer leaves the prompt as it was.
    const found = await pi.exec(...aef("recall", "--host", "pi", "--", event.prompt.slice(0, 4000)), { timeout: 5000 }).catch(() => undefined);
    const notes = found?.code === 0 ? found.stdout.trim() : "";
    if (notes) return { message: { customType: "aef-notes", content: notes, display: true } };
  });

  pi.on("agent_settled", async (_event, ctx) => {
    const file = ctx.sessionManager.getSessionFile();
    if (!file) return;
    const done = await pi.exec(...aef("ingest", "--host", "pi", "--file", file), { timeout: 30000 }).catch(() => undefined);
    if (ctx.hasUI && done?.code !== 0) ctx.ui.notify("AEF could not read this session. Run `make up` in its folder.", "warning");
  });
}
