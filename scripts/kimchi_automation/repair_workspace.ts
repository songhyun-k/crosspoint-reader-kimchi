import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";
import { spawn } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";

const MAX_BYTES = 50 * 1024;
const MAX_REPORT_BYTES = 32 * 1024;

export default function (pi: ExtensionAPI) {
  const configPath = process.env.KIMCHI_REPAIR_CONFIG;
  if (process.platform !== "darwin" || !configPath) throw new Error("Mac repair sandbox is required");
  const cfg = JSON.parse(readFileSync(configPath, "utf8"));
  let submitted = false;
  pi.registerTool({
    name: "finish_repair",
    label: "Submit repair result",
    description: "Submit the final report once, as the only tool call in your last turn. This never approves or publishes a change.",
    promptSnippet: "Submit the final structured repair report after editing is complete",
    executionMode: "sequential",
    parameters: Type.Object({
      report: Type.String({ minLength: 1, maxLength: 4500, description: "Korean summary, actual checks and unverified limits" }),
      keep: Type.Array(Type.String(), { description: "Unmerged paths deliberately left unchanged" }),
      add: Type.Array(Type.String(), { maxItems: 16, description: "New regular text files to import" }),
    }, { additionalProperties: false }),
    async execute(_id, result, signal) {
      if (signal?.aborted || submitted) throw new Error("Repair report not accepted again");
      if (!result.report.trim()) throw new Error("Repair report must not be blank");
      const payload = JSON.stringify(result);
      if (Buffer.byteLength(payload, "utf8") > MAX_REPORT_BYTES) throw new Error("Repair report exceeds 32 KiB");
      // Only the trusted tool can write this path, outside the model's shell sandbox.
      writeFileSync(cfg.result, payload, { encoding: "utf8", flag: "wx", mode: 0o600 });
      submitted = true;
      return { details: undefined, content: [{ type: "text", text: "Repair report recorded; independent validation is still required." }], terminate: true };
    },
  });
  pi.registerTool({
    name: "workspace_bash",
    label: "Workspace bash",
    description: "Run a local shell in the disposable Git checkout (no network, read-only .git, 120s and 50KB limits).",
    promptSnippet: "Inspect, edit and test files in the isolated merge checkout with a local shell",
    executionMode: "sequential",
    parameters: Type.Object({ command: Type.String(), timeout: Type.Optional(Type.Number()) }),
    async execute(_id, { command, timeout = 60 }, signal) {
      if (signal?.aborted || submitted) throw new Error("Workspace command no longer allowed");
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
