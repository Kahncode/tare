// The charts of tare's dashboard: what each draws from the series of days, apart from how the page renders them.
// A chart's values come from buckets of days (one day each, or the days of a week): a level (lines of code, a
// complexity) takes the bucket's last day, a flow (churn, commits, net growth) sums its days.
"use strict";

const TareCharts = (() => {
  const get = (record, path) => path.split(".").reduce((value, key) => (value == null ? null : value[key]), record);
  const last = (bucket) => bucket.days[bucket.days.length - 1];
  const level = (path) => (bucket) => get(last(bucket), path);
  const sum = (path) => (bucket) => {
    const found = bucket.days.map((day) => get(day, path)).filter((value) => value != null);
    return found.length ? found.reduce((total, value) => total + value, 0) : null;
  };

  // The Monday of a date's ISO week, as YYYY-MM-DD (dates are UTC days).
  function weekOf(isoDate) {
    const day = new Date(`${isoDate}T00:00:00Z`);
    day.setUTCDate(day.getUTCDate() - ((day.getUTCDay() + 6) % 7));
    return day.toISOString().slice(0, 10);
  }

  function buckets(days, resolution) {
    if (resolution !== "weekly") return days.map((day) => ({ label: day.date, days: [day] }));
    const weeks = new Map();
    for (const day of days) {
      const week = weekOf(day.date);
      if (!weeks.has(week)) weeks.set(week, { label: `week of ${week}`, days: [] });
      weeks.get(week).days.push(day);
    }
    return [...weeks.values()];
  }

  // The lower bound of a distribution's bucket label ("11-25", ">100"), to keep buckets in order.
  const lowerBound = (label) => (label.startsWith(">") ? Infinity : Number.parseInt(label, 10));

  function bucketLabels(days, path) {
    const labels = new Set();
    for (const day of days) Object.keys(get(day, path) || {}).forEach((label) => labels.add(label));
    return [...labels].sort((a, b) => lowerBound(a) - lowerBound(b));
  }

  // Colours, as places in the palette (`--series-1` is 0). A colour names a thing and a dash a figure of it, so max, p95
  // and avg share one colour. Red is kept for what was lost: no module, package or marker takes it.
  const BLUE = 0;
  const RED = 7;

  // The figures of one distribution, each with its dash.
  const FIGURES = [["max", []], ["p95", [6, 3]], ["avg", [2, 2]]];

  const summaryLines = (path) =>
    FIGURES.map(([figure, dash]) => ({ label: figure, value: level(`${path}.${figure}`), colour: BLUE, dash }));

  function median(values) {
    const ordered = [...values].sort((a, b) => a - b);
    const middle = Math.floor(ordered.length / 2);
    return ordered.length % 2 ? ordered[middle] : (ordered[middle - 1] + ordered[middle]) / 2;
  }

  const moduleSizes = (bucket) => Object.values(level("growth.modules")(bucket) || {});
  const spread = (pick) => (bucket) => {
    const sizes = moduleSizes(bucket);
    return sizes.length ? pick(sizes) : null;
  };

  // The largest entries of the last day keep their own line (and colour, whatever the range); the rest is "other".
  // `pick(day)` gives a day's value per name (null when it holds none), `labelOf(name)` a line's label, `rank(day)` the
  // values the names are ranked by.
  // `coloursOf(names)` gives those lines their colours, else they take them in order.
  const OWN_LINES = 7;

  const ranking = (counts) => Object.keys(counts).sort((a, b) => counts[b] - counts[a] || a.localeCompare(b));

  // A colour for each of at most seven names, the same in every chart: that of the module it lies in when that module
  // has one and no name before it took it, else a free one. `moduleOf(name)` is null for what lies in no module.
  function moduleColours(all, names, moduleOf) {
    const modules = ranking((all.length && all[all.length - 1].growth.modules) || {}).slice(0, OWN_LINES);
    const colours = {};
    const free = new Set(Array.from({ length: OWN_LINES }, (_, colour) => colour));
    for (const name of names) {
      const colour = modules.indexOf(moduleOf(name));
      if (free.delete(colour)) colours[name] = colour;
    }
    for (const name of names) {
      if (name in colours) continue;
      [colours[name]] = free;
      free.delete(colours[name]);
    }
    return colours;
  }

  function rankedLines(all, pick, labelOf, rank = pick, coloursOf = () => ({})) {
    const ranked = ranking((all.length && rank(all[all.length - 1])) || {});
    const own = ranked.slice(0, OWN_LINES);
    const colours = coloursOf(own);
    const lines = own.map((name, index) => ({
      label: labelOf(name), colour: colours[name] ?? index, value: (bucket) => pick(last(bucket))?.[name] ?? null,
    }));
    if (ranked.length > OWN_LINES) {
      const rest = (bucket) => {
        const found = pick(last(bucket));
        if (!found) return null;
        const values = Object.entries(found).filter(([name]) => !own.includes(name)).map(([, value]) => value);
        return values.includes(null) ? null : values.reduce((total, value) => total + value, 0);
      };
      lines.push({ label: "other", neutral: true, value: rest });
    }
    return lines;
  }

  const moduleLines = (all) =>
    rankedLines(all, (day) => day.growth.modules, (name) => (name === "." ? ". (root)" : name));

  // Per package or project (Python packages, TypeScript projects), one count of its module graph; the largest are
  // those of the count `ranked`.
  function graphLines(field, ranked = field) {
    return (all) => {
      const latest = all.length ? all[all.length - 1].dependencies || {} : {};
      const counts = (name) => (day) => {
        if (!day.dependencies || !Object.keys(day.dependencies).length) return null;
        return Object.fromEntries(Object.entries(day.dependencies).map(([key, found]) => [key, found[name]]));
      };
      // by edges in every chart, so that the packages left with a free colour take the same one everywhere
      const coloursOf = (own) =>
        moduleColours(all, [...own].sort((a, b) => latest[b].edges - latest[a].edges || a.localeCompare(b)),
          (key) => latest[key].module);
      return rankedLines(all, counts(field), (key) => latest[key]?.label ?? key, counts(ranked), coloursOf);
    };
  }

  // Cycle breakers: a colour per package or project, a dash per kind. An older day only has the breakers of all imports.
  const BREAKERS = [
    ["runtime", "runtime_cycle_breakers", []],
    ["type-only", "type_only_cycle_breakers", [6, 3]],
    ["all imports", "cycle_breakers", [2, 2]],
  ];

  const breakerLines = (all) =>
    BREAKERS.flatMap(([kind, field, dash]) =>
      graphLines(field, "cycle_breakers")(all).map((line) =>
        ({ ...line, label: `${line.label} ${kind}`, group: line.label, dash })));

  // The largest value of a count over every package and project of the bucket's last day.
  const graphMax = (field) => (bucket) => {
    const found = Object.values(get(last(bucket), "dependencies") || {})
      .map((counts) => counts[field])
      .filter((value) => value != null);
    return found.length ? Math.max(...found) : null;
  };

  // Cognitive complexity: a colour for Python and each of the largest TypeScript projects (by their functions when last
  // measured, so a failed last day drops none), a dash per figure. Of the other projects only the max combines exactly.
  function cognitiveLines(all) {
    const pick = (bucket) => get(last(bucket), "structure.cognitive") || {};
    const newest = {};
    for (const day of all) {
      for (const [key, found] of Object.entries(get(day, "structure.cognitive") || {})) if (found) newest[key] = found;
    }
    const projects = Object.keys(newest)
      .filter((key) => key !== "python")
      .sort((a, b) => newest[b].functions - newest[a].functions || a.localeCompare(b));
    const own = [...(newest.python ? ["python"] : []), ...projects].slice(0, OWN_LINES);
    const colours = moduleColours(all, own, (key) => (key === "python" ? null : key.slice("typescript:".length)));
    const lines = own.flatMap((key) =>
      FIGURES.map(([figure, dash]) => {
        const colour = colours[key];
        const group = newest[key].label;
        return { label: `${group} ${figure}`, group, colour, dash, value: (bucket) => pick(bucket)[key]?.[figure] ?? null };
      }));
    const rest = projects.filter((key) => !own.includes(key));
    if (rest.length) {
      const group = "other TypeScript projects";
      const value = (bucket) => {
        const day = pick(bucket);
        const found = rest.filter((key) => key in day).map((key) => day[key]);
        return found.length && found.every(Boolean) ? Math.max(...found.map((counts) => counts.max)) : null;
      };
      lines.push({ label: `${group} max`, group, neutral: true, dash: [], value });
    }
    return lines;
  }

  function distribution(path) {
    return (all) =>
      bucketLabels(all, path).map((label, index) => ({
        label,
        value: (bucket) => get(last(bucket), path)?.[label] ?? null,
        ramp: index + 1,
      }));
  }

  // A share (%) of the lines a bucket's days added that met one fate within a window: summed over its days, so a
  // week weighs each day by what it added. None when no day of the bucket has the window matured.
  const fateShare = (window, fate) => (bucket) => {
    const found = bucket.days.map((day) => get(day, `rework.${window}`)).filter((value) => value != null);
    const added = found.reduce((total, value) => total + value.added, 0);
    if (!found.length || !added) return null;
    return Math.round((1000 * found.reduce((total, value) => total + value[fate], 0)) / added) / 10;
  };

  const fateLines = (window) => () => [
    { label: "survived", value: fateShare(window, "survived"), colour: BLUE },
    { label: "moved", value: fateShare(window, "moved"), neutral: true },
    { label: "reworked", value: fateShare(window, "reworked"), colour: RED },
  ];

  // What each metric means, in plain words, for a reader who does not know it: shown by the ? beside the chart's title.
  const HELP = {
    "Lines of code":
      "How much code there is, by purpose. App is what ships, test is what checks it, docs is markdown. "
      + "Generated files, such as lockfiles and migrations, are left out.",
    "Test ratio":
      "How much test code there is for each line of app code: 0.5 means one line of test for two lines of app. "
      + "It measures quantity only, not how much of the app the tests cover.",
    "Code per module":
      "Where the code lives. A module is a folder with its own manifest, such as pyproject.toml or "
      + "package.json; (root) holds what is in none of them.",
    "Markdown lines":
      "All the prose in the repository: READMEs, docs, plans, agent instructions. Growing much faster than the "
      + "code can mean documents nobody reads or prunes.",
    "Comment share":
      "Of the lines holding code or comments, how many are comments. A steady climb can mean comments that "
      + "repeat what the code already says.",
    "Agent instruction files":
      "The size of the files AI coding agents read as instructions. A token is a piece of a word, about 4 "
      + "characters here. Agents load these files into their limited context, so large ones leave less room for "
      + "the task.",
    "Duplication":
      "Code that appears more than once, nearly word for word. Each copy has to be found and changed when the "
      + "others are.",
    "Churn":
      "How much the code moved: every line added and every line removed by the commits, in all files, lockfiles "
      + "and generated ones included. An edited line counts as one removed and one added. Much removed beside "
      + "much added means rewriting; mostly added means growth.",
    "Net growth":
      "Lines added minus lines removed, so how much bigger the repository got. Below zero, more was deleted "
      + "than written.",
    "Suppressions":
      "Comments telling a linter or type checker to ignore a problem instead of fixing it. Each one hides a "
      + "warning, so a rise faster than the code's means more is being waved through.",
    "Cyclomatic complexity":
      "How many separate paths run through a function: 1, plus 1 for each if, loop, case or similar branch. It "
      + "is about how many tests it takes to try every path. Max is the worst function, p95 is the value 95% of "
      + "functions are at or below, avg is the average.",
    "Cognitive complexity":
      "How hard a function is for a person to follow. Like cyclomatic complexity it counts branches and loops, "
      + "but each costs more the deeper it is nested, so a flat list of cases scores low and an if inside a loop "
      + "inside an if scores high. Max is the worst function, p95 is the value 95% of functions are at or below, "
      + "avg is the average.",
    "Function length":
      "How many lines functions take. Long ones tend to do several things at once. Max is the longest function, "
      + "p95 is the length 95% of functions are at or below, avg is the average.",
    "Function length distribution":
      "How many functions fall in each length range. The whole bar is the number of functions; watch whether "
      + "the long ranges grow faster than the short ones.",
    "File size distribution":
      "How many files fall in each size range. The whole bar is the number of files; watch whether the large "
      + "ranges grow faster than the small ones.",
    "Modules":
      "How many separate parts the repository is split into. A module is a folder with its own manifest, such "
      + "as pyproject.toml or package.json.",
    "Module size spread":
      "How evenly the code is shared between modules. The median is the middle module: half are larger, half "
      + "smaller. A largest line pulling away from the median means one module is absorbing most of the growth.",
    "Rework rate":
      "Of the lines written in a week, how many were changed or deleted within the next 14 or 30 days. High "
      + "rework means code did not last: a wrong first try, or fast iteration. Lines only moved to another file "
      + "do not count. The latest weeks are empty until enough days have passed.",
    "Fate at 14 days":
      "What became of a week's new lines 14 days after they were written. Survived: still there, unchanged. "
      + "Moved: same line, now in another file. Reworked: changed or deleted. The latest weeks are empty until 14 "
      + "days have passed.",
    "Fate at 30 days":
      "What became of a week's new lines 30 days after they were written. Survived: still there, unchanged. "
      + "Moved: same line, now in another file. Reworked: changed or deleted. The latest weeks are empty until 30 "
      + "days have passed.",
    "Import edges":
      "How connected the code is: each pair of modules where one imports the other counts once. Here a module "
      + "is a single source file. Edges growing faster than the files mean the parts depend on each other more "
      + "and more.",
    "Cycle breakers":
      "A cycle is a loop of imports: A needs B, and B needs A, directly or through others, so none can be "
      + "understood, tested or changed alone. Cycle breakers are a small set of imports that, once removed, leave "
      + "no loop: the more there are, the more tangled the code. Type-only loops exist for the type checker and "
      + "disappear when the program runs.",
    "Fan-in and fan-out":
      "Fan-in is how many modules import a given one; fan-out is how many it imports. The chart follows the "
      + "highest of each. High fan-in: a change there can affect many others. High fan-out: that module depends "
      + "on many others and can break when they change.",
  };

  // Every chart: its section, title, a note on what it measures, its form, and its lines (`series(allDays)`).
  // A line may set its `colour` (an index, else its position) and that of its values `below` zero, be
  // `neutral` (grey: neither good nor bad, or the rest), and set its `dash` and its `group` (one legend entry for it).
  // `log`: the scale control applies; `stacked`: bars stacked; `weekly`: always by week, whatever the resolution;
  // `max`: where the y axis ends, else fitted to the values.
  const CHARTS = [
    { section: "growth", title: "Lines of code", note: "Code lines (no blank or comment lines) per category", log: true,
      series: () => [
        { label: "app", value: level("growth.app") },
        { label: "test", value: level("growth.test") },
        { label: "docs", value: level("growth.docs") },
      ] },
    { section: "growth", title: "Test ratio", note: "Test code lines per app code line",
      series: () => [{ label: "test / app", value: level("growth.test_ratio") }] },
    { section: "growth", title: "Code per module", note: "Code lines of each module, the largest seven apart", log: true,
      series: moduleLines },
    { section: "slop", title: "Markdown lines", note: "Lines of every markdown file", log: true,
      series: () => [{ label: "markdown lines", value: level("slop.markdown_lines") }] },
    { section: "slop", title: "Comment share", note: "Comment lines, % of the app and test code and comment lines",
      series: () => [{ label: "comment %", value: level("slop.comment_share") }] },
    { section: "slop", title: "Agent instruction files", note: "AGENTS.md and CLAUDE.md, estimated tokens (bytes / 4)",
      log: true, series: () => [{ label: "tokens", value: level("slop.agent_tokens") }] },
    { section: "slop", title: "Duplication", note: "Duplicated lines, % of the app and test code (jscpd)",
      series: () => [{ label: "duplicated %", value: level("slop.duplication") }] },
    { section: "slop", title: "Churn", note: "Lines added and removed, summed per day or week", type: "bar",
      stacked: true, series: () => [
        { label: "added", value: sum("slop.added"), colour: BLUE },
        { label: "removed", value: sum("slop.removed"), colour: RED },
      ] },
    { section: "slop", title: "Net growth", note: "Lines added minus removed, summed per day or week", type: "bar",
      series: () => [{ label: "net lines", value: sum("slop.net"), colour: BLUE, below: RED }] },
    { section: "slop", title: "Suppressions",
      note: "Python, TypeScript and JavaScript comments silencing a linter or the type checker",
      log: true, series: () => [
        { label: "noqa", value: level("slop.suppressions.noqa") },
        { label: "type: ignore", value: level("slop.suppressions.type_ignore") },
        { label: "ty: ignore", value: level("slop.suppressions.ty_ignore") },
        { label: "eslint-disable", value: level("slop.suppressions.eslint_disable") },
        { label: "@ts-ignore", value: level("slop.suppressions.ts_ignore") },
        { label: "@ts-expect-error", value: level("slop.suppressions.ts_expect_error") },
        { label: "@ts-nocheck", value: level("slop.suppressions.ts_nocheck") },
      ] },
    { section: "structure", title: "Cyclomatic complexity", note: "Per function (lizard), app and test code", log: true,
      series: () => summaryLines("structure.cyclomatic") },
    { section: "structure", title: "Cognitive complexity", log: true,
      note: "Per function (complexipy, eslint-plugin-sonarjs): solid max, dashed p95, dotted avg",
      series: cognitiveLines },
    { section: "structure", title: "Function length", note: "Lines per function (lizard)", log: true,
      series: () => summaryLines("structure.length") },
    { section: "structure", title: "Function length distribution", note: "Functions per length bucket, in lines",
      type: "bar", stacked: true, series: distribution("structure.length_distribution") },
    { section: "structure", title: "File size distribution", note: "App and test files per size bucket, in code lines",
      type: "bar", stacked: true, series: distribution("structure.file_size_distribution") },
    { section: "structure", title: "Modules", note: "Modules detected (manifest folders and tare.yaml's)",
      series: () => [{ label: "modules", value: (bucket) => moduleSizes(bucket).length || null }] },
    { section: "structure", title: "Module size spread", note: "Code lines of the largest, median and smallest module",
      log: true, series: () => [
        { label: "largest", value: spread((sizes) => Math.max(...sizes)), colour: BLUE },
        { label: "median", value: spread(median), colour: BLUE, dash: [6, 3] },
        { label: "smallest", value: spread((sizes) => Math.min(...sizes)), colour: BLUE, dash: [2, 2] },
      ] },
    { section: "rework", title: "Rework rate", note: "Lines added in a week then changed or deleted, % of them",
      weekly: true, series: () => [
        { label: "within 14 days", value: fateShare(14, "reworked"), colour: RED },
        { label: "within 30 days", value: fateShare(30, "reworked"), colour: RED, dash: [6, 3] },
      ] },
    { section: "rework", title: "Fate at 14 days", note: "Lines added in a week, % survived, moved or reworked",
      type: "bar", stacked: true, weekly: true, max: 100, series: fateLines(14) },
    { section: "rework", title: "Fate at 30 days", note: "Lines added in a week, % survived, moved or reworked",
      type: "bar", stacked: true, weekly: true, max: 100, series: fateLines(30) },
    { section: "dependencies", title: "Import edges", note: "Imports between the modules of each package or project",
      log: true, series: graphLines("edges") },
    { section: "dependencies", title: "Cycle breakers",
      note: "Imports whose removal would leave no cycle: solid in the loops there at run time, dashed in those only "
        + "type imports close, dotted over all imports",
      series: breakerLines },
    { section: "dependencies", title: "Fan-in and fan-out",
      note: "Most modules importing one module, and most modules one module imports", series: () => [
        { label: "max fan-in", value: graphMax("fan_in") },
        { label: "max fan-out", value: graphMax("fan_out") },
      ] },
  ];

  return { CHARTS, HELP, buckets, get };
})();
