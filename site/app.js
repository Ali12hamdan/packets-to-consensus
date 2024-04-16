"use strict";

const { nodes, routes, examples } = observations;
const byId = (id) => document.getElementById(id);
const keyInput = byId("key");
const members = byId("members");
const point = (index, radius = 151) => {
  const angle = 2 * Math.PI * index / nodes.length;
  return [200 + radius * Math.sin(angle), 200 - radius * Math.cos(angle)];
};
let entry = examples[0].start;
let example = 0;

// The low five bits of Adler-32 come from the first running sum.
function slotOf(key) {
  const bytes = new TextEncoder().encode(key);
  return bytes.reduce((sum, byte) => (sum + byte) % 65521, 1) % routes[entry].length;
}

function drawHop(from, to) {
  const start = nodes.indexOf(from);
  const end = nodes.indexOf(to);
  const turns = (end - start + nodes.length) % nodes.length;
  const arc = document.createElementNS("http://www.w3.org/2000/svg", "path");
  // Draw finger jumps inside the ring so a skipped node never looks like a hop.
  const radius = turns === 1 ? 151 : 110;
  const sweep = turns > nodes.length / 2 ? 1 : 0;
  const line = turns === 1
    ? `M${point(start)} A151 151 0 0 1 ${point(end)}`
    : `M${point(start)} Q${point(start, radius)} ${point(start + .24, radius)}
       A110 110 0 ${sweep} 1 ${point(end - .24, radius)}
       Q${point(end, radius)} ${point(end)}`;
  arc.setAttribute("d", line);
  byId("links").append(arc);
  const arrow = document.createElementNS(arc.namespaceURI, "path");
  const middle = start + turns / 2;
  const [x, y] = point(middle, radius);
  arrow.setAttribute("transform", `translate(${x} ${y}) rotate(${360 * middle / nodes.length})`);
  arrow.setAttribute("d", "M-5 -6 2 0 -5 6");
  byId("links").append(arrow);
}

function showFingers(slot, path) {
  const table = observations.fingers[entry];
  const next = path[1];
  const chosen = next === table[0] ? 0 : table.lastIndexOf(next);
  byId("finger-summary").textContent = "Node " + entry;
  byId("fingers").replaceChildren(...table.map((peer, i) => {
    const row = document.createElement("tr");
    const step = 2 ** i;
    const start = (entry + step) % routes[entry].length;
    row.insertCell().textContent = "+" + step;
    row.insertCell().textContent = start;
    row.insertCell().textContent = i === chosen ? peer + " ← next" : peer;
    row.classList.toggle("chosen", i === chosen);
    return row;
  }));
  let note = "Each start slot points to the first node at or after it, wrapping at 32.";
  if (slot !== null) {
    if (path.length === 1) note = `Node ${entry} already owns slot ${slot}. No forwarding needed.`;
    else if (chosen === 0) note = `The immediate successor ${next} owns slot ${slot}.`;
    else note = `The largest usable finger sends the request to ${next} without passing slot ${slot}.`;
  }
  byId("finger-note").textContent = note;
}

function lookup() {
  const slot = keyInput.value ? slotOf(keyInput.value) : null;
  const path = slot === null ? [] : routes[entry][slot];
  const owner = path.at(-1);
  showFingers(slot, path);
  byId("owner").textContent = owner ?? "–";
  byId("slot").textContent = slot === null ? "No key" : "Slot " + slot;
  keyInput.setAttribute("aria-invalid", slot === null);
  const route = byId("path");
  if (slot === null) {
    route.textContent = "Enter a key";
    route.removeAttribute("aria-label");
  } else {
    route.textContent = path.length === 1 ? `${owner} · local` : path.join(" → ");
    route.setAttribute("aria-label", `Slot ${slot}, route ${path.join(" to ")}, owner ${owner}`);
  }
  byId("links").replaceChildren();
  path.slice(1).forEach((to, i) => drawHop(path[i], to));
  nodes.forEach((node, i) => {
    const button = members.children[i];
    button.setAttribute("aria-pressed", node === entry);
    button.classList.toggle("used", path.includes(node));
    button.classList.toggle("owns", node === owner);
  });
}

function loadExample(index) {
  example = index;
  entry = examples[index].start;
  keyInput.value = examples[index].key;
  lookup();
}

nodes.forEach((node, i) => {
  const button = document.createElement("button");
  const [x, y] = point(i);
  button.style.left = x / 4 + "%";
  button.style.top = y / 4 + "%";
  button.textContent = node;
  button.setAttribute("aria-label", "Start at node " + node);
  button.title = "Start at node " + node;
  button.addEventListener("click", () => {
    entry = node;
    lookup();
  });
  members.append(button);
});
keyInput.addEventListener("input", lookup);
byId("sample").addEventListener("click", () => loadExample((example + 1) % examples.length));
byId("wrap").addEventListener("click", () => loadExample(1));
loadExample(0);

const captions = [
  ["All three agree", "Follower A forwards the increment to the leader. All three nodes report the new committed value."],
  ["Two votes are enough", "A pauses. The leader and B can still form a majority, so the next increment commits."],
  ["Accepted, still pending", "Both followers are paused. The leader accepts another 3 but cannot commit it alone. Six reads over 1.2 seconds all returned 3."],
  ["The majority returns", "A acknowledges the pending proposal. The leader commits it, and A learns the new value. The client never resends the increment."],
  ["All three agree again", "B resumes and catches up from the next snapshot. All three nodes now report the same total."],
];

function showStep(index) {
  const { ms, proposed, values } = observations.trace[index];
  Array.from(byId("steps").children).forEach((button, i) => {
    button.setAttribute("aria-pressed", i === index);
  });
  byId("time").textContent = "+" + (ms / 1000).toFixed(3) + " s";
  byId("total").textContent = "Proposed " + proposed;
  document.querySelectorAll(".cluster strong").forEach((node, i) => {
    node.textContent = values[i] ?? "Off";
    node.classList.toggle("paused", values[i] === null);
    node.classList.toggle("pending", values[i] !== null && proposed !== values[i]);
  });
  byId("result").textContent = captions[index][0];
  byId("detail").textContent = captions[index][1];
}

observations.trace.forEach((step, index) => {
  const button = document.createElement("button");
  const number = document.createElement("span");
  number.textContent = String(index + 1).padStart(2, "0");
  button.append(number, step.action);
  button.addEventListener("click", () => showStep(index));
  byId("steps").append(button);
});
showStep(2);
