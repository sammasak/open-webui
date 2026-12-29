import { connect } from "./planner.js";

const query = new URLSearchParams(location.search);
const planId = query.get("plan");
const scope = query.get("scope") ?? "trip";
const title = document.getElementById("title");
const status = document.getElementById("status");
const list = document.getElementById("visits");
const focus = { visit: null };
let generation = 0;
let planner = null;

const show = (text) => {
  status.textContent = text;
  status.hidden = !text;
};

const fetchPlan = async () => {
  const token = localStorage.getItem("token");
  const response = await fetch(`/api/v1/plans/${encodeURIComponent(planId)}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    cache: "no-store",
  });
  return response.ok ? response.json() : null;
};

const project = async (plan, day) =>
  JSON.parse(await planner.call(JSON.stringify({ protocol: 1, op: "project", plan, day })));

const row = (visit, start, label) => {
  const item = document.createElement("li");
  item.dataset.visit = visit;
  item.textContent = `${start} ${label}`;
  item.setAttribute("aria-current", String(focus.visit === visit));
  item.addEventListener("click", () => {
    focus.visit = focus.visit === visit ? null : visit;
    for (const other of list.querySelectorAll("li[data-visit]")) {
      other.setAttribute("aria-current", String(other.dataset.visit === focus.visit));
    }
  });
  return item;
};

const render = async () => {
  const mine = ++generation;
  const record = await fetchPlan();
  if (mine !== generation) return;
  if (!record) {
    list.replaceChildren();
    show("Not available");
    return;
  }
  const plan = record.plan;
  const labels = Object.fromEntries(plan.places.map((place) => [place.id, place.label]));
  const places = Object.fromEntries(plan.visits.map((visit) => [visit.id, labels[visit.place] ?? visit.place]));
  const first = await project(plan, scope.startsWith("day:") ? scope.slice(4) : "1970-01-01");
  const days = scope.startsWith("day:") ? [scope.slice(4)] : first.days ?? [];
  const rows = [];
  for (const day of days) {
    const projection = await project(plan, day);
    if (mine !== generation || !projection.ok) return;
    const heading = document.createElement("li");
    heading.className = "day";
    heading.textContent = day;
    rows.push(heading);
    projection.visits.forEach((visit, n) => rows.push(row(visit, projection.starts[n], places[visit])));
  }
  if (mine !== generation) return;
  title.textContent = record.title;
  list.replaceChildren(...rows);
  show(rows.length ? "" : "No visits");
};

planner = await connect(new URL("./", import.meta.url));
if (!planner.canEdit) {
  show("Planner unavailable");
} else {
  await render();
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && render());
}
