"use strict";

// All values on this page come from local recordings bundled by scripts.site.
const cases = {
  udp: ["Recorded UDP · Stop-and-wait", "What if the last reply disappears?",
    "Withhold the final acknowledgement. The client sends the last packet again. Watch how many bytes the receiver writes on that retry, then try the empty file.",
    "udp_transfer"],
  tcp: ["Benchmark · Five paired runs", "Where does parallelism help?",
    "Compare one download thread and one sort process with six threads and four processes. Each run uses the same 24 lists of 100,000 integers. Shorter bars mean less time.",
    "tcp_sort"],
  weather: ["ZeroMQ · Simulated clock", "What expires during silence?",
    "Two subscribers follow different topics. Advance the clock from 29 to 30 seconds. The oldest weather sample expires even though the station is quiet. CO₂ events stay on their own stream.",
    "weather"],
  games: ["Recorded gRPC · Concurrent turns", "Who gets the opening move?",
    "Eight requests claim the center square on each of 16 boards. Inspect any board and request, then play through the rest of the first match. Each board has its own lock.",
    "tic_tac_toe"],
  chord: ["Recorded gRPC · Six endpoints", "Where does a key live?",
    "Follow the same key from four starting nodes. A lookup can reach the same owner by a different path. Inspect the finger table above to see why each jump was chosen.",
    "chord"],
  raft: ["gRPC · Controlled election", "How does a tie break?",
    "Four nodes need three votes. Step through a split vote, a new election and a leader failure. We control the order of the RPCs to make the tie repeatable. This counter keeps state in memory.",
    "raft", "election"],
};
const notes = {
  udp: "udp-transfer", tcp: "tcp-sorting", weather: "weather-streams",
  games: "multiplayer-games", chord: "chord-routing", raft: "replicated-counter",
};
const menu = [...document.querySelectorAll(".menu a")];
const rootUrl = "https://github.com/Ali12hamdan/packets-to-consensus/";
const number = (n) => n.toLocaleString("en-US");

function openCase() {
  const name = location.hash.slice(1);
  const known = Object.hasOwn(cases, name);
  if (!known && byId("question").textContent) return;
  const id = known ? name : "udp";
  const [kind, question, context, folder, data = id] = cases[id];
  for (const link of menu) {
    if (link.hash === "#" + id) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  }
  for (const panel of document.querySelectorAll("[data-case]")) {
    panel.hidden = panel.dataset.case !== id;
  }
  byId("kind").textContent = kind;
  byId("question").textContent = question;
  byId("context").textContent = context;
  byId("command").textContent = id === "tcp" ? "make benchmark" : "make demo-" + id;
  byId("case-study").href = rootUrl + "blob/main/VERIFICATION.md#" + notes[id];
  byId("code-link").href = rootUrl + "tree/main/" + folder;
  byId("test-link").href = rootUrl + "blob/main/tests/test_" + id + ".py";
  byId("trace-link").href = rootUrl + "blob/main/docs/evidence/" + data + ".json";
  if (known) byId("systems").scrollIntoView();
}
window.addEventListener("hashchange", openCase);
menu.forEach((link) => link.addEventListener("click", () => {
  if (link.hash === location.hash) byId("systems").scrollIntoView();
}));
openCase();

function element(tag, label, style) {
  const node = document.createElement(tag);
  node.textContent = label;
  if (style) node.className = style;
  return node;
}

function controls(id, options, start, render) {
  const group = byId(id);
  function select(index) {
    Array.from(group.children).forEach((b, i) => b.setAttribute("aria-pressed", index === i));
    render(index);
  }
  group.replaceChildren(...options.map((label, index) => {
    const button = element("button", label);
    button.type = "button";
    button.addEventListener("click", () => select(index));
    return button;
  }));
  select(start);
}

controls("udp-mode", ["Normal", "Drop final ACK", "Empty file"], 1, (i) => {
  const result = observations.udp[["normal", "lost", "empty"][i]];
  const packets = result.events.map((event, j) => {
    const retry = result.events[j - 1]?.dropped;
    const packet = element("div", "", "packet" + (event.dropped ? " missed" : ""));
    const title = retry ? "Retry" : event.packet;
    packet.append(
      element("b", title + " " + event.bit),
      element("span", event.dropped ? "ACK lost ×" : "← ACK " + event.ack),
      element("strong", "+" + number(event.added) + " B"),
    );
    return packet;
  });
  byId("packets").replaceChildren(...packets);
  const msg = i ? "The retry writes zero additional bytes." : "Every acknowledgement arrived.";
  byId("receipt").textContent = `${number(result.bytes)} bytes verified · ${result.completions} completion. ${msg}`;
});

const bench = observations.tcp;
controls("trial", ["Median", ...bench.modes[0].trials.map((_, i) => String(i + 1))], 0, (trial) => {
  const target = byId("timing");
  target.replaceChildren();
  const max = Math.max(...bench.modes.flatMap((mode) => [mode.download.high, mode.sort.high]));
  for (const phase of ["download", "sort"]) {
    target.append(element("p", phase === "download" ? "Download" : "Numeric sort", "legend"));
    for (const mode of bench.modes) {
      const t = trial ? mode.trials[trial - 1][phase] : mode[phase].median;
      const line = element("div", "", "chart-line");
      const track = element("div", "", "rail");
      const bar = element("div", "", "bar");
      bar.style.width = (100 * t / max) + "%";
      track.append(bar);
      const duration = element("strong", t.toFixed(3) + " s");
      line.append(element("span", mode.name), track, duration);
      target.append(line);
      if (!trial) {
        const {low, high} = mode[phase];
        target.append(element("small", `Range ${low.toFixed(3)}–${high.toFixed(3)} s`));
      }
    }
  }
  byId("hardware").textContent = (trial ? `Trial ${trial}. ` : "Five-run median. ") + bench.environment + ".";
});

