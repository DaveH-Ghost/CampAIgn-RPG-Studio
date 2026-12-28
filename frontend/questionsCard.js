/**
 * Questions waiting on player characters (accept a surrender, finish off the
 * downed...). Players answer in the join client; this card on the GM's main
 * screen shows the same questions so the GM can answer for anyone, including
 * a player character with no join seat.
 */

let cardEl = null;
let showToast = () => {};
let onAnswered = async () => {};
let lastKey = "";

export function initQuestionsCard({ showToastFn, onAnsweredFn } = {}) {
  cardEl = document.getElementById("questions-card");
  if (showToastFn) showToast = showToastFn;
  if (onAnsweredFn) onAnswered = onAnsweredFn;
}

async function answer(question, option, buttons) {
  for (const b of buttons) b.disabled = true;
  try {
    const res = await fetch("/api/questions/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        agent_id: question.agent_id,
        plugin_id: question.plugin_id,
        question_id: question.id,
        option: option.id,
      }),
    });
    const body = await res.json();
    showToast(body.message || body.detail || "Answered.", !body.ok);
  } catch (error) {
    showToast(String(error.message || error), true);
  }
  lastKey = "";
  await onAnswered();
}

function render(questions) {
  cardEl.replaceChildren();
  for (const question of questions) {
    const row = document.createElement("div");
    row.className = "questions-card-row";
    const text = document.createElement("span");
    const who = document.createElement("strong");
    who.textContent = `${question.agent_name} decides: `;
    text.append(who, document.createTextNode(question.gm_text || question.text || ""));
    row.append(text);
    const buttons = [];
    for (const option of question.options || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "setup-banner-btn";
      btn.textContent = option.label || option.id;
      btn.title = `Answer for ${question.agent_name}`;
      btn.addEventListener("click", () => answer(question, option, buttons));
      buttons.push(btn);
      row.append(btn);
    }
    cardEl.append(row);
  }
  cardEl.hidden = questions.length === 0;
}

export async function syncQuestionsCard() {
  if (!cardEl) return;
  try {
    const res = await fetch("/api/questions");
    if (!res.ok) return;
    const questions = (await res.json()).questions || [];
    const key = JSON.stringify(questions);
    if (key === lastKey) return;
    lastKey = key;
    render(questions);
  } catch {
    // Server restarting: keep whatever is shown.
  }
}
