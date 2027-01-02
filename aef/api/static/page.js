// The words come from aef/view.py, which the terminal view uses too. Log text is untrusted, so everything is added as text. Nothing here builds HTML from strings.
// pi-lens-ignore: prefer-query-selector-js -- the shortest way to find one id, and it needs no escaping
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
};
const day = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const SHOWN = 60;

async function call(path, body) {
  const response = await fetch(path, body ? { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? "The server could not do that. Look at its terminal window.");
  return data;
}

function strip(problem, sessions) {
  const hits = new Set(problem.tasks);
  const node = el("span", { className: "strip" });
  node.setAttribute("aria-hidden", "true");
  for (const session of sessions) node.append(el("i", { className: hits.has(session.task_id) ? "hit" : "", title: `${session.host}, ${day(session.started_at)}` }));
  return node;
}

function row(problem, sessions) {
  const node = el(problem.proposal ? "a" : "div", { className: `row ${problem.recurring ? "again" : "once"}` },
    el("span", { className: "what", textContent: problem.title }), strip(problem, sessions), el("span", { className: "count", textContent: problem.count }));
  if (problem.proposal) {
    node.href = `#${problem.proposal}`;
    node.addEventListener("click", () => { $(problem.proposal).open = true; });
  }
  return node;
}

const facts = (view) => el("dl", { className: "facts" }, ...view.facts.flatMap(([name, value]) => [el("dt", { textContent: name }), el("dd", { textContent: value })]));
const verdict = (part) => el("span", { className: part.good ? "" : "mismatch", textContent: part.check });
const remark = (part) => el("figcaption", {}, part.note, part.check ? verdict(part) : null);
const box = (part) => el("figure", {},
  ...part.texts.map(([className, textContent]) => el("pre", { className, textContent })),
  part.note ? remark(part) : null);
const proof = (view) => el("div", { className: "proof" }, ...view.proof.map((part) => part.head ? el("h4", { textContent: part.head }) : box(part)));

// Nothing to decide here: a record, a suggestion, and whether it still happens.
function own(problem, sessions) {
  return el("article", { className: `own${problem.quiet ? " quiet" : ""}` },
    el("p", { className: "what" }, el("span", { className: "standing", textContent: problem.state }), el("span", { className: "effect", textContent: problem.seen })),
    el("h3", { textContent: problem.title }), strip(problem, sessions),
    el("p", { className: "advice" }, el("strong", { textContent: "What you can do: " }), problem.suggestion),
    el("details", {}, el("summary", { textContent: problem.log.length === 1 ? "The logged error" : `The latest ${problem.log.length} logged errors` }), el("div", { className: "proof" }, ...problem.log.map(box))));
}

const badge = (kind) => el("span", { className: `kind${kind.live ? " live" : ""}`, textContent: kind.label });
function next(view) {
  if (!view.next) return null;
  const { head, steps, message } = view.next;
  const node = el("section", { className: "next" }, el("h4", { textContent: head }), el("ol", {}, ...steps.map((textContent) => el("li", { textContent }))));
  if (message) {
    const button = el("button", { type: "button", textContent: "Copy message" });
    const text = el("pre", { textContent: message });
    button.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(message); button.textContent = "Copied"; } catch { getSelection().selectAllChildren(text); button.textContent = "Selected. Copy it with your keyboard"; }
      setTimeout(() => { button.textContent = "Copy message"; }, 3000);
    });
    node.append(el("h4", { textContent: "Message for your agent" }), text, button);
  }
  return node;
}

function card(p, hasKey) {
  const body = el("div", { className: "body" });
  const node = el("details", { className: "card", id: p.id },
    el("summary", {}, el("span", { className: "what" }, badge(p.kind), el("span", { className: "effect", textContent: p.kind.effect })), el("span", { className: "state", textContent: p.state }),
      el("h3", { textContent: p.title }), el("span", { className: "short", textContent: p.short })), body);
  node.addEventListener("toggle", async () => {
    if (!node.open || body.childElementCount) return;
    try {
      const full = await call(`/api/proposals/${p.id}`);
      const left = el("div", {}, facts(full.view));
      const { actions } = full.view;
      if (actions.length) left.append(el("div", { className: "actions" }, ...actions.map((action) => {
        const button = el("button", { textContent: action.label, className: action.action === "approve" ? "primary" : "", type: "button", disabled: !hasKey });
        button.addEventListener("click", () => sign(full, action));
        return button;
      })));
      if (actions.length && !hasKey) left.append(el("p", { className: "nothing", textContent: "Make your owner key first, at the top of this page." }));
      body.replaceChildren(...[next(full.view), left, proof(full.view)].filter(Boolean));
    } catch (error) { body.replaceChildren(el("p", { className: "formerror", textContent: error.message })); }
  });
  return node;
}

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
function sign(proposal, { action, label, head, text }) {
  ask({
    head, text, button: `${label} and sign`, fields: ["reason"],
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
  const { view } = data;
  $("headline").replaceChildren(view.headline[0], ...(view.headline[1] ? [el("em", { textContent: view.headline[1] })] : []));
  $("subline").textContent = view.subline;
  const shown = data.sessions.slice(-SHOWN);
  $("chartnote").textContent = view.chartnote;
  const once = view.rows.filter((p) => !p.recurring);
  $("rows").replaceChildren(...view.rows.filter((p) => p.recurring).map((p) => row(p, shown)),
    ...(once.length ? [el("p", { className: "divider", textContent: "Seen in one session only" }), ...once.map((p) => row(p, shown))] : []));
  $("yourswrap").hidden = !view.yours.length;
  $("yoursnote").textContent = view.yoursnote;
  $("yours").replaceChildren(...view.yours.map((p) => own(p, shown)));
  const waiting = view.proposals.filter((p) => p.state === "Waiting");
  const decided = view.proposals.filter((p) => p.state !== "Waiting");
  $("waiting").replaceChildren(...(waiting.length ? waiting.map((p) => card(p, data.key)) : [el("p", { className: "nothing", textContent: "Nothing is waiting. A proposal appears when the same failure shows up in two separate sessions." })]));
  $("decidedwrap").hidden = !decided.length;
  $("decided").replaceChildren(...decided.map((p) => card(p, data.key)));
  const items = (list) => list.map(([text, more]) => el("li", {}, text, more ? el("small", { textContent: more }) : null));
  for (const name of ["skills", "servers", "knowledge"]) $(name).replaceChildren(...items(view[name]));
  $("results").replaceChildren(...view.results.map((part) => el("div", {}, el("h3", { textContent: part.head }), el("ul", {}, ...items(part.items)))));
  $("memory").replaceChildren(...view.memory.flatMap(([name, count]) => [el("dt", { textContent: name }), el("dd", { textContent: count })]));
  $("audit").replaceChildren(...view.activity.slice(0, 6).map(([text, at]) => el("li", {}, text, el("time", { dateTime: at, textContent: new Date(at).toLocaleString() }))));
  $("integrity").textContent = view.integrity;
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
