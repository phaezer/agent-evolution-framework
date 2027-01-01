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
  } else if (p.kind === "mcp-install") {
    const { evaluation: e, source: s } = p;
    add("Why", p.reason);
    add("What it is", `${s.identifier} ${s.version}, from ${{ pypi: "PyPI", npm: "npm" }[s.registry]}`);
    add("Fixed checks say", { avoid: "Avoid it", "look closely": "Look closely", "no concerns found": "No concerns found. That is not proof that it is safe." }[e.advice] + (e.concerns.length ? `: ${e.concerns.join(", ")}.` : ""));
    add("Released", e.released);
    add("License", e.license);
    add("Source", e.repository.url && `${e.repository.url}${e.repository.stars === undefined ? "" : `, ${many(e.repository.stars, "star")}, last change ${day(e.repository.last_change)}`}`);
    add("In the test it may use", rights(p));
    add("What else was considered", p.alternatives);
    add("Recorded need", p.evidence.length ? "" : "No recorded failure shows a need for it");
  } else if (p.kind === "mcp") {
    add("Why", p.reason);
    if (p.action !== "remove") {
      add("It may use", rights(p));
      add("Where", p.hosts.map((h) => ({ pi: "Pi", "claude-code": "Claude Code" })[h]).join(", "));
      add("Made by", p.source.type === "custom" ? "The agent. The code is on this page." : `${p.source.identifier} ${p.source.version}`);
      add("Test result", `${p.runs.filter((r) => r.passed).length} of ${many(p.runs.length, "test call")} passed in a container${p.permissions.network && !p.tested_with_network ? ", without the network it asks for" : ""}.`);
      add("Test calls", p.first_calls && "Changed by the agent after you allowed the download. Compare both versions on this page.");
      add("Known security holes", p.vulnerabilities.length ? `${p.vulnerabilities.length} in its ${p.packages.length} packages: ${p.vulnerabilities.slice(0, 5).map((v) => `${v.package} ${v.version} (${v.id})`).join(", ")}` : `None known in its ${many(p.packages.length, "package")}`);
      add("Warning", p.warnings.join(" "));
      add("Its own code", p.inspection.map((i) => `${i.what} (${i.times}×, first in ${i.first})`).join(", "));
      add("What else was considered", p.alternatives);
    }
    add("Version", `${p.server_version}`);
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

function rights({ permissions: { network, folders, secrets } }) {
  return [network ? "The internet, and through it your local network and programs on this machine" : "No network",
    ...folders.map((f) => `${f.write ? "Read and change" : "Read"} ${f.path}`), folders.length ? null : "no folders of yours",
    secrets.length ? `the secrets ${secrets.join(", ")}` : "no secrets"].filter(Boolean).join("; ") + ".";
}

function proof(p) {
  const box = el("div", { className: "proof" });
  if (p.kind === "skill") {
    if (p.difference) box.append(el("h4", { textContent: "What changes" }), el("figure", {}, el("pre", { textContent: p.difference })));
    box.append(el("h4", { textContent: "The exact text you sign" }), el("figure", {}, el("pre", { className: "whole", textContent: p.text })));
    box.append(el("h4", { textContent: many(p.tests.length, "test") }), ...p.tests.map((t) => el("figure", {}, el("pre", { textContent: `${t.name}\n\n${t.prompt}` }), el("pre", { className: "cmd", textContent: t.check }))));
  }
  const pre = (textContent, className = "") => el("figure", {}, el("pre", { textContent, className }));
  if (p.kind === "mcp" && p.action !== "remove") {
    if (p.difference) box.append(el("h4", { textContent: "What changes" }), pre(p.difference, "whole"));
    box.append(el("h4", { textContent: `${many(p.tools.length, "tool")} the agent gets` }), ...p.tools.map((t) => {
      const { name, description, _meta, ...rest } = t;
      return pre(`${name}\n\n${description ?? ""}\n\n${JSON.stringify(rest, null, 2)}`, "whole");
    }));
    box.append(el("h4", { textContent: "Test calls" }), ...p.runs.map((r) => el("figure", {}, el("pre", { className: "cmd", textContent: `${r.tool} ${JSON.stringify(r.arguments)}` }), el("pre", { textContent: r.answer }), el("figcaption", { textContent: `${r.passed ? "Passed" : "Failed"}: the answer must contain “${r.expect}”.` }))));
    if (p.first_calls) box.append(el("h4", { textContent: "The test calls you allowed first" }), ...p.first_calls.map((c) => pre(`${c.tool} ${JSON.stringify(c.arguments)}\nmust contain: ${c.expect}`, "cmd")));
    if (p.source.type === "custom") box.append(el("h4", { textContent: "The exact code you sign" }), pre(p.source.code, "whole"));
    box.append(el("h4", { textContent: "How it starts" }), pre([...p.command, ...p.arguments].join(" "), "cmd"), pre(`Image ${p.image}`));
  }
  if (p.kind === "mcp-install") {
    box.append(el("h4", { textContent: "What the test will call" }), ...p.calls.map((c) => pre(`${c.tool} ${JSON.stringify(c.arguments)}`, "cmd")));
    if (p.arguments.length) box.append(el("h4", { textContent: "Start arguments" }), pre(p.arguments.join(" "), "cmd"));
    if (p.evaluation.dependencies.length) box.append(el("h4", { textContent: "It brings along" }), pre(p.evaluation.dependencies.join(", ")));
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
  "mcp-install": "This exact version may be downloaded, built and tried in a closed container. Your agent may correct the test calls if the server has no network, folders or secrets. It cannot use the server until you approve a second time.",
  mcp: "Your agent can use these tools, in Pi from your next message and in Claude Code from its next session, with exactly the permissions shown. Revoking stops them at the next call.",
  skill: "This exact text goes into use in your next session. Revoking brings back the version before it.",
  improvement: "This allows work on the idea. Nothing is installed or changed.",
  knowledge: "From now on the agent is told this as approved knowledge.",
  consolidation: "This statement stands in for the memories listed. Revoking brings them back.",
  prune: "These memories are no longer used. Revoking brings them back.",
  configuration: "These settings take effect right away.",
};
const hex = (buffer) => [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
const bytes = (text) => Uint8Array.from(text.match(/../g), (pair) => parseInt(pair, 16));
const fromId = (id) => Uint8Array.from(atob(id.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
const random = () => crypto.getRandomValues(new Uint8Array(32));
const canPasskey = Boolean(globalThis.PublicKeyCredential) && location.hostname === "localhost";
let passkeys = [];
let untested = null; // Made on the device, but its secret is not known yet.

// Firefox refuses a passkey request while its window is not in front, which is the case just after the system's own prompt closes.
async function inFront() {
  for (let i = 0; i < 30 && !document.hasFocus(); i++) await new Promise((done) => setTimeout(done, 100));
}
const why = (error) => `(${error.name}: ${error.message})`;

// The passkey makes the same secret for the same input, and only after a fingerprint, a PIN or a touch. That secret opens the owner key.
async function usePasskey(list) {
  const evalByCredential = Object.fromEntries(list.map((p) => [p.id, { first: bytes(p.input) }]));
  let found;
  await inFront();
  try {
    found = await navigator.credentials.get({ publicKey: { rpId: "localhost", challenge: random(), userVerification: "required",
      allowCredentials: list.map((p) => ({ type: "public-key", id: fromId(p.id) })), extensions: { prf: { evalByCredential } } } });
  } catch (error) { throw new Error(`The passkey was not used. Try again, or use your passphrase. ${why(error)}`); }
  const secret = found.getClientExtensionResults().prf?.results?.first;
  if (!secret) throw new Error("This browser cannot open the key with a passkey. Use your passphrase.");
  return { id: found.id, secret: hex(secret) };
}

async function addPasskey(unlock) {
  const { input } = await call("/api/passkeys/begin", unlock);
  let fresh;
  if (!untested) {
    let made;
    await inFront();
    try {
      // The input goes along here because Firefox on a Mac passes macOS an empty one otherwise. Many devices then answer with the secret at once.
      made = await navigator.credentials.create({ publicKey: { rp: { id: "localhost", name: "Agent Evolution Framework" }, user: { id: random(), name: "AEF owner", displayName: "AEF owner" },
        challenge: random(), pubKeyCredParams: [{ type: "public-key", alg: -7 }, { type: "public-key", alg: -257 }], excludeCredentials: passkeys.map((p) => ({ type: "public-key", id: fromId(p.id) })),
        authenticatorSelection: { userVerification: "required", residentKey: "preferred" }, extensions: { prf: { eval: { first: bytes(input) } } } } });
    } catch (error) { throw new Error(error.name === "InvalidStateError" ? "This device is already added." : `No passkey was added. Try again when you are ready. ${why(error)}`); }
    const prf = made.getClientExtensionResults().prf;
    if (prf?.results?.first) fresh = { id: made.id, secret: hex(prf.results.first) };
    else if (prf?.enabled) untested = { id: made.id, input };
    else throw new Error("This device or browser lacks the passkey feature this needs (PRF). Keep using your passphrase. You can delete the unused passkey for localhost in your password settings.");
  }
  const used = fresh ? input : untested.input;
  if (!fresh) {
    try { fresh = await usePasskey([untested]); } catch (error) { throw new Error(`The passkey was made but not tried yet. Press Continue to try it. ${error.message}`); }
  }
  await call("/api/passkeys", { ...unlock, new: fresh, input: used });
  untested = null;
}

let pending;
function ask({ head, text, button, fields = [], work }) {
  const form = $("signform");
  pending = { button, work, passkey: canPasskey && passkeys.length > 0 };
  $("signhead").textContent = head;
  $("signtext").textContent = text;
  form.reset();
  form.querySelector(".formerror").textContent = "";
  for (const name of ["reason", "fresh", "again"]) {
    form.querySelector(`[data-field=${name}]`).hidden = !fields.includes(name);
    form.elements[name].required = name !== "reason" && fields.includes(name);
  }
  method();
  $("sign").showModal();
  ([...form.querySelectorAll("label:not([hidden]) input")].find((input) => input.required) ?? $("signbutton")).focus();
}
function method() {
  const form = $("signform");
  form.querySelector("[data-field=passphrase]").hidden = pending.passkey;
  form.elements.passphrase.required = !pending.passkey;
  $("signbutton").textContent = pending.passkey ? `${pending.button} with passkey` : pending.button;
  $("other").textContent = pending.passkey ? "Use passphrase" : "Use passkey";
  $("other").hidden = !(canPasskey && passkeys.length);
}
$("other").addEventListener("click", () => {
  pending.passkey = !pending.passkey;
  method();
  if (!pending.passkey) $("signform").elements.passphrase.focus();
});
function sign(proposal, action) {
  const label = action[0].toUpperCase() + action.slice(1);
  ask({
    head: `${label}: ${proposal.title}`, button: `${label} and sign`, fields: ["reason"],
    text: action === "approve" ? (proposal.action === "remove" ? "The agent stops using this server at its next call. Revoking brings it back." : proposal.action === "deprecate" ? "The agent stops using this skill. Revoking brings it back." : WORDS[proposal.kind]) : action === "reject" ? "It is not proposed again. This cannot be undone." : "The approval ends and its effect is undone. This cannot be undone.",
    work: async (unlock, { reason }) => {
      const done = await call(`/api/proposals/${proposal.id}/decide`, { ...unlock, action, reason, content_hash: proposal.content_hash });
      return () => {
        $(proposal.id).open = true;
        $("told").hidden = !done.hosts?.length;
        $("told").textContent = done.hosts?.length ? `Your decision is saved, but one host could not be told. ${done.hosts.join(" ")} Run: aef server sync` : "";
      };
    },
  });
}
$("cancel").addEventListener("click", () => $("sign").close());
$("sign").addEventListener("close", () => { untested = null; });
async function submit(event, work) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector(".primary");
  const error = form.querySelector(".formerror");
  error.textContent = "";
  button.disabled = true;
  try { await work(Object.fromEntries(new FormData(form))); } catch (problem) { error.textContent = problem.message; } finally { button.disabled = false; }
}
$("signform").addEventListener("submit", (event) => submit(event, async (values) => {
  const { passkey, work } = pending;
  if (values.fresh !== values.again) throw new Error("The two new passphrases do not match.");
  const after = await work(passkey ? { passkey: await usePasskey(passkeys) } : { passphrase: values.passphrase }, values);
  $("sign").close();
  await load();
  after?.();
}));
$("addkey").addEventListener("click", () => ask({ head: "Add Touch ID or a security key", button: "Continue", text: "First show that it is you. Your browser then asks for your fingerprint or key, on some devices twice.", work: addPasskey }));
$("newpass").addEventListener("click", () => ask({ head: "Change passphrase", button: "Change it", fields: ["fresh", "again"], text: "Your key and everything you approved stay the same. The old passphrase stops working.", work: (unlock, { fresh }) => call("/api/passphrase", { ...unlock, new: fresh }).then(() => {}) }));
function showKeys(data) {
  passkeys = data.passkeys;
  $("keys").hidden = !data.key;
  $("keysnote").textContent = passkeys.length ? "A passkey or your passphrase. Use them only after you clicked a button here yourself." : "With your passphrase.";
  $("addkey").hidden = !canPasskey;
  $("passkeys").replaceChildren(...passkeys.map((p, i) => {
    const button = el("button", { type: "button", textContent: "Remove" });
    button.setAttribute("aria-label", `Remove passkey ${i + 1}`);
    button.addEventListener("click", () => ask({ head: `Remove passkey ${i + 1}`, button: "Remove it", text: "It can no longer approve anything here. Your browser or device keeps its own copy until you delete it there.", work: (unlock) => call("/api/passkeys/remove", { ...unlock, remove: p.id }).then(() => {}) }));
    return el("li", {}, `Passkey ${i + 1}, added ${new Date(p.added).toLocaleString()}`, button);
  }));
}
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
  $("servers").replaceChildren(...(data.servers.length ? data.servers.map((s) => {
    const { calls, failed, median_ms: ms } = s.performance;
    return el("li", {}, `${s.name}, version ${s.version}`, el("small", { textContent: s.missing_secrets.length ? `Needs a secret first. Run: aef server secret ${s.missing_secrets[0]}` : calls ? `${many(calls, "call")}, ${failed} failed, usually ${ms} ms.` : "Not used yet." }));
  }) : [el("li", { textContent: "None yet. Only servers you approve appear here." })]));
  $("knowledge").replaceChildren(...(data.knowledge.length ? data.knowledge.map((k) => el("li", { textContent: k.statement })) : [el("li", { textContent: "None yet. Only facts you approve appear here." })]));
  const names = { experience: "Experiences", capability: "Recurring problems", skill: "Skills found", knowledge: "Approved knowledge" };
  $("memory").replaceChildren(...Object.entries(names).flatMap(([key, name]) => [el("dt", { textContent: name }), el("dd", { textContent: data.memory[key] ?? 0 })]));
  const titles = Object.fromEntries(data.proposals.map((p) => [p.id, p.title]));
  const verbs = { approve: "You approved", reject: "You rejected", revoke: "You revoked", "proposal filed": "Proposed", "sessions read": "Sessions read", "key created": "You made your owner key", "experience stored": "The agent stored a note", "skill tested": "Skill tested", "servers searched": "Searched for a server", "server tested": "Server tested", "test calls corrected": "The agent corrected test calls", "passkey added": "Passkey added", "passkey removed": "Passkey removed", "passphrase changed": "Passphrase changed" };
  const activity = (a) => `${verbs[a.action] ?? a.action}${a.detail.proposal ? `: ${titles[a.detail.proposal] ?? a.detail.proposal}` : a.detail.server ? `: ${a.detail.server}` : a.detail.query ? `: ${a.detail.query}` : ""}`;
  $("audit").replaceChildren(...data.audit.slice(0, 6).map((a) => el("li", {}, activity(a), el("time", { dateTime: a.at, textContent: new Date(a.at).toLocaleString() }))));
  $("integrity").textContent = data.integrity.length ? "The record was altered" : data.key ? `Record intact. Key ${data.key.fingerprint}` : "Record intact. No owner key yet";
  $("integrity").className = `integrity${data.integrity.length ? " bad" : ""}`;
  $("alarm").hidden = !data.integrity.length;
  $("alarm").replaceChildren(el("h2", { textContent: "The record does not add up, so nothing in it is trusted" }), ...data.integrity.map((t) => el("p", { textContent: t })));
  $("setup").hidden = Boolean(data.key);
  showKeys(data);
  $("main").removeAttribute("aria-busy");
}
// The agent's side opens the page at one proposal, as /#P-1234.
function jump() {
  const node = $(location.hash.slice(1));
  if (!node?.matches("details.card")) return;
  node.open = true;
  node.scrollIntoView({ block: "start" });
  node.querySelector("summary").focus({ preventScroll: true });
}
addEventListener("hashchange", jump);
// A tab left open shows what is new when you come back, unless you are in the middle of reading or signing.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !document.querySelector("details.card[open], dialog[open]") && !$("main").hasAttribute("aria-busy") && $("setup").hidden) load().catch(() => {});
});
load().then(jump).catch((error) => { $("headline").textContent = "The record could not be read."; $("subline").textContent = error.message; });
