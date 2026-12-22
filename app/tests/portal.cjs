// Run the actual inline dashboard script. Stub only chart drawing, without fetching CDNs.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { JSDOM } = require("jsdom");
const { window } = new JSDOM(readFileSync(process.argv[2], "utf8"), { runScripts: "outside-only" });
window.Plotly = {
  react(chart) { chart.textContent = "plotted"; },
  newPlot: async id => window.document.getElementById(id),
  Plots: { resize() {} },
  purge(chart) { (typeof chart === "string" ? window.document.getElementById(chart) : chart).replaceChildren(); }
};
const script = window.document.scripts[window.document.scripts.length - 1];
const app = window.eval(script.textContent + '\n;({D, state, positions, scenarioRun, krd, cards, totalReturn, render, holdingPeriod})');
const { D, state, positions, scenarioRun, krd, cards } = app;
const initialView = { pid: state.pid, asOf: state.asOf };
for (const [pid, checks] of Object.entries(D.check)) {
  state.pid = pid;
  state.asOf = D.portfolios[pid].days.at(-1);
  const pos = positions();
  for (const [name, shock] of Object.entries(D.scenarios)) {
    assert.ok(Math.abs(scenarioRun(pos, shock).pct - checks[name]) < 0.0001, pid + " " + name);
  }
  if (checks.krd) for (const [key, sleeves] of Object.entries(krd(pos))) {
    const value = Object.values(sleeves).reduce((a, b) => a + b, 0);
    assert.ok(Math.abs(value - checks.krd[key]) < 0.0001, pid + " KRD " + key);
  }
}
Object.assign(state, initialView);
if (process.argv[3] === "fixture") {
  const get = id => window.document.getElementById(id);
  assert.equal(D.portfolios.SHORT_DUR.perf.length, 1);
  assert.equal(get("meta").querySelector("b").textContent, D.client);
  assert.ok(get("hold-table").textContent.includes("A & <i>Trust</i>"));
  state.pid = "SHORT_DUR";
  app.render();
  const header = cards.detail.querySelector(".card-head");
  assert.equal(header.querySelector("h3").title, "");
  header.querySelector("h3").click();
  header.click();
  assert.ok(!get("modal").classList.contains("open"));
  header.querySelector(".expand").click();
  assert.ok(get("modal").classList.contains("open"));
  get("m-close").click();
  assert.equal(cards.detail._spec.layout.xaxis.ticks, "");
  assert.equal(cards.growth._spec.layout.xaxis.tickangle, 0);
  // One day of history: price, yield and cost are single points, each with its own shape
  const one = cards.detail._spec.traces;
  assert.ok(one.every(t => t.mode === "markers" && t.marker.color && t.marker.size > 0));
  assert.equal(new Set(one.map(t => t.marker.symbol)).size, one.length);
  assert.equal(JSON.stringify(one.map(t => t.name)), JSON.stringify(["Price", "Yield to worst (right)", "Cost"]));
  assert.ok(get("hold-table").textContent.includes("from 06/30/26"));
  assert.ok(cards.holdings._spec.table.rows[0][11].endsWith("*"));
  state.hPeriod = "SP";
  app.render();
  const per = app.holdingPeriod({ ...positions()[0], si: 0 });
  assert.equal(per.start, "2024-06-30");
  assert.equal(per.ret, 18); // 10 points price gain and four semiannual coupons
  assert.equal(per.dy, -50);
  const mid = app.holdingPeriod({ ...positions()[0], si: 0, bought: "2026-03-31" });
  const accrued = 2 * 91 / 182; // Dec 30 to Mar 31, next coupon Jun 30
  assert.ok(Math.abs(mid.ret - 100 * (110 + 2 - 100 - accrued) / (100 + accrued)) < 1e-9);
  assert.equal(cards.holdings._spec.table.total[11], "+8.00%");
  assert.equal(get("hold-table").tFoot.rows[0].cells[12].textContent, "+8.00%");
  const rows = [10, -10].map(ret => ({ per: { start: "2026-01-01", initial: 100, ret } }));
  assert.equal(app.totalReturn(rows), 0);
  rows[1].per.start = "2026-02-01";
  assert.equal(app.totalReturn(rows), null);
  const switchTo = pid => {
    get("port").value = pid;
    get("port").dispatchEvent(new window.Event("change"));
  };
  switchTo("MED_DUR");
  assert.equal(cards.growth._spec, null);
  assert.equal(cards.growth.querySelector(".stats").textContent, "");
  assert.equal(cards.growth.querySelector(".chart").textContent, "");
  assert.equal(get("g-start").options.length, 0);
  assert.ok([...cards.growth.querySelectorAll("button, select")].every(b => b.disabled));
  switchTo("SHORT_DUR");
  assert.ok(cards.growth._spec);
  assert.equal(get("g-start").disabled, false);
}
if (process.argv[3] === "selection") {
  const expected = process.argv.slice(4);
  assert.deepEqual(Object.keys(D.portfolios), expected);
  assert.deepEqual(Object.keys(D.check), expected);
  assert.deepEqual(Array.from(window.document.getElementById("port").options, o => o.value), expected);
}
if (process.argv[3] === "sections") {
  const doc = window.document;
  for (const key of ["scen", "hold", "perf", "krd"]) {
    assert.equal(Boolean(doc.getElementById(key + "-grid")), D.sections.includes(key));
  }
  assert.equal(Boolean(doc.querySelector(".scen-bar")), D.sections.includes("scen"));
  if (!D.sections.includes("scen")) {
    assert.equal(doc.querySelector("th[data-k=scen]"), null);
    assert.ok(!doc.querySelector("main").textContent.includes("Parallel +100"));
    assert.equal(Object.keys(D.scenarios).length, 0);
  }
  doc.getElementById("reset").click();
}
const assumptions = window.document.getElementById("assumptions");
assert.equal(assumptions.open, false);
if (D.sections.includes("scen")) {
  assert.ok(assumptions.contains(cards.shift));
  const chart = cards.shift.querySelector(".chart");
  assert.equal(chart.textContent, "");
  window.document.querySelector('#seg-curve [data-s="Bull flattener"]').click();
  assumptions.open = true;
  assumptions.dispatchEvent(new window.Event("toggle"));
  assert.equal(chart.textContent, "plotted");
  const shifts = () => [4, 20, 60].map(i => cards.shift._spec.traces[0].y[i]);
  assert.deepEqual(shifts(), Array.from(D.scenarios["Bull flattener"]));
  window.document.getElementById("reset").click();
  assert.deepEqual(shifts(), [100, 100, 100]);
} else {
  assert.equal(window.document.getElementById("shift-grid"), null);
}
if (process.argv[3] === "dates") {
  const get = id => window.document.getElementById(id);
  const row = () => cards.returns._spec.table.rows[0];
  assert.equal(state.asOf, "2026-06-30");
  assert.equal(row()[1], "2.00%");
  assert.equal(cards.returns._spec.table.rows[2][1], "1.00%");
  assert.equal(get("next").disabled, D.restricted);
  if (!D.restricted) {
    get("next").click();
    assert.equal(state.asOf, "2026-07-31");
    assert.equal(row()[1], "3.00%");
    assert.equal(row()[2], "3.00%");
    assert.equal(row()[3], "5.06%");
    assert.equal(get("g-end").value, state.asOf);
    assert.ok(get("hold-table").textContent.includes("LaterOnly"));
    get("prev").click();
    assert.equal(row()[1], "2.00%");
    get("latest").click();
    assert.equal(row()[1], "3.00%");
    get("reset").click();
    assert.equal(get("asof").value, "2026-06-30");
    assert.equal(get("g-end").value, get("asof").value);
  }
}
