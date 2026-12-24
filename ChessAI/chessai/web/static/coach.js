"use strict";
// Move timestamps, and suggestions for the player whose turn it is.
// Loaded before app.js; uses its globals only when called.

let turnStarted = Date.now();
let positionKey = "";
let pendingAdvice = "";
const adviceFor = new Map(); // "all" or a square -> server reply, current position only
const attempts = new Map();

function stampMove() {
  const times = (game.times || []).slice(0, game.moves.length - 1);
  while (times.length < game.moves.length - 1) times.push(null);
  times.push({ at: Date.now(), spent: Date.now() - turnStarted });
  game.times = times;
}

function maySuggest() {
  return document.getElementById("suggest-on").checked && !document.getElementById("report-dialog").open &&
    !view && !state.over && !busy && (game.human === "both" || state.turn === game.human);
}

// Called at the end of every render().
function coachRender() {
  if (!state) return;
  const key = JSON.stringify([game.variant, game.fen, game.moves]);
  if (key !== positionKey) {
    positionKey = key;
    turnStarted = Date.now();
    adviceFor.clear();
    attempts.clear();
  }
  document.getElementById("report").disabled = !game.moves.length;
  document.getElementById("report-end").hidden = !(state.over && !view && game.moves.length);
  paintSuggestions();
}

function mark(square, style) {
  const cell = document.querySelector(`#board [data-square="${square}"]`);
  if (cell) cell.classList.add(style);
}

function describe(move) {
  const names = { best: "strongest", good: "good", inaccuracy: "weak", mistake: "mistake", blunder: "bad mistake" };
  const cost = move.loss >= 1000 ? ", very costly" : move.loss > 15 ? `, costs ${(move.loss / 100).toFixed(1)}` : "";
  return `${move.san} (${names[move.label]}${cost})`;
}

function paintSuggestions() {
  const panel = document.getElementById("suggest");
  for (const cell of document.querySelectorAll("#board .sq")) {
    cell.classList.remove("sug-from", "sug-best", "sug-fair", "sug-weak");
  }
  panel.replaceChildren();
  if (!maySuggest()) return;

  const id = selected || "all";
  const found = adviceFor.get(id);
  if (!found) {
    panel.textContent = selected ? `Finding the best moves for ${selected}…` : "Finding stronger moves…";
    requestAdvice(id);
    return;
  }
  if (!found.moves.length) return;

  const line = document.createElement("div");
  const title = document.createElement("b");
  title.textContent = selected ? `Best for your ${found.piece} on ${selected}: ` : "Stronger moves for you: ";
  line.append(title, found.moves.map((m, i) => `${i + 1}. ${describe(m)}`).join("   "));
  panel.append(line);

  if (selected) {
    // Weakest first, so a square reached twice (promotion) keeps its best colour.
    for (const move of [...found.moves].reverse()) {
      const style = move.label === "best" || move.label === "good" ? "sug-best"
        : move.label === "inaccuracy" ? "sug-fair" : "sug-weak";
      mark(move.uci.slice(2, 4), style);
    }
    if (found.moves[0].loss > 50 && found.best) {
      const note = document.createElement("div");
      note.textContent = `Another piece is stronger here: ${found.best.san}.`;
      panel.append(note);
    }
  } else {
    mark(found.moves[0].uci.slice(0, 2), "sug-from");
    mark(found.moves[0].uci.slice(2, 4), "sug-best");
  }
}

async function requestAdvice(id) {
  const key = positionKey;
  if (pendingAdvice === key + id) return;
  const tries = attempts.get(id) || 0;
  const panel = document.getElementById("suggest");
  if (tries >= 3) {
    panel.textContent = "Suggestions are not available for this move.";
    return;
  }
  attempts.set(id, tries + 1);
  pendingAdvice = key + id;
  let reply = null;
  try {
    reply = await api("/api/suggest", request(id === "all" ? {} : { square: id }));
  } catch (error) {
    if (key === positionKey) panel.textContent = "Suggestions are not available right now.";
    return; // suggestions are optional: the game carries on
  } finally {
    if (pendingAdvice === key + id) pendingAdvice = "";
  }
  if (key !== positionKey) return;
  if (!reply.cancelled) adviceFor.set(id, reply);
  paintSuggestions();
}

(function wireSuggestions() {
  const box = document.getElementById("suggest-on");
  try { box.checked = localStorage.getItem("chessai-suggest") !== "off"; } catch (e) { /* storage unavailable */ }
  box.onchange = () => {
    try { localStorage.setItem("chessai-suggest", box.checked ? "on" : "off"); } catch (e) { /* ignore */ }
    attempts.clear();
    if (state) paintSuggestions();
  };
})();
