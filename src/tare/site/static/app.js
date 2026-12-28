// tare's dashboard: loads data.json, draws each chart of charts.js with Chart.js, the module graphs of graph.js, and
// the layout and tools tables.
"use strict";

(() => {
  const state = { range: "all", resolution: "daily", scale: "linear", theme: "auto" };
  const drawn = [];
  let data = { title: "", days: [], graphs: [] };

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const number = (value) => (value == null ? "–" : Number(value).toLocaleString("en-US"));

  function el(tag, props = {}, children = []) {
    const node = Object.assign(document.createElement(tag), props);
    for (const child of [].concat(children)) node.append(child instanceof Node ? child : String(child));
    return node;
  }

  function daysInRange() {
    const days = data.days;
    if (state.range === "all" || !days.length) return days;
    const end = new Date(`${days[days.length - 1].date}T00:00:00Z`);
    end.setUTCDate(end.getUTCDate() - Number(state.range) + 1);
    const start = end.toISOString().slice(0, 10);
    return days.filter((day) => day.date >= start);
  }

  function colourOf(line, index) {
    if (line.neutral) return css("--series-other");
    return line.ramp ? css(`--ramp-${Math.min(line.ramp, 6)}`) : css(`--series-${((line.colour ?? index) % 8) + 1}`);
  }

  function dataset(spec, line, index, buckets) {
    const colour = colourOf(line, index);
    const values = buckets.map((bucket) => line.value(bucket));
    const common = { label: line.label, data: values, borderColor: colour, backgroundColor: colour };
    if (spec.type === "bar") {
      // stacked segments keep a thin gap of the surface between them
      const gap = spec.stacked ? { borderColor: css("--surface"), borderWidth: { top: 1 } } : { borderWidth: 0 };
      if (line.below != null) {
        const below = css(`--series-${line.below + 1}`);
        common.backgroundColor = values.map((value) => (value < 0 ? below : colour));
      }
      return { ...common, ...gap, borderRadius: 2, maxBarThickness: 24 };
    }
    // a value with none on either side has no line to show it, so it gets a point
    const alone = values.map((value, at) => value != null && values[at - 1] == null && values[at + 1] == null);
    return { ...common, borderWidth: 2, pointRadius: alone.map((single) => (single ? 4 : 0)), pointHoverRadius: 5, spanGaps: false,
      tension: 0, borderDash: line.dash ?? [] };
  }

  // One legend entry per group of lines, showing and hiding them together.
  function groupedLegend(lines) {
    const first = (index) => lines.findIndex((line) => line.group === lines[index].group) === index;
    return {
      generateLabels: (chart) => Chart.defaults.plugins.legend.labels.generateLabels(chart)
        .filter((item) => first(item.datasetIndex))
        .map((item) => ({ ...item, text: lines[item.datasetIndex].group, lineDash: [] })),
      onClick: (event, item, legend) => {
        const visible = !legend.chart.isDatasetVisible(item.datasetIndex);
        lines.forEach((line, index) => {
          if (line.group === lines[item.datasetIndex].group) legend.chart.setDatasetVisibility(index, visible);
        });
        legend.chart.update();
      },
    };
  }

  function options(spec, lines) {
    const ink = css("--text-secondary");
    const grid = css("--grid");
    const log = spec.log && state.scale === "log";
    const axis = { ticks: { color: ink }, grid: { color: grid }, border: { color: css("--axis") } };
    const labels = { color: ink, boxWidth: 12, boxHeight: 12 };
    // a line's legend entry is a piece of the line, so its dash shows
    if (spec.type !== "bar") Object.assign(labels, { usePointStyle: true, pointStyle: "line", pointStyleWidth: 24 });
    const legend = { display: lines.length > 1, position: "bottom", labels };
    if (lines.some((line) => line.group)) {
      const { generateLabels, onClick } = groupedLegend(lines);
      Object.assign(labels, { generateLabels });
      Object.assign(legend, { onClick });
    }
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend,
        tooltip: { callbacks: { label: (item) => ` ${item.dataset.label}: ${number(item.raw)}` } },
      },
      scales: {
        x: { ...axis, stacked: Boolean(spec.stacked), grid: { display: false }, ticks: { color: ink, maxTicksLimit: 8 } },
        y: { ...axis, stacked: Boolean(spec.stacked), type: log ? "logarithmic" : "linear", beginAtZero: !log,
          max: spec.max },
      },
    };
  }

  function drawChart(spec, card, days) {
    const buckets = TareCharts.buckets(days, spec.weekly ? "weekly" : state.resolution);
    // a line without a value in the range (a language the repository does not use) is left out, legend included
    const measured = spec.series(data.days)
      .map((line, index) => ({ line, set: dataset(spec, line, index, buckets) }))
      .filter(({ set }) => set.data.some((value) => value != null));
    const plot = card.querySelector(".plot");
    plot.replaceChildren();
    if (!measured.length) {
      plot.append(el("p", { className: "missing", textContent: "Not measured in this range" }));
      return;
    }
    const canvas = el("canvas", { role: "img", ariaLabel: `${spec.title}: ${spec.note}` });
    plot.append(canvas);
    const labels = buckets.map((bucket) => bucket.label);
    const datasets = measured.map(({ set }) => set);
    const chartOptions = options(spec, measured.map(({ line }) => line));
    drawn.push(new Chart(canvas, { type: spec.type || "line", data: { labels, datasets }, options: chartOptions }));
  }

  const WINDOWS = ["14", "30"];
  const TOP_FILES = 20;
  const percent = (part, whole) => (whole ? `${(Math.round((1000 * part) / whole) / 10).toFixed(1)}%` : "–");

  // Per module and per file, the rework of the days in range, summed per window (only the days it matured for). The
  // windows cover different days, so each says which.
  function drawRework(days) {
    const modules = {};
    const files = {};
    const covered = { 14: [], 30: [] };
    for (const day of days) {
      for (const window of WINDOWS) {
        const fate = day.rework?.[window];
        if (!fate) continue;
        covered[window].push(day.date);
        for (const [name, counts] of Object.entries(fate.modules)) {
          const entry = (modules[name] ??= { 14: { added: 0, reworked: 0 }, 30: { added: 0, reworked: 0 } });
          entry[window].added += counts.added;
          entry[window].reworked += counts.reworked;
        }
        for (const [path, reworked] of Object.entries(fate.files)) {
          const entry = (files[path] ??= { 14: 0, 30: 0 });
          entry[window] += reworked;
        }
      }
    }
    const moduleRows = Object.entries(modules)
      .sort((a, b) => b[1][14].reworked - a[1][14].reworked || a[0].localeCompare(b[0]))
      .map(([name, entry]) => el("tr", {}, [
        el("td", { textContent: name === "." ? ". (root)" : name }),
        ...WINDOWS.flatMap((window) => [
          el("td", { className: "number" }, covered[window].length ? number(entry[window].added) : "–"),
          el("td", { className: "number" }, percent(entry[window].reworked, entry[window].added)),
        ]),
      ]));
    const fileRows = Object.entries(files)
      .sort((a, b) => b[1][14] - a[1][14] || b[1][30] - a[1][30] || a[0].localeCompare(b[0]))
      .slice(0, TOP_FILES)
      .map(([path, entry]) => el("tr", {}, [
        el("td", { textContent: path }),
        ...WINDOWS.map((window) =>
          el("td", { className: "number" }, covered[window].length ? number(entry[window]) : "–")),
      ]));
    const groups = (span) => WINDOWS.map((window) => {
      const dates = covered[window];
      const [from, to] = [dates[0], dates[dates.length - 1]].map((date) => date?.replaceAll("-", "\u2011")); // unbroken
      const written = dates.length ? `lines of ${from} to ${to}` : "no lines old enough yet";
      return { span, title: `Within ${window} days`, note: written };
    });
    document.getElementById("rework-tables").replaceChildren(
      table("Rework by module", ["module", "added", "reworked", "added", "reworked"], moduleRows, groups(2)),
      table(`The ${TOP_FILES} most reworked files`, ["file", "lines reworked", "lines reworked"], fileRows, groups(1)),
    );
  }

  function drawCharts() {
    drawn.splice(0).forEach((chart) => chart.destroy());
    const days = daysInRange();
    drawRework(days);
    document.querySelectorAll(".card[data-chart]").forEach((card) => {
      drawChart(TareCharts.CHARTS[Number(card.dataset.chart)], card, days);
    });
  }

  // A ? that shows what the metric means while hovered or focused (a tap does both); the styles do the showing.
  function help(title, id) {
    const button = el("button", { type: "button", className: "help-mark", ariaLabel: `What is ${title}?`, textContent: "?" });
    button.setAttribute("aria-describedby", id);
    button.addEventListener("click", () => button.focus()); // Safari does not focus a button it clicks
    button.addEventListener("keydown", (event) => event.key === "Escape" && button.blur());
    const tip = el("span", { id, className: "help-tip", role: "tooltip", textContent: TareCharts.HELP[title] });
    return el("span", { className: "help" }, [button, tip]);
  }

  function cards() {
    TareCharts.CHARTS.forEach((spec, index) => {
      const card = el("article", { className: "card" }, [
        el("div", { className: "card-head" }, [el("h3", { textContent: spec.title }), help(spec.title, `help-${index}`)]),
        el("p", { className: "note", textContent: spec.note }),
        el("div", { className: "plot" }),
      ]);
      card.dataset.chart = String(index);
      document.querySelector(`.grid[data-section="${spec.section}"]`).append(card);
    });
  }

  // `groups`: headings above the columns that follow the first, each over `span` of them.
  function table(caption, head, rows, groups = []) {
    const above = groups.map(({ span, title, note }) =>
      el("th", { colSpan: span, scope: "colgroup" }, [title, el("span", { className: "days", textContent: note })]));
    return el("table", {}, [
      el("caption", { textContent: caption }),
      el("thead", {}, [
        ...(above.length ? [el("tr", { className: "groups" }, [el("td"), ...above])] : []),
        el("tr", {}, head.map((name) => el("th", { textContent: name }))),
      ]),
      el("tbody", {}, rows),
    ]);
  }

  function countRows(counts) {
    return Object.entries(counts || {})
      .sort((a, b) => b[1] - a[1])
      .map(([name, files]) => el("tr", {}, [el("td", { textContent: name }), el("td", { className: "number" }, number(files))]));
  }

  function drawLayout(day) {
    const layout = day.layout;
    const files = { tests: layout.tests, generated: layout.generated, docs: layout.docs, excluded: layout.excluded };
    const config = Object.entries(layout.config || {}).map(([key, value]) =>
      el("tr", {}, [el("td", { textContent: key }), el("td", { textContent: JSON.stringify(value) })]),
    );
    const commit = [["commit", (day.commit || "").slice(0, 12)], ["tare", day.tare]].map(([key, value]) =>
      el("tr", {}, [el("td", { textContent: key }), el("td", { textContent: value || "–" })]),
    );
    document.getElementById("layout-tables").replaceChildren(
      table("Languages", ["language", "files"], countRows(layout.languages)),
      table("Modules", ["module", "files"], countRows(layout.modules)),
      table("Files by category", ["category", "files"], countRows(files)),
      table("tare.yaml and commit", ["key", "value"], [...commit, ...config]),
    );
  }

  // One row per run of days with the same versions; a version that moved from the row before stands out.
  function drawTools() {
    const names = [...new Set(data.days.flatMap((day) => Object.keys(day.tools || {})))].sort();
    const runs = [];
    for (const day of data.days) {
      const versions = { tare: day.tare, ...day.tools };
      const previous = runs[runs.length - 1];
      if (previous && JSON.stringify(previous.versions) === JSON.stringify(versions)) previous.to = day.date;
      else runs.push({ from: day.date, to: day.date, versions });
    }
    const rows = runs.reverse().map((run, index, all) => {
      const older = all[index + 1];
      const cells = ["tare", ...names].map((name) => {
        const changed = older && older.versions[name] !== run.versions[name];
        return el("td", { className: changed ? "changed" : "", textContent: run.versions[name] || "–" });
      });
      const span = run.from === run.to ? run.from : `${run.from} – ${run.to}`;
      return el("tr", {}, [el("td", { textContent: span }), ...cells]);
    });
    document.getElementById("tools").replaceChildren(table("Versions per day", ["days", "tare", ...names], rows));
  }

  function fillDays() {
    const picker = document.getElementById("day");
    const options = [...data.days].reverse().map((day, index) => el("option", { value: String(data.days.length - 1 - index), textContent: day.date }));
    picker.replaceChildren(...options);
    picker.addEventListener("change", () => drawLayout(data.days[Number(picker.value)]));
    drawLayout(data.days[data.days.length - 1]);
  }

  // --- the module graph of the package or project picked, its cycle breakers and every graph's counts

  const graphs = () => data.graphs || [];

  function graphHint() {
    document.getElementById("graph-detail").replaceChildren(
      el("p", { className: "note", textContent: "Click a module to see what it imports and what imports it." }),
    );
  }

  // What one module imports and what imports it, each with the number of imports and the cycle breaker among them.
  const BREAKER_NAMES = { runtime: "runtime cycle breaker", "type-only": "type-only cycle breaker", unknown: "cycle breaker" };

  function breakerMark(kind) {
    return kind ? el("span", { className: `breaker ${kind}`, textContent: ` ${BREAKER_NAMES[kind]}` }) : "";
  }

  function drawPicked(graph, id) {
    if (id == null) return graphHint();
    const labels = Object.fromEntries(graph.nodes.map((node) => [node.id, node]));
    const row = (other, link) => el("tr", {}, [
      el("td", { title: other }, [labels[other]?.label ?? other, breakerMark(link.breaker)]),
      el("td", { className: "number" }, number(link.imports)),
    ]);
    const imports = graph.links.filter((link) => link.source === id).map((link) => row(link.target, link));
    const dependents = graph.links.filter((link) => link.target === id).map((link) => row(link.source, link));
    const node = labels[id];
    const modules = node && node.modules > 1 ? ` (${number(node.modules)} modules)` : "";
    document.getElementById("graph-detail").replaceChildren(
      el("h3", { textContent: `${id}${modules}` }),
      table(`Imports (${imports.length})`, ["module", "imports"], imports),
      table(`Imported by (${dependents.length})`, ["module", "imports"], dependents),
    );
  }

  // The breakers grouped by the module imported, the one with the most first: often a few modules hold most of them.
  // A module's button picks its node in the graph.
  function breakerList(graph, name, pairs) {
    const title = el("h3", { textContent: `${name} of ${graph.label} (${number(pairs.length)})` });
    if (!pairs.length) return el("div", {}, [title, el("p", { className: "note", textContent: "None" })]);
    const importers = {};
    for (const [importer, imported] of pairs) (importers[imported] ??= []).push(importer);
    const groups = Object.entries(importers)
      .sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]))
      .map(([imported, names]) => el("li", {}, [
        el("div", { className: "breaker-target" }, [moduleButton(graph, imported), el("span", {
          className: "breaker-count", textContent: `${number(names.length)} import${names.length > 1 ? "s" : ""}`,
        })]),
        el("div", { className: "breaker-importers" }, names.sort().map((importer) => moduleButton(graph, importer))),
      ]));
    const note = "Imports to remove to leave no cycle: each module imported, then those importing it. "
      + "Click one to find it in the graph.";
    return el("div", {}, [title, el("p", { className: "note", textContent: note }),
      el("ul", { className: "breaker-groups", tabIndex: 0, ariaLabel: title.textContent }, groups)]);
  }

  // A module by its name inside its package (its path, in a TypeScript project), the full one on hover.
  function moduleButton(graph, module) {
    const inPackage = graph.language === "python" && module.startsWith(`${graph.label}.`);
    const button = el("button", { type: "button", className: "module-link", title: module,
      textContent: inPackage ? module.slice(graph.label.length + 1) : module });
    button.addEventListener("click", () => {
      // a Python package's node holds every module below it, but the package's own node only itself
      const node = graph.nodes.find(({ id }) => id === module)
        ?? graph.nodes.find(({ id }) => id !== graph.label && module.startsWith(`${id}.`));
      if (!node) return;
      TareGraph.pick(node.id);
      drawPicked(graph, node.id);
      document.getElementById("graph-card").scrollIntoView({ block: "start" });
    });
    return button;
  }

  function graphTables(graph) {
    const listed = graph.runtime_cycle_breakers
      ? [breakerList(graph, "Runtime cycle breakers", graph.runtime_cycle_breakers),
        breakerList(graph, "Type-only cycle breakers", graph.type_only_cycle_breakers)]
      : [breakerList(graph, "Cycle breakers", graph.cycle_breakers)];
    const counts = graphs().map((each) => el("tr", {}, [
      el("td", { textContent: each.label }),
      el("td", { className: "number" }, number(each.modules)),
      el("td", { className: "number" }, number(each.edges)),
      el("td", { className: "number" }, number(each.cycle_breakers.length)),
      el("td", { className: "number" }, number(each.runtime_cycle_breakers?.length)),
      el("td", { className: "number" }, number(each.type_only_cycle_breakers?.length)),
      el("td", { className: "number" }, number(each.cycles.length)),
      el("td", { className: "number" }, number(each.runtime_cycles?.length)),
    ]));
    document.getElementById("graph-breakers").replaceChildren(...listed);
    document.getElementById("graph-tables").replaceChildren(
      table("Every package and project", ["package", "modules", "edges", "cycle breakers", "runtime", "type-only", "cycles",
        "runtime"], counts),
    );
  }

  function showGraph(index) {
    const graph = graphs()[index];
    const level = graph.language === "python"
      ? "Cycles are between the children of the package, the nodes, each counted with everything below it: "
        + "a loop can exist between two folders with none between their files."
      : "Cycles are between files, the nodes.";
    const breakers = graph.runtime_cycle_breakers
      ? `${number(graph.runtime_cycle_breakers.length)} runtime cycle breakers drawn thick in red, `
        + `${number(graph.type_only_cycle_breakers.length)} type-only ones dashed in purple`
      : `${number(graph.cycle_breakers.length)} cycle breakers drawn thick in red`;
    document.getElementById("graph-note").textContent =
      `${number(graph.nodes.length)} nodes, ${number(graph.links.length)} links; ${breakers}. ${level}`;
    graphHint();
    graphTables(graph);
    TareGraph.draw(document.getElementById("graph"), graph, css, (id) => drawPicked(graph, id));
  }

  // The loops there at run time come first; an older day only knows those of all imports.
  const tangle = (graph) => (graph.runtime_cycle_breakers ?? graph.cycle_breakers).length;

  function fillGraphs() {
    const all = graphs();
    const card = document.getElementById("graph-card");
    document.getElementById("graph-missing").hidden = all.length > 0;
    card.querySelectorAll(".graph-head, .graph-body, #graph-breakers, #graph-tables").forEach((part) => (part.hidden = !all.length));
    if (!all.length || typeof cytoscape === "undefined") return;
    const picker = document.getElementById("graph-package");
    picker.replaceChildren(...all.map((graph, index) => el("option", {
      value: String(index),
      textContent: `${graph.label} (${number(tangle(graph))} ${graph.runtime_cycle_breakers ? "runtime " : ""}cycle breakers)`,
    })));
    // the most tangled first, then the most edges
    const first = all.reduce((best, graph, index) => {
      const top = all[best];
      return tangle(graph) > tangle(top) || (tangle(graph) === tangle(top) && graph.edges > top.edges) ? index : best;
    }, 0);
    picker.value = String(first);
    picker.addEventListener("change", () => showGraph(Number(picker.value)));
    document.getElementById("graph-fit").addEventListener("click", () => TareGraph.fit());
    showGraph(first);
  }

  function applyTheme() {
    if (state.theme === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = state.theme;
  }

  function listen() {
    document.getElementById("controls").addEventListener("change", (event) => {
      state[event.target.name] = event.target.value;
      if (event.target.name === "theme") {
        applyTheme();
        TareGraph.restyle(css);
      }
      drawCharts();
    });
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (state.theme !== "auto") return;
      TareGraph.restyle(css);
      drawCharts();
    });
  }

  async function start() {
    const response = await fetch("data.json", { cache: "no-cache" });
    data = await response.json();
    if (!data.days.length) {
      document.getElementById("empty").hidden = false;
      document.querySelectorAll("section").forEach((section) => (section.hidden = true));
      return;
    }
    const days = data.days;
    document.getElementById("span").textContent =
      `${days.length} days measured by tare, ${days[0].date} to ${days[days.length - 1].date}`;
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    cards();
    fillDays();
    drawTools();
    listen();
    drawCharts();
    fillGraphs();
  }

  document.addEventListener("DOMContentLoaded", start);
})();
