"use strict";

const $ = (id) => document.getElementById(id);
// U+FE0E forces text (not emoji) rendering of the pawn.
const GLYPH = { k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟\uFE0E" };
const FILES = "abcdefgh";

let game = { variant: "standard", fen: null, moves: [], human: "white", level: 3, saved: false };
let state = null;      // server state of the latest position
let view = null;       // earlier position being browsed, or null
let selected = null;
let flipped = false;
let busy = false;
let browseCount = 0;
let generation = 0;    // bumps on new game/undo so late replies are ignored
let labels = [];       // review label per move
let hintMove = null;

async function api(path, payload, method) {
  const options = payload
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }
    : { method: method || "GET" };
  const response = await fetch(path, options);
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({ error: "Bad server response" }));
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

const request = (extra) => ({ variant: game.variant, fen: game.fen, moves: game.moves,
  times: game.times, level: game.level, human: game.human, ...extra });

function setStatus(text) { $("status").textContent = text; }

function fail(error) {
  busy = false;
  setStatus(error instanceof TypeError ? "Cannot reach the server. Is it still running?" : error.message);
  updateButtons();
}

function remember() {
  try { localStorage.setItem("chessai-game", JSON.stringify(game)); } catch (e) { /* storage unavailable */ }
}

/* ---------- game flow ---------- */

async function begin(next, keepOrientation = false) {
  const mine = ++generation;
  $("form-error").textContent = "";
  busy = true;
  try {
    const fresh = await api("/api/state", { variant: next.variant, fen: next.fen, moves: next.moves });
    if (mine !== generation) return;
    game = next;
    state = fresh;
    view = selected = hintMove = null;
    labels = [];
    busy = false;
    if (!keepOrientation) flipped = game.human === "black";
    $("variant").value = game.variant; // the selectors always describe the game on screen
    $("human").value = game.human;
    $("level").value = String(game.level);
    $("promo").hidden = true;
    $("lines").replaceChildren();
    $("terms").replaceChildren();
    $("summary").textContent = "";
    $("graph").replaceChildren();
    showScore(0, null);
    $("info").textContent = "Make a move to see the engine think.";
    remember();
    render();
    engineTurn();
  } catch (error) {
    if (mine !== generation) return;
    busy = false;
    $("form-error").textContent = error.message;
    if (state) { render(); engineTurn(); } // carry on with the game that was in progress
    else setStatus(error.message);
  }
}

function enginesTurnNow() {
  return state && !state.over && game.human !== "both" && state.turn !== game.human;
}

async function engineTurn() {
  if (!enginesTurnNow() || busy) return;
  const mine = generation;
  busy = true;
  render();
  setStatus("Engine is thinking…");
  try {
    const next = await api("/api/move", request());
    if (mine !== generation) return;
    state = next;
    game.moves = next.moves;
    stampMove();
    busy = false;
    showEngine(next.engine);
    remember();
    render();
    autosave();
  } catch (error) { if (mine === generation) fail(error); }
}

async function play(uci) {
  if (busy || view) return;
  const mine = generation;
  busy = true;
  selected = hintMove = null;
  $("promo").hidden = true;
  $("lines").replaceChildren();
  try {
    const moves = [...game.moves, uci];
    const next = await api("/api/state", request({ moves }));
    if (mine !== generation) return;
    state = next;
    game.moves = moves;
    stampMove();
    busy = false;
    remember();
    render();
    autosave();
    engineTurn();
  } catch (error) { if (mine === generation) fail(error); }
}

async function autosave() {
  if (!state.over || game.saved || game.human === "both") return;
  game.saved = true;
  remember();
  await saveGame();
}

async function saveGame() {
  try {
    await api("/api/games", request());
    await loadGames();
  } catch (error) { fail(error); }
}

function undo() {
  if (!game.moves.length) return;
  let keep = game.moves.length - 1;
  if (game.human !== "both") {
    // Go back to the latest earlier position where it is the human's turn.
    const humanParity = state.turn === game.human ? keep + 1 : keep;
    while (keep > 0 && keep % 2 !== humanParity % 2) keep--;
  }
  begin({ ...game, moves: game.moves.slice(0, keep), times: (game.times || []).slice(0, keep), saved: false }, true);
}

/* ---------- rendering ---------- */

function parsePlacement(fen) {
  const pieces = {};
  fen.split(" ")[0].split("/").forEach((row, i) => {
    let file = 0;
    for (const ch of row) {
      if (/\d/.test(ch)) file += Number(ch);
      else pieces[FILES[file++] + (8 - i)] = ch;
    }
  });
  return pieces;
}

