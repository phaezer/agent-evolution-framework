// Log text is untrusted, so everything is added as text. Nothing here builds HTML from strings.
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
};
const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const day = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const SHOWN = 60;

async function call(path, body) {
  const response = await fetch(path, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? "The server could not do that. Look at its terminal window.");
  return data;
}

function row(problem, sessions, link) {
  const hits = new Set(problem.tasks);
  const strip = el("span", { className: "strip" });
  strip.setAttribute("aria-hidden", "true");
  for (const session of sessions) strip.append(el("i", { className: hits.has(session.task_id) ? "hit" : "", title: `${session.host}, ${day(session.started_at)}` }));
  const node = el(link ? "a" : "div", { className: `row ${problem.recurring ? "again" : "once"}` },
    el("span", { className: "what", textContent: problem.title }), strip,
    el("span", { className: "count", textContent: many(problem.tasks.length, "session") }));
  if (link) {
    node.href = `#${link}`;
    node.addEventListener("click", () => { $(link).open = true; });
  }
  return node;
}

function trialText(trials) {
  const t = trials[0];
  if (!t) return "Not tested yet. You would be approving it on its text alone.";
  if (!t.intact) return "The stored result was altered. Do not rely on it.";
  const { result, before, after, not_counted: lost } = t.summary;
  const words = { better: "Better than today", worse: "Worse than today", "no difference": "No difference from today", unfinished: "The test did not finish" }[result];
  return `${words}. Passed ${after.passed} of ${many(after.runs, "run")} with it, ${before.passed} of ${before.runs} without this change.${lost ? ` ${many(lost, "run")} could not be counted.` : ""} Model: ${t.model}.`;
}

function facts(p) {
  const list = el("dl", { className: "facts" });
  const add = (name, value) => value && list.append(el("dt", { textContent: name }), el("dd", { textContent: value }));
  if (p.kind === "improvement") {
    add("What to do about it", p.solution);
    add("Likely cause, not proven", p.hypothesis);
    add("What you gain", p.benefit);
    add("Kind of problem", p.class[0].toUpperCase() + p.class.slice(1));
    add("Confidence", `${Math.round(p.confidence * 100)}%, from ${many(p.frequency, "separate session")}`);
  } else if (p.kind === "skill") {
    add("Why", p.reason);
    add("When the agent uses it", p.description);
    add("Needs", p.dependencies.join(", "));
    add("Version", `${p.skill_version}`);
    add("Test result", p.action === "deprecate" ? "" : trialText(p.trials));
  } else {
    add("Statement", p.statement);
    add("Reason", p.reason);
    add("Replaces", p.replaces);
    add("New settings", p.config && Object.entries(p.config).map(([k, v]) => `${k} = ${v}`).join(", "));
  }
  add("Written by", { agent: "The agent, in its own words", rules: "Fixed rules, no model", owner: "You", cli: "Someone at the command line" }[p.author]);
  add("Your decision", p.decided && `${p.status[0].toUpperCase() + p.status.slice(1)} on ${day(p.decided.at)}${p.decided.reason ? `. ${p.decided.reason}` : ""}`);
  return list;
}

function proof(p) {
  const box = el("div", { className: "proof" });
  if (p.kind === "skill") {
    if (p.difference) box.append(el("h4", { textContent: "What changes" }), el("figure", {}, el("pre", { textContent: p.difference })));
    box.append(el("h4", { textContent: "The exact text you sign" }), el("figure", {}, el("pre", { className: "whole", textContent: p.text })));
    box.append(el("h4", { textContent: many(p.tests.length, "test") }), ...p.tests.map((t) => el("figure", {}, el("pre", { textContent: `${t.name}\n\n${t.prompt}` }), el("pre", { className: "cmd", textContent: t.check }))));
  }
  if (p.proof.length) box.append(el("h4", { textContent: p.evidence.length > p.proof.length ? `Proof: the latest ${p.proof.length} of ${p.evidence.length}` : `Proof: ${many(p.proof.length, "recorded failure")}` }));
  for (const e of p.proof) {
    const good = e.source === "matches the session file";
    box.append(el("figure", {},
      e.command ? el("pre", { className: "cmd", textContent: e.command }) : null,
      el("pre", { textContent: e.excerpt || "(no output)" }),
      el("figcaption", {}, `${day(e.started_at)}, ${e.path.split("/").at(-1)} line ${e.line}. `, el("span", { className: good ? "" : "mismatch", textContent: `${good ? "Checked: it" : "Warning: this"} ${e.source}.` }))));
  }
  for (const m of p.remembered) box.append(el("figure", {}, el("pre", { textContent: `${m.id}\n${m.title}\n${m.body}` })));
  return box;
}

