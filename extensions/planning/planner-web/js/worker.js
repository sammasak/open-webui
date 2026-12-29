import init, { call } from "./planner_web.js";

const ready = init().then(
  () => self.postMessage({ ready: true }),
  (error) => self.postMessage({ failed: String(error) }),
);

self.onmessage = async (event) => {
  await ready;
  const { seq, request } = event.data;
  self.postMessage({ seq, reply: call(request) });
};
