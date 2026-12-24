"use strict";
// The game report window: step-through replay, move table, advice and PDF download.

const report = { key: "", game: null, data: null, analysis: [], at: 0, run: 0, timer: null };

const element = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};

const clock = (t) => (t ? new Date(t.at).toLocaleTimeString() : "—");

function took(t) {
  if (!t) return "—";
  const seconds = t.spent / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
}

function cost(loss) {
  if (loss >= 1000) return " (decisive)";
  return loss > 15 ? ` (lost ${(loss / 100).toFixed(2)} pawns)` : "";
}

const moveNumber = (p) => `${p.number}${p.side === "White" ? "." : "…"}`;

async function openReport() {
  if (!game.moves.length) return;
  const dialog = $("report-dialog");
  const run = ++report.run;
  const snapshot = JSON.parse(JSON.stringify(request()));
  const key = JSON.stringify([snapshot.variant, snapshot.fen, snapshot.moves, snapshot.times]);
  if (key !== report.key) Object.assign(report, { key, data: null, analysis: [] });
  report.game = snapshot;
  report.at = 0;
  $("r-progress").textContent = "Loading the game…";
  $("r-download").disabled = true;
  for (const id of ["r-summary", "r-tips", "r-moves", "r-board", "r-detail", "r-meta"]) $(id).replaceChildren();
  dialog.showModal();
  coachRender(); // hides live suggestions while the report is open

  try {
    if (!report.data) report.data = await api("/api/replay", snapshot);
    if (run !== report.run) return;
    showMeta();
    buildTable();
    step(0);
    for (let i = 0; i < snapshot.moves.length; i++) {
      if (!report.analysis[i]) {
        $("r-progress").textContent = `Analysing move ${i + 1} of ${snapshot.moves.length}…`;
        const result = await api("/api/analyse-move", { ...snapshot, index: i });
        if (run !== report.run) return;
        report.analysis[i] = result;
      }
      fillRow(i);
      if (report.at === i + 1) showDetail();
    }
    const { sides } = await api("/api/report", { ...snapshot, analysis: report.analysis });
    if (run !== report.run) return;
    showSummary(sides);
    $("r-progress").textContent = "Analysis complete.";
    $("r-download").disabled = false;
  } catch (error) {
    if (run === report.run) $("r-progress").textContent = error.message + " Close and reopen to retry.";
  }
}

function showMeta() {
  const { data, game: played } = report;
  const times = (played.times || []).filter(Boolean);
  const players = played.human === "both" ? "Two players / analysis board"
    : `You (${played.human}) against the engine, level ${played.level}`;
  const when = times.length ? new Date(times[0].at).toLocaleString() : "no timestamps (loaded or imported game)";
  $("r-meta").textContent = `${players} · ${when} · Result: ${data.result} (${data.reason})`;
}

function buildTable() {
  const table = $("r-moves");
  const head = table.createTHead().insertRow();
  for (const title of ["Move", "Side", "Played", "From → to", "Clock", "Took", "Verdict", "Better"]) {
    head.append(element("th", title));
  }
  const body = table.createTBody();
  report.data.plies.forEach((p, i) => {
    const t = (report.game.times || [])[i];
    const row = body.insertRow();
    for (const value of [moveNumber(p), p.side, p.san, `${p.from} → ${p.to}`, clock(t), took(t), "…", ""]) {
      row.insertCell().textContent = value;
    }
    row.tabIndex = 0;
    row.onclick = () => { stopReplay(); step(i + 1); };
    row.onkeydown = (e) => { if (e.key === "Enter") row.onclick(); };
  });
}

function fillRow(i) {
  const a = report.analysis[i];
  const row = $("r-moves").tBodies[0].rows[i];
  row.cells[6].textContent = a.label;
  row.cells[6].className = a.label;
  row.cells[7].textContent = a.label === "best" ? "—" : a.best;
}

function showSummary(sides) {
  const table = $("r-summary");
  table.replaceChildren();
  const head = table.insertRow();
  for (const title of ["", "Moves", "Best", "Good", "Inaccuracy", "Mistake", "Blunder", "Avg loss", "Time"]) {
    head.append(element("th", title));
  }
  const tips = [];
  for (const side of ["White", "Black"]) {
    const s = sides[side];
    const time = s.seconds === null ? "—" : `${Math.floor(s.seconds / 60)}m ${s.seconds % 60}s`;
    const row = table.insertRow();
    for (const value of [side, s.moves, s.best, s.good, s.inaccuracy, s.mistake, s.blunder,
      s.average_loss.toFixed(2), time]) row.insertCell().textContent = value;
    for (const tip of s.tips) tips.push(element("li", `${side}: ${tip}`));
  }
  $("r-tips").replaceChildren(...(tips.length ? tips : [element("li", "No clear pattern of mistakes. Well played.")]));
}

