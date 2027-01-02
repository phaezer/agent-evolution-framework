// Used only while a skill is tested. The model runs outside, and every tool call runs inside a container without network.
import { spawn } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { posix, sep } from "node:path";
import { createBashTool, createEditTool, createReadTool, createWriteTool, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

const container = process.env.AEF_TRIAL_CONTAINER;
const skills = process.env.AEF_TRIAL_SKILLS;
const LIMIT = 120;

// pi-lens-ignore: long-parameter-list -- a private helper, and most calls pass only the first one or two
function inside(args: string[], input?: string, onData?: (data: Buffer) => void, signal?: AbortSignal, seconds = LIMIT): Promise<{ code: number | null; out: Buffer; err: string }> {
  return new Promise((done, failed) => {
    // pi-lens-ignore: no-non-null-assertion -- the extension stops at the start when there is no container
    const child = spawn("docker", ["exec", "-i", "-w", "/work", container!, "timeout", "-k", "2", String(seconds), ...args], { stdio: ["pipe", "pipe", "pipe"], signal });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    child.stdout.on("data", (data: Buffer) => (onData ? onData(data) : out.push(data)));
    child.stderr.on("data", (data: Buffer) => (onData ? onData(data) : err.push(data)));
    child.stdin.on("error", () => {});
    child.on("error", failed);
    child.on("close", (code) => done({ code, out: Buffer.concat(out), err: Buffer.concat(err).toString() }));
    child.stdin.end(input ?? "");
  });
}

async function must(args: string[], input?: string): Promise<Buffer> {
  const { code, out, err } = await inside(args, input);
  if (code !== 0) throw new Error(err.trim() || `Failed with code ${code}`);
  return out;
}

export default function (pi: ExtensionAPI) {
  if (!container) throw new Error("This extension is only for skill tests.");
  const cwd = process.cwd();
  const map = (path: string) => (path === cwd || path.startsWith(cwd + sep) ? posix.join("/work", path.slice(cwd.length)) : path);
  // The one thing read from outside is the skill under test.
  const skillFile = (path: string) => {
    if (!skills) return undefined;
    try {
      const real = realpathSync(path);
      return real.startsWith(realpathSync(skills) + sep) ? real : undefined;
    } catch {
      return undefined;
    }
  };
  // pi-lens-ignore: async-noise -- Pi wants a promise, also when the file is read at once
  const readFile = async (path: string) => { const own = skillFile(path); return own ? readFileSync(own) : must(["cat", "--", map(path)]); };
  const access = async (path: string) => { if (!skillFile(path)) await must(["test", "-r", map(path)]); };
  const writeFile = async (path: string, content: string) => { await must(["sh", "-c", 'cat > "$1"', "sh", map(path)], content); };
  const mkdir = async (path: string) => { await must(["mkdir", "-p", "--", map(path)]); };

  pi.registerTool(createReadTool(cwd, { operations: { readFile, access } }));
  pi.registerTool(createWriteTool(cwd, { operations: { writeFile, mkdir } }));
  pi.registerTool(createEditTool(cwd, { operations: { readFile, access, writeFile } }));
  pi.registerTool(createBashTool(cwd, {
    operations: {
      exec: async (command, _cwd, { onData, signal, timeout }) => {
        const { code } = await inside(["bash", "-c", command.replaceAll(cwd, "/work")], undefined, onData, signal, Math.min(timeout ?? LIMIT, LIMIT));
        return { exitCode: code };
      },
    },
  }));
}