function render() {
  const shown = view || state;
  const pieces = parsePlacement(shown.fen);
  const board = $("board");
  board.replaceChildren();
  board.classList.toggle("narrow", shown.width === 4);
  const last = shown.moves[shown.moves.length - 1];
  const targets = selected ? shown.legal.filter((m) => m.startsWith(selected)).map((m) => m.slice(2, 4)) : [];
  const ranks = flipped ? [1, 2, 3, 4, 5, 6, 7, 8] : [8, 7, 6, 5, 4, 3, 2, 1];
  const files = [...FILES.slice(0, shown.width)];
  if (flipped) files.reverse();

  for (const rank of ranks) {
    for (const file of files) {
      const name = file + rank;
      const piece = pieces[name];
      const cell = document.createElement("button");
      cell.className = "sq";
      cell.dataset.square = name;
      cell.setAttribute("aria-label", name + (piece ? " " + piece : ""));
      if ((FILES.indexOf(file) + rank) % 2 === 1) cell.classList.add("dark");
      if (last && (last.slice(0, 2) === name || last.slice(2, 4) === name)) cell.classList.add("last");
      if (selected === name) cell.classList.add("selected");
      if (hintMove && (hintMove.slice(0, 2) === name || hintMove.slice(2, 4) === name)) cell.classList.add("hint");
      if (targets.includes(name)) cell.classList.add("target");
      if (piece) {
        cell.classList.add("occupied");
        const colour = piece === piece.toUpperCase() ? "w" : "b";
        const span = document.createElement("span");
        span.className = "piece " + colour;
        span.textContent = GLYPH[piece.toLowerCase()];
        cell.append(span);
        cell.draggable = true;
        if (shown.check && piece.toLowerCase() === "k" && (colour === "w") === (shown.turn === "white")) {
          cell.classList.add("check");
        }
      }
      if (file === files[0]) coordinate(cell, "rank", rank);
      if (rank === ranks[7]) coordinate(cell, "file", file);
      cell.addEventListener("click", () => clickSquare(name));
      cell.addEventListener("dragstart", (e) => {
        e.dataTransfer.setData("text/plain", name);
        if (canMove() && shown.legal.some((m) => m.startsWith(name))) {
          selected = name;
          // Mark targets without re-rendering, which would cancel the drag.
          for (const m of shown.legal.filter((x) => x.startsWith(name))) {
            board.querySelector(`[data-square="${m.slice(2, 4)}"]`).classList.add("target");
          }
          coachRender(); // suggestions for the piece being dragged
        }
      });
      cell.addEventListener("dragend", (e) => { if (e.dataTransfer.dropEffect === "none") render(); });
      cell.addEventListener("dragover", (e) => e.preventDefault());
      cell.addEventListener("drop", (e) => { e.preventDefault(); tryMove(e.dataTransfer.getData("text/plain"), name); });
      board.append(cell);
    }
  }
  $("evalbar").classList.toggle("flipped", flipped);
  $("fen-out").textContent = shown.fen;
  renderMoves();
  updateStatus();
  updateButtons();
  coachRender();
}

function coordinate(cell, kind, text) {
  const tag = document.createElement("span");
  tag.className = "coord " + kind;
  tag.textContent = text;
  cell.append(tag);
}

function canMove() {
  return !busy && !view && !state.over && (game.human === "both" || state.turn === game.human);
}

function clickSquare(name) {
  if (!canMove()) return;
  if (selected && tryMove(selected, name)) return;
  selected = selected !== name && state.legal.some((m) => m.startsWith(name)) ? name : null;
  $("promo").hidden = true;
  render();
}

function tryMove(from, to) {
  if (!canMove()) return false;
  const options = state.legal.filter((m) => m.startsWith(from + to));
  if (!options.length) return false;
  if (options.length === 1) { play(options[0]); return true; }
  const box = $("promo");
  box.replaceChildren("Promote to: ");
  for (const move of options) {
    const button = document.createElement("button");
    button.textContent = GLYPH[move[4]];
    button.setAttribute("aria-label", "Promote to " + move[4]);
    button.onclick = () => play(move);
    box.append(button);
  }
  box.hidden = false;
  return true;
}

function updateStatus() {
  if (view) return setStatus(`Viewing move ${view.moves.length} of ${game.moves.length}. Click the last move to resume.`);
  if (state.over) {
    const who = state.result === "1-0" ? "White wins" : state.result === "0-1" ? "Black wins" : "Draw";
    return setStatus(`${who} by ${state.reason}.`);
  }
  if (busy) return;
  const side = state.turn === "white" ? "White" : "Black";
  setStatus(`${side} to move${state.check ? " (check)" : ""}`);
}

