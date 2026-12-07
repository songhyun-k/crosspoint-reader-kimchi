import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";

const MAX_BYTES = 50 * 1024;

export default function (pi: ExtensionAPI) {
  const configPath = process.env.KIMCHI_REPAIR_CONFIG;
  if (process.platform !== "darwin" || !configPath) throw new Error("Mac repair sandbox is required");
  const cfg = JSON.parse(readFileSync(configPath, "utf8"));
  pi.registerTool({
    name: "workspace_bash",
    label: "Workspace bash",
    description: "Run a local shell in the disposable Git checkout (no network, read-only .git, 120s and 50KB limits).",
    promptSnippet: "Inspect, edit and test files in the isolated merge checkout with a local shell",
    executionMode: "sequential",
    parameters: Type.Object({ command: Type.String(), timeout: Type.Optional(Type.Number()) }),
    async execute(_id, { command, timeout = 60 }, signal) {
      if (signal?.aborted) throw new Error("Workspace command cancelled");
      const args = ["-f", cfg.profile, "/bin/bash", "--noprofile", "--norc", "-c",
        "ulimit -c 0; ulimit -f 131072; umask 077\n" + command];
      const child = spawn("/usr/bin/sandbox-exec", args,
        { cwd: cfg.cwd, env: cfg.env, detached: true, stdio: ["ignore", "pipe", "pipe"] });
      let tail = Buffer.alloc(0), truncated = false;
      const append = (chunk: Buffer) => {
        tail = Buffer.concat([tail, chunk]);
        if (tail.length > MAX_BYTES) { truncated = true; tail = tail.subarray(tail.length - MAX_BYTES); }
      };
      child.stdout.on("data", append);
      child.stderr.on("data", append);
      const stop = () => { try { if (child.pid) process.kill(-child.pid, "SIGKILL"); } catch { /* exited */ } };
      const clock = setTimeout(stop, 1000 * Math.min(120, Math.max(1, timeout)));
      signal?.addEventListener("abort", stop, { once: true });
      try {
        const code = await new Promise<number | null>((resolve, reject) => {
          child.once("error", reject);
          child.once("exit", () => {
            stop();
            // A detached process must not keep the trusted tool's pipes open.
            const drain = setTimeout(() => { child.stdout.destroy(); child.stderr.destroy(); }, 200);
            child.once("close", () => clearTimeout(drain));
          });
          child.once("close", resolve);
        });
        return { isError: code !== 0, details: undefined, content: [{ type: "text",
          text: (truncated ? "[Earlier output truncated]\n" : "") + tail.toString("utf8") +
            `\nWorkspace exit: ${code ?? "killed"}` }] };
      } finally {
        clearTimeout(clock);
        signal?.removeEventListener("abort", stop);
      }
    },
  });
}