function card(p, hasKey) {
  const body = el("div", { className: "body" });
  const node = el("details", { className: "card", id: p.id },
    el("summary", {}, el("h3", { textContent: p.title }), el("span", { className: "state", textContent: p.status === "proposed" ? "Waiting" : p.status[0].toUpperCase() + p.status.slice(1) }),
      el("span", { className: "short", textContent: p.problem ?? p.statement ?? p.reason ?? "" })), body);
  node.addEventListener("toggle", async () => {
    if (!node.open || body.childElementCount) return;
    try {
      const full = await call(`/api/proposals/${p.id}`);
      const left = el("div", {}, facts(full));
      const actions = { proposed: ["approve", "reject"], approved: ["revoke"] }[full.status] ?? [];
      if (actions.length) left.append(el("div", { className: "actions" }, ...actions.map((action) => {
        const button = el("button", { textContent: action[0].toUpperCase() + action.slice(1), className: action === "approve" ? "primary" : "", disabled: !hasKey });
        button.addEventListener("click", () => sign(full, action));
        return button;
      })));
      if (actions.length && !hasKey) left.append(el("p", { className: "nothing", textContent: "Make your owner key first, at the top of this page." }));
      body.replaceChildren(left, proof(full));
    } catch (error) { body.replaceChildren(el("p", { className: "formerror", textContent: error.message })); }
  });
  return node;
}

const WORDS = {
  skill: "This exact text goes into use in your next session. Revoking brings back the version before it.",
  improvement: "This allows work on the idea. Nothing is installed or changed.",
  knowledge: "From now on the agent is told this as approved knowledge.",
  consolidation: "This statement stands in for the memories listed. Revoking brings them back.",
  prune: "These memories are no longer used. Revoking brings them back.",
  configuration: "These settings take effect right away.",
};
let pending;
function sign(proposal, action) {
  pending = { proposal, action };
  const label = action[0].toUpperCase() + action.slice(1);
  $("signhead").textContent = `${label}: ${proposal.title}`;
  $("signtext").textContent = action === "approve" ? (proposal.action === "deprecate" ? "The agent stops using this skill. Revoking brings it back." : WORDS[proposal.kind]) : action === "reject" ? "It is not proposed again. This cannot be undone." : "The approval ends and its effect is undone. This cannot be undone.";
  $("signbutton").textContent = `${label} and sign`;
  $("signform").reset();
  $("signform").querySelector(".formerror").textContent = "";
  $("sign").showModal();
  $("signform").elements.passphrase.focus();
}
$("cancel").addEventListener("click", () => $("sign").close());
async function submit(event, work) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector(".primary");
  const error = form.querySelector(".formerror");
  error.textContent = "";
  button.disabled = true;
  try { await work(Object.fromEntries(new FormData(form))); } catch (problem) { error.textContent = problem.message; } finally { button.disabled = false; }
}
$("signform").addEventListener("submit", (event) => submit(event, async ({ passphrase, reason }) => {
  const { proposal, action } = pending;
  await call(`/api/proposals/${proposal.id}/decide`, { action, passphrase, reason, content_hash: proposal.content_hash });
  $("sign").close();
  await load();
  $(proposal.id).open = true;
}));
$("keyform").addEventListener("submit", (event) => submit(event, async ({ passphrase, again }) => {
  if (passphrase !== again) throw new Error("The two do not match.");
  await call("/api/key", { passphrase });
  await load();
}));