function updateButtons() {
  const none = !game.moves.length;
  $("undo").disabled = none;
  $("review").disabled = none || busy;
  $("save").disabled = none;
  $("copy").disabled = none;
  $("hint").disabled = !state || !canMove();
}

function renderMoves() {
  const list = $("moves");
  list.replaceChildren();
  const offset = state.san.length && (state.turn === "white") !== (state.san.length % 2 === 0) ? 1 : 0;
  state.san.forEach((san, i) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    const ply = i + offset;
    button.textContent = `${Math.floor(ply / 2) + 1}${ply % 2 ? "…" : "."} ${san}`;
    if (labels[i]) {
      button.className = labels[i].label;
      button.title = `${labels[i].label} (best was ${labels[i].best})`;
      if (labels[i].label === "blunder") button.textContent += " ??";
      else if (labels[i].label === "mistake") button.textContent += " ?";
      else if (labels[i].label === "inaccuracy") button.textContent += " ?!";
    }
    if (view && view.moves.length === i + 1) button.classList.add("current");
    button.onclick = () => browse(i + 1);
    item.append(button);
    list.append(item);
  });
  if (!view) list.scrollTop = list.scrollHeight;
}

async function browse(ply) {
  if (busy) return;
  const mine = generation;
  const latest = ++browseCount; // only the most recent click may win
  selected = hintMove = null;
  try {
    const next = ply === game.moves.length ? null : await api("/api/state", request({ moves: game.moves.slice(0, ply) }));
    if (mine !== generation || latest !== browseCount) return;
    view = next;
    if (view && labels[ply - 1]) showScore(labels[ply - 1].score, null);
    render();
    if (!view) engineTurn();
  } catch (error) { fail(error); }
}

/* ---------- engine panel ---------- */

function formatScore(score, mate) {
  if (mate !== null && mate !== undefined) return (mate > 0 ? "+M" : "-M") + Math.abs(mate);
  return (score > 0 ? "+" : "") + (score / 100).toFixed(2);
}

function showScore(score, mate) {
  $("score").textContent = formatScore(score, mate);
  const share = mate ? (mate > 0 ? 100 : 0) : 100 / (1 + Math.pow(10, -score / 400));
  $("evalfill").style.height = share + "%";
}

function showEngine(info) {
  if (info.book) { $("info").textContent = `Opening book move: ${info.pv[0]}`; return; }
  showScore(info.score, info.mate);
  $("info").textContent = `Depth ${info.depth} · ${info.nodes.toLocaleString()} positions · ` +
    `${info.seconds}s · ${info.nps.toLocaleString()} nps · line: ${info.pv.join(" ")}`;
  showTerms(info.terms);
}

function showTerms(terms) {
  const table = $("terms");
  table.replaceChildren();
  for (const [name, value] of Object.entries(terms)) {
    const row = table.insertRow();
    row.insertCell().textContent = name;
    row.insertCell().textContent = formatScore(value, null);
  }
}

async function hint() {
  if (!canMove()) return;
  const mine = generation;
  busy = true;
  updateButtons();
  setStatus("Analysing…");
  try {
    const { lines } = await api("/api/analyse", request());
    if (mine !== generation) return;
    busy = false;
    hintMove = lines[0].move;
    showScore(lines[0].score, lines[0].mate);
    showTerms(lines[0].terms);
    $("lines").replaceChildren(...lines.map((line, i) => {
      const div = document.createElement("div");
      div.textContent = `${i + 1}. [${formatScore(line.score, line.mate)}] ${line.pv.join(" ")}`;
      return div;
    }));
    render();
  } catch (error) { if (mine === generation) fail(error); }
}

async function review() {
  if (busy || !game.moves.length) return;
  const mine = generation;
  busy = true;
  view = selected = hintMove = null;
  labels = [];
  $("graph").replaceChildren();
  $("summary").textContent = "";
  render();
  try {
    for (let i = 0; i < game.moves.length; i++) {
      setStatus(`Reviewing move ${i + 1} of ${game.moves.length}…`);
      const result = await api("/api/review", request({ index: i }));
      if (mine !== generation) return;
      labels[i] = result;
      renderMoves();
    }
    const count = (kind) => labels.filter((l) => l.label === kind).length;
    $("summary").textContent = `Review: ${count("best")} best, ${count("good")} good, ` +
      `${count("inaccuracy")} inaccuracies, ${count("mistake")} mistakes, ${count("blunder")} blunders. ` +
      `Average loss per move (pawns): White ${averageLoss(true)}, Black ${averageLoss(false)}.`;
    drawGraph();
    showScore(labels[labels.length - 1].score, null);
    $("info").textContent = "Review complete. Click a move or a point on the graph.";
    busy = false;
    render();
    engineTurn();
  } catch (error) { if (mine === generation) fail(error); }
}