const weather = observations.weather;
function updateWeather() {
  const second = Number(byId("clock").value);
  const event = weather.steps.find((step) => step.second === second);
  byId("seconds").textContent = "+" + second + " seconds";
  byId("tick").textContent = second === 50 ? "Reset" : "+1 second";
  const values = event.average;
  byId("sensors").replaceChildren(
    element("strong", values ? values[0] + "°C" : "— °C"),
    element("strong", values ? values[1] + "%" : "— %"),
    element("span", event.advice),
  );
  byId("samples").replaceChildren(...weather.samples.map((sample) => {
    const active = event.active.includes(sample.second);
    const item = element("div", "", active ? "fresh" : "expired");
    item.append(element("span", `${sample.temperature}°C · ${sample.humidity}%`),
      element("b", `${second - sample.second}s old · ${active ? "active" : "expired"}`));
    return item;
  }));
}
byId("clock").addEventListener("input", updateWeather);
byId("tick").addEventListener("click", () => {
  const clock = byId("clock");
  clock.value = clock.value === clock.max ? 29 : Number(clock.value) + 1;
  updateWeather();
});
weather.alarms.forEach((alarm) => {
  const item = element("div", "", alarm.alert ? "warning" : "");
  item.append(element("span", alarm.ppm + " ppm"), element("b", alarm.alert ? "Alert" : "No alert"));
  byId("alerts").append(item);
});
updateWeather();

const games = observations.games;
controls("game-mode", ["Race 128 moves", "Finish board 1"], 0, (index) => {
  byId("race").hidden = index !== 0;
  byId("match").hidden = index === 0;
});
controls("boards", games.boards.map((board) => String(board.game)), 0, (index) => {
  const board = games.boards[index];
  const rejected = board.requests.findIndex((status) => status !== "OK");
  controls("attempts", board.requests.map((s, i) => (i + 1) + (s === "OK" ? " ✓" : " ×")), rejected, (i) => {
    const status = board.requests[i];
    byId("decision").textContent = `Board ${board.game} · Request ${i+1} · ${status}. ` +
      (status === "OK" ? "X takes the center. O moves next." : "X already took the center. The turn belongs to O.");
  });
  Array.from(byId("attempts").children).forEach((button, i) => {
    button.classList.toggle("won", board.requests[i] === "OK");
    button.setAttribute("aria-label", `Request ${i+1}, ${board.requests[i]}`);
  });
});
controls("moves", games.moves.map((move) => move.mark + move.cell), 0, (i) => {
  const played = games.moves.slice(0, i + 1);
  const finished = played.length === games.moves.length;
  const cells = Array.from({length: 9}, (_, j) => {
    const mark = played.find((move) => move.cell === j + 1)?.mark ?? "";
    const cell = element("span", mark);
    cell.classList.toggle("win", finished && [3, 5, 7].includes(j + 1));
    return cell;
  });
  byId("grid").replaceChildren(...cells);
  byId("outcome").textContent = finished ? `${games.winner} wins on the diagonal. No turn remains.`
    : `Move ${i + 1} of ${games.moves.length} · ${games.moves[i+1].mark} plays next.`;
});

const keyTrace = observations.chord;
byId("key-name").textContent = keyTrace.key + " → " + keyTrace.value;
byId("key-slot").textContent = "Slot " + keyTrace.slot;
controls("operations", ["Save", "Find", "Remove", "Find again"], 0, (index) => {
  const event = keyTrace.events[index];
  const journey = byId("journey");
  journey.replaceChildren();
  event.route.forEach((id, i) => {
    if (i) journey.append(element("span", "→"));
    journey.append(element("b", id));
  });
  byId("reply").textContent = `${event.action} via node ${event.route[0]} · Node ${event.route.at(-1)} returned “${event.result}”.`;
  byId("follow").onclick = () => {
    entry = event.route[0];
    keyInput.value = keyTrace.key;
    lookup();
    byId("finger-details").open = true;
  };
});

const reasons = [
  "Two candidates each get two votes. A four-node cluster needs three.",
  "Both candidates return to follower state. Neither can commit an update.",
  "Node 0 wins the next term and commits 3 with all four nodes online.",
  "Node 0 is suspended. The other three nodes keep their committed values.",
  "The three active nodes elect node 2, which commits another 2.",
  "Node 0 rejoins as a follower. All four report 5. It cast no vote in term 3.",
];
controls("rounds", ["Split", "Tie", "Elect", "Pause", "Replace", "Rejoin"], 0, (index) => {
  const step = observations.election[index];
  byId("motion").textContent = step.action;
  byId("peers").replaceChildren(...step.roles.map((role, i) => {
    const row = document.createElement("tr");
    row.className = role.toLowerCase();
    for (const value of [i, role, step.terms[i], step.votes[i], step.values[i]]) {
      row.insertCell().textContent = value ?? "–";
    }
    return row;
  }));
  byId("majority").textContent = reasons[index];
});