async function load() {
  const data = await call("/api/overview");
  const recurring = data.problems.filter((p) => p.recurring);
  const once = data.problems.filter((p) => !p.recurring);
  const total = data.sessions.length;
  $("headline").replaceChildren(...(!total ? ["No sessions read yet."] : !data.failures ? ["No failures on record."] :
    [`${many(data.failures, "failure")} on record. `, el("em", { textContent: recurring.length ? `${many(recurring.length, "problem")} ${recurring.length === 1 ? "keeps" : "keep"} coming back.` : "Nothing keeps coming back." })]));
  $("subline").textContent = !total ? "Run: aef ingest. It reads your agent's session files and changes none of them." :
    `Read from ${many(total, "session")} of your coding agents. ${once.length ? `${many(once.length, "other failure")} happened in one session only, so nothing is proposed for ${once.length === 1 ? "it" : "them"}.` : ""}`;
  const shown = data.sessions.slice(-SHOWN);
  $("chartnote").textContent = total ? `Each block is one session, oldest on the left.${total > SHOWN ? ` The latest ${SHOWN} of ${total} are drawn.` : ""}` : "";
  const byProblem = new Map(data.proposals.filter((p) => p.author === "rules").map((p) => [p.signature, p.id]));
  $("rows").replaceChildren(...recurring.map((p) => row(p, shown, byProblem.get(p.signature))),
    ...(once.length ? [el("p", { className: "divider", textContent: "Seen in one session only" }), ...once.map((p) => row(p, shown))] : []));
  const waiting = data.proposals.filter((p) => p.status === "proposed");
  const decided = data.proposals.filter((p) => p.status !== "proposed");
  $("waiting").replaceChildren(...(waiting.length ? waiting.map((p) => card(p, data.key)) : [el("p", { className: "nothing", textContent: "Nothing is waiting. A proposal appears when the same failure shows up in two separate sessions." })]));
  $("decidedwrap").hidden = !decided.length;
  $("decided").replaceChildren(...decided.map((p) => card(p, data.key)));
  $("skills").replaceChildren(...(data.skills.length ? data.skills.map((s) => {
    const { before, after, failure } = s.performance;
    return el("li", {}, `${s.name}, version ${s.version}`, failure.length ? el("small", { textContent: `The failure behind it: in ${before.with_the_failure} of ${many(before.sessions, "session")} before, ${after.sessions ? `${after.with_the_failure} of ${after.sessions} since` : "no sessions since"}.` }) : null);
  }) : [el("li", { textContent: "None yet. Only skills you approve appear here." })]));
  $("knowledge").replaceChildren(...(data.knowledge.length ? data.knowledge.map((k) => el("li", { textContent: k.statement })) : [el("li", { textContent: "None yet. Only facts you approve appear here." })]));
  const names = { experience: "Experiences", capability: "Recurring problems", skill: "Skills found", knowledge: "Approved knowledge" };
  $("memory").replaceChildren(...Object.entries(names).flatMap(([key, name]) => [el("dt", { textContent: name }), el("dd", { textContent: data.memory[key] ?? 0 })]));
  const titles = Object.fromEntries(data.proposals.map((p) => [p.id, p.title]));
  const verbs = { approve: "You approved", reject: "You rejected", revoke: "You revoked", "proposal filed": "Proposed", "sessions read": "Sessions read", "key created": "You made your owner key", "experience stored": "The agent stored a note", "skill tested": "Skill tested" };
  const activity = (a) => `${verbs[a.action] ?? a.action}${a.detail.proposal ? `: ${titles[a.detail.proposal] ?? a.detail.proposal}` : ""}`;
  $("audit").replaceChildren(...data.audit.slice(0, 6).map((a) => el("li", {}, activity(a), el("time", { dateTime: a.at, textContent: new Date(a.at).toLocaleString() }))));
  $("integrity").textContent = data.integrity.length ? "The record was altered" : data.key ? `Record intact. Key ${data.key.fingerprint}` : "Record intact. No owner key yet";
  $("integrity").className = `integrity${data.integrity.length ? " bad" : ""}`;
  $("alarm").hidden = !data.integrity.length;
  $("alarm").replaceChildren(el("h2", { textContent: "The record does not add up, so nothing in it is trusted" }), ...data.integrity.map((t) => el("p", { textContent: t })));
  $("setup").hidden = Boolean(data.key);
  $("main").removeAttribute("aria-busy");
}
load().catch((error) => { $("headline").textContent = "The record could not be read."; $("subline").textContent = error.message; });
