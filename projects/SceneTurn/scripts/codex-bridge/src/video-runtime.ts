import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { constants, createWriteStream, openAsBlob } from "node:fs";
import { access, mkdtemp, rm } from "node:fs/promises";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import { Readable, Transform } from "node:stream";
import { pipeline } from "node:stream/promises";
import { setTimeout as delay } from "node:timers/promises";
import { fileURLToPath } from "node:url";

import { z } from "zod";

import { BridgeHttpError, ProjectApi } from "./api.js";
import { productRoot, stateDirectory } from "./storage.js";

const runtime = resolve(productRoot, ".intermediate/local-video-runtime");
const python = resolve(runtime, "venv/bin/python");
const script = fileURLToPath(new URL("../video/enhance.py", import.meta.url));
const claimSchema = z.object({
  job: z.object({ id: z.uuid(), projectId: z.uuid(), attempt: z.uuid(), sha256: z.hash("sha256"), bytes: z.number().int().positive() }).nullable(),
});

export async function videoRuntimeAvailable() {
  if (process.platform !== "darwin" || process.arch !== "arm64") return false;
  return access(resolve(runtime, "ready"), constants.R_OK).then(() => access(python, constants.X_OK)).then(() => true, () => false);
}

function enhanceVideo(directory: string, signal: AbortSignal, onProgress: (value: number) => void) {
  signal.throwIfAborted();
  return new Promise<void>((done, reject) => {
    const child = spawn(python, ["-B", script, runtime], { cwd: directory, detached: true, stdio: ["ignore", "pipe", "ignore"],
      env: { ...process.env, PATH: `/opt/homebrew/bin:/usr/local/bin:${process.env.PATH ?? ""}`, TMPDIR: directory } });
    const stop = () => {
      if (child.pid && child.exitCode === null && child.signalCode === null) {
        try { process.kill(-child.pid, "SIGTERM"); } catch (error) {
          if ((error as NodeJS.ErrnoException).code !== "ESRCH") throw error;
        }
      }
    };
    signal.addEventListener("abort", stop, { once: true });
    if (signal.aborted) stop();
    createInterface({ input: child.stdout }).on("line", (line) => {
      if (/^\d{1,2}$/.test(line)) onProgress(Number(line));
    });
    child.once("error", reject);
    child.once("close", (code) => {
      signal.removeEventListener("abort", stop);
      if (code === 0 && !signal.aborted) done();
      else reject(new Error("LOCAL_VIDEO_PROCESS_FAILED"));
    });
  });
}

export async function runNextVideoJob(api: ProjectApi, signal: AbortSignal) {
  const { job } = claimSchema.parse(await api.post("/connections/video-enhancements/claim"));
  if (!job) return false;
  if (job.projectId !== api.credentials.projectId) throw new Error("PROJECT_SCOPE_MISMATCH");
  const route = `/connections/video-enhancements/${job.id}`;
  const working = await mkdtemp(resolve(stateDirectory, "video-"));
  const controller = new AbortController();
  const processing = AbortSignal.any([controller.signal, signal, AbortSignal.timeout(90 * 60 * 1000)]);
  const auth = { Authorization: `Bearer ${api.credentials.token}` };
  let progress = 0;
  let lastAck = Date.now();
  let renewal: Promise<unknown> | undefined;
  const heartbeat = setInterval(() => {
    if (renewal || processing.aborted) return;
    renewal = api.post(`${route}/progress`, { attempt: job.attempt, progress })
      .then(() => { lastAck = Date.now(); })
      .catch((error: unknown) => {
        if ((error instanceof BridgeHttpError && [401, 403, 404, 409].includes(error.status)) || Date.now() - lastAck > 55000) controller.abort();
      })
      .finally(() => { renewal = undefined; });
  }, 10000);
  try {
    const source = await fetch(`${api.credentials.apiBase}${route}/source?attempt=${job.attempt}`, {
      headers: auth, redirect: "error", signal: AbortSignal.any([processing, AbortSignal.timeout(240000)]),
    });
    if (!source.ok || !source.body) throw new Error("LOCAL_VIDEO_DOWNLOAD_FAILED");
    const hash = createHash("sha256");
    let bytes = 0;
    const verify = new Transform({ transform(chunk: Buffer, _encoding, callback) {
      bytes += chunk.length;
      if (bytes > job.bytes) callback(new Error("LOCAL_VIDEO_SOURCE_CHANGED"));
      else { hash.update(chunk); callback(null, chunk); }
    } });
    const stream = source.body as unknown as import("node:stream/web").ReadableStream;
    await pipeline(Readable.fromWeb(stream), verify, createWriteStream(resolve(working, "source.mp4"), { mode: 0o600 }), { signal: processing });
    if (bytes !== job.bytes || hash.digest("hex") !== job.sha256) throw new Error("LOCAL_VIDEO_SOURCE_CHANGED");
    progress = 5;
    await enhanceVideo(working, processing, (value) => { progress = Math.max(value, progress); });
    const form = new FormData();
    form.set("attempt", job.attempt);
    form.set("file", await openAsBlob(resolve(working, "result.mp4"), { type: "video/mp4" }), "result.mp4");
    const response = await fetch(`${api.credentials.apiBase}${route}/result`, {
      method: "POST", headers: auth, body: form, redirect: "error", signal: AbortSignal.any([processing, AbortSignal.timeout(300000)]),
    });
    if (!response.ok) throw new Error("LOCAL_VIDEO_UPLOAD_FAILED");
  } catch (error) {
    if (!processing.aborted) await api.post(`${route}/progress`, { attempt: job.attempt, progress, failed: true }).catch(() => undefined);
    if (!processing.aborted) throw error;
  } finally {
    clearInterval(heartbeat);
    await renewal;
    await rm(working, { recursive: true, force: true });
  }
  return true;
}

export async function pollVideoJobs(api: ProjectApi, signal: AbortSignal) {
  while (!signal.aborted) {
    await runNextVideoJob(api, signal).catch(() => undefined);
    if (!signal.aborted) await delay(4000, undefined, { signal }).catch(() => undefined);
  }
}