function averageLoss(white) {
  // state.turn and the move count together tell who moved first.
  const blackStarted = (state.turn === "white") !== (game.moves.length % 2 === 0) ? 1 : 0;
  const losses = labels.filter((_, i) => ((i + blackStarted) % 2 === 0) === white).map((l) => l.loss);
  if (!losses.length) return "-";
  return (losses.reduce((a, b) => a + b, 0) / losses.length / 100).toFixed(2);
}

function svg(tag, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

// Evaluation over the game: above the line favours White. Click a point to view it.
function drawGraph() {
  const x = (i) => 6 + (labels.length < 2 ? 0 : (i * 236) / (labels.length - 1));
  const y = (score) => 45 - Math.max(-800, Math.min(800, score)) / 20;
  const chart = svg("svg", { viewBox: "0 0 248 90", role: "img", "aria-label": "Evaluation graph" });
  chart.append(svg("line", { class: "axis", x1: 0, y1: 45, x2: 248, y2: 45 }));
  chart.append(svg("polyline", { class: "curve", points: labels.map((l, i) => `${x(i)},${y(l.score)}`).join(" ") }));
  labels.forEach((label, i) => {
    const bad = ["inaccuracy", "mistake", "blunder"].includes(label.label);
    const dot = svg("circle", { cx: x(i), cy: y(label.score), r: bad ? 3.5 : 2, class: label.label });
    const tip = svg("title", {});
    tip.textContent = `Move ${i + 1}: ${state.san[i]} (${label.label})`;
    dot.append(tip);
    dot.addEventListener("click", () => browse(i + 1));
    chart.append(dot);
  });
  $("graph").replaceChildren(chart);
}

async function importPgn() {
  $("form-error").textContent = "";
  try {
    const found = await api("/api/import", { pgn: $("pgn-in").value });
    await begin({ ...found, human: "both", level: game.level, saved: true });
  } catch (error) { $("form-error").textContent = error.message; }
}

/* ---------- saved games ---------- */

async function loadGames() {
  const { games, stats } = await api("/api/games");
  $("stats").textContent = stats.length
    ? stats.map((s) => `L${s.level}: ${s.wins}W ${s.losses}L ${s.draws}D`).join(" · ")
    : "Finished games are saved automatically.";
  $("games").replaceChildren(...games.map((g) => {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.textContent = `#${g.id} ${g.variant} L${g.level} ${g.result}`;
    open.title = `${g.played_at} UTC, ${g.reason}`;
    open.onclick = async () => {
      try {
        const saved = await api("/api/games/" + g.id);
        begin({ variant: saved.variant, fen: saved.start_fen, moves: saved.moves, times: saved.times,
          human: "both", level: saved.level, saved: true });
      } catch (error) { fail(error); }
    };
    const remove = document.createElement("button");
    remove.textContent = "✕";
    remove.setAttribute("aria-label", "Delete game " + g.id);
    remove.onclick = async () => {
      try { await api("/api/games/" + g.id, null, "DELETE"); await loadGames(); } catch (error) { fail(error); }
    };
    item.append(open, remove);
    return item;
  }));
}

/* ---------- wiring ---------- */

$("new").onclick = () => begin({
  variant: $("variant").value, human: $("human").value, level: Number($("level").value),
  fen: $("fen-in").value.trim() || null, moves: [], saved: false,
});
$("level").onchange = () => { game.level = Number($("level").value); remember(); };
$("import").onclick = importPgn;
$("undo").onclick = undo;
$("hint").onclick = hint;
$("review").onclick = review;
$("save").onclick = saveGame;
$("flip").onclick = () => { flipped = !flipped; if (state) render(); };
$("copy").onclick = async () => {
  try {
    const { pgn } = await api("/api/pgn", request());
    try {
      await navigator.clipboard.writeText(pgn);
      setStatus("PGN copied.");
    } catch (e) { window.prompt("Copy the PGN:", pgn); }
  } catch (error) { fail(error); }
};

(function start() {
  let restored = null;
  try { restored = JSON.parse(localStorage.getItem("chessai-game")); } catch (e) { /* ignore */ }
  const fallback = { ...game };
  begin(restored && Array.isArray(restored.moves) ? restored : fallback).then(() => { if (!state) begin(fallback); });
  loadGames().catch(fail);
})();
