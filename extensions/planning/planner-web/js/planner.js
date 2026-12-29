const PROTOCOL = 1;

export async function connect(base = new URL("./", import.meta.url)) {
  let state = "loading";
  let failure = null;
  let seq = 0;
  const pending = new Map();
  let expected = null;
  let worker = null;

  const fail = (reason) => {
    state = "unavailable";
    failure = reason;
    for (const entry of pending.values()) entry.reject(new Error(reason));
    pending.clear();
    worker?.terminate();
  };

  const send = (request) =>
    new Promise((resolve, reject) => {
      if (state === "unavailable") {
        reject(new Error(failure));
        return;
      }
      seq += 1;
      pending.set(seq, { resolve, reject });
      worker.postMessage({ seq, request });
    });

  try {
    const response = await fetch(new URL("build.json", base), { cache: "no-store" });
    expected = (await response.json()).build;
  } catch {
    fail("build_unknown");
  }

  if (state !== "unavailable") {
    worker = new Worker(new URL("worker.js", base), { type: "module" });
    const started = new Promise((resolve) => {
      worker.onerror = () => {
        fail("worker_failed");
        resolve();
      };
      worker.onmessage = (event) => {
        const data = event.data;
        if (data.failed) {
          fail("worker_failed");
          resolve();
          return;
        }
        if (data.ready) {
          resolve();
          return;
        }
        const entry = pending.get(data.seq);
        if (!entry) return;
        pending.delete(data.seq);
        if (data.seq !== seq) entry.reject(new Error("stale_reply"));
        else entry.resolve(data.reply);
      };
    });
    await started;
    if (state !== "unavailable") {
      const identity = JSON.parse(await send(JSON.stringify({ protocol: PROTOCOL, op: "identity" })));
      if (identity.ok !== true || identity.build !== expected || identity.protocol !== PROTOCOL) {
        fail("build_mismatch");
      } else {
        state = "ready";
      }
    }
  }

  return {
    get state() {
      return state;
    },
    get failure() {
      return failure;
    },
    get build() {
      return expected;
    },
    get canEdit() {
      return state === "ready";
    },
    call(request) {
      if (state !== "ready") return Promise.reject(new Error(failure ?? state));
      return send(request);
    },
  };
}