/* ---------- replay ---------- */

function step(to) {
  if (!report.data) return;
  report.at = Math.max(0, Math.min(report.data.plies.length, to));
  drawPosition();
  showDetail();
  [...$("r-moves").tBodies[0].rows].forEach((row, i) => row.classList.toggle("current", i === report.at - 1));
}

function drawPosition() {
  const { positions, plies, width } = report.data;
  const pieces = parsePlacement(positions[report.at]);
  const last = plies[report.at - 1];
  const board = $("r-board");
  board.classList.toggle("narrow", width === 4);
  board.replaceChildren();
  for (let rank = 8; rank >= 1; rank--) {
    for (let f = 0; f < width; f++) {
      const name = FILES[f] + rank;
      const cell = element("div", undefined, "sq");
      if ((f + rank) % 2 === 1) cell.classList.add("dark");
      if (last && (last.from === name || last.to === name)) cell.classList.add("last");
      const piece = pieces[name];
      if (piece) {
        cell.append(element("span", GLYPH[piece.toLowerCase()],
          "piece " + (piece === piece.toUpperCase() ? "w" : "b")));
      }
      board.append(cell);
    }
  }
}

function showDetail() {
  const box = $("r-detail");
  if (!report.at) {
    box.replaceChildren(element("h3", "Starting position"),
      element("p", "Press Play, or use Next to see every move in order.", "muted"));
    return;
  }
  const i = report.at - 1;
  const p = report.data.plies[i];
  const t = (report.game.times || [])[i];
  const a = report.analysis[i];
  box.replaceChildren(
    element("h3", `${moveNumber(p)} ${p.san} — ${p.side}`),
    element("p", `${p.piece} from ${p.from} to ${p.to} · played at ${clock(t)} · took ${took(t)}`, "muted"));
  if (!a) {
    box.append(element("p", "Still being analysed…", "muted"));
    return;
  }
  box.append(element("p", `Verdict: ${a.label}` + cost(a.loss), a.label),
    element("p", a.advice));
  if (a.alternatives.length) {
    box.append(element("h3", "Better moves"));
    for (const alt of a.alternatives) {
      const score = (alt.score > 0 ? "+" : "") + (alt.score / 100).toFixed(2);
      box.append(element("p", `${alt.san} (${score}) — ${alt.line.join(" ")}`));
    }
  }
}

function stopReplay() {
  clearInterval(report.timer);
  report.timer = null;
  $("r-play").textContent = "Play";
}

function toggleReplay() {
  if (report.timer) return stopReplay();
  if (!report.data) return;
  if (report.at === report.data.plies.length) step(0);
  $("r-play").textContent = "Pause";
  report.timer = setInterval(() => {
    step(report.at + 1);
    if (report.at === report.data.plies.length) stopReplay();
  }, 1200);
}

/* ---------- download ---------- */

async function downloadPdf() {
  $("r-download").disabled = true;
  try {
    const response = await fetch("/api/report.pdf", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...report.game, analysis: report.analysis, tz: new Date().getTimezoneOffset() }),
    });
    if (!response.ok) throw new Error("The PDF could not be created.");
    const url = URL.createObjectURL(await response.blob());
    const link = element("a");
    link.href = url;
    link.download = `chessai-report-${new Date().toISOString().slice(0, 10)}.pdf`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (error) {
    $("r-progress").textContent = error.message;
  } finally {
    $("r-download").disabled = false;
  }
}

$("report").onclick = openReport;
$("report-end").onclick = openReport;
$("r-download").onclick = downloadPdf;
$("r-close").onclick = () => $("report-dialog").close();
$("report-dialog").onclose = () => {
  report.run++; // stops an analysis in progress
  stopReplay();
  $("r-board").replaceChildren();
  attempts.clear();
  coachRender();
};
$("r-first").onclick = () => { stopReplay(); step(0); };
$("r-prev").onclick = () => { stopReplay(); step(report.at - 1); };
$("r-next").onclick = () => { stopReplay(); step(report.at + 1); };
$("r-last").onclick = () => { stopReplay(); step(Infinity); };
$("r-play").onclick = toggleReplay;
$("report-dialog").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft") { stopReplay(); step(report.at - 1); e.preventDefault(); }
  if (e.key === "ArrowRight") { stopReplay(); step(report.at + 1); e.preventDefault(); }
});
