// Runs the real page scripts without a browser: a small stand-in for the DOM, filled from index.html.
// Reads {steps: [...], language} on stdin and prints what each "look" step saw. See test_page.py.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..", "public");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const byId = new Map();
let focused = null;

class Node {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attrs = { ...attrs };
    this.children = [];
    this.listeners = {};
    this.dataset = {};
    this.own = "";
    this.hidden = "hidden" in attrs;
    this.value = attrs.value || "";
    this.checked = "checked" in attrs;
    this.className = attrs.class || "";
    this.id = attrs.id || "";
  }
  get textContent() { return this.own + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); }
  set textContent(text) { this.children = []; this.own = String(text); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.own = ""; this.children = nodes; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  async fire(type, event = {}) {
    for (const fn of this.listeners[type] || []) await fn({ preventDefault() {}, target: this, ...event });
  }
  querySelectorAll(tag) { return this.all().filter((n) => n.tagName === tag.toUpperCase()); }
  focus() { // like a browser: a plain paragraph can't take focus
    if ("tabindex" in this.attrs || /^(A|BUTTON|INPUT|TEXTAREA|SELECT)$/.test(this.tagName)) focused = this.id || this.className;
  }
  scrollIntoView() { this.scrolled = true; }
  all() { return this.children.flatMap((c) => (typeof c === "string" ? [] : [c, ...c.all()])); }
  querySelector(selector) {
    if (selector.includes(":checked")) return byId.get("jur-both");
    return this.all().find((n) => selector.split(" ").pop() === `.${n.className}` || selector.split(" ").pop() === n.tagName.toLowerCase()) || null;
  }
  closest(selector) { return selector.includes('[role="tab"]') && this.attrs.role === "tab" ? this : null; }
  get classList() { return { contains: (name) => this.className.split(" ").includes(name) }; }
  requestSubmit() { return this.fire("submit"); }
}

const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const tabs = [];
for (const [, tag, raw] of html.matchAll(/<([a-z0-9]+)\b([^>]*\bid="[^>]*)>/g)) {
  const attrs = Object.fromEntries([...raw.matchAll(/([a-z-]+)(?:="([^"]*)")?/g)].map((m) => [m[1], m[2] ?? ""]));
  const node = new Node(tag, attrs);
  byId.set(attrs.id, node);
  if (attrs.role === "tab") tabs.push(node);
}

const labelled = [...html.matchAll(/<[a-z]+\b[^>]*aria-label="([^"]*)"[^>]*>/g)].map((m) => new Node("x", { "aria-label": m[1] }));

const store = new Map(Object.entries(input.storage || {}));
if (input.language) store.set("demistify.local.language", input.language);
const calls = [];
let replies = [];
const document = Object.assign(new Node("document"), {
  documentElement: new Node("html"),
  body: new Node("body"),
  getElementById: (id) => byId.get(id) || null,
  querySelectorAll: (s) => ({ '[role="tab"]': tabs, "[aria-label]": labelled })[s] || [],
  createElement: (tag) => new Node(tag),
  createTreeWalker: () => ({ nextNode: () => null }),
  dispatchEvent(event) { for (const fn of document.listeners[event.type] || []) fn(event); },
});
if (input.testerTabs === "off") document.documentElement.dataset.testerTabs = "off";
const context = vm.createContext({
  document, console, setTimeout, clearTimeout, URL,
  crypto: globalThis.crypto,
  navigator: { language: "en-US" },
  NodeFilter: { SHOW_TEXT: 4 },
  CustomEvent: class { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } },
  HTMLDialogElement: class { get closedBy() { return "any"; } },
  fetch: async (url, options = {}) => {
    calls.push([options.method || "GET", url, options.body ? JSON.parse(options.body) : null]);
    if (url.endsWith("scenarios.json")) return { ok: true, json: async () => [] };
    const reply = replies.shift();
    if (!reply) return { ok: true, status: 200, json: async () => ({ items: [], status: {} }) };
    if (reply.offline) throw new TypeError("Failed to fetch");
    return {
      ok: (reply.status || 200) < 400,
      status: reply.status || 200,
      json: async () => JSON.parse(reply.raw !== undefined ? reply.raw : JSON.stringify(reply.json)),
    };
  },
});
context.window = Object.assign(context, {
  localStorage: {
    getItem: (k) => { if (input.blocked) throw new Error("blocked"); return store.has(k) ? store.get(k) : null; },
    setItem: (k, v) => { if (input.blocked) throw new Error("blocked"); store.set(k, String(v)); },
    removeItem: (k) => store.delete(k),
    key: (i) => [...store.keys()][i],
    get length() { return store.size; },
  },
  location: { reload() {} },
});
for (const file of ["i18n.js", "languages.js", "pii.js", "app.js", "scenarios.js", "feedback.js"]) {
  vm.runInContext(fs.readFileSync(path.join(root, "assets", file), "utf8"), context, { filename: file });
}

const settle = () => new Promise((done) => setTimeout(done, 5));
const buttons = (id, label) => byId.get(id).all().filter((n) => n.tagName === "BUTTON" && n.textContent === label);
const steps = {
  async ask({ question, reply }) {
    replies = reply ? [reply] : [];
    byId.get("question-input").value = question;
    await byId.get("ask-form").fire("submit");
  },
  async askTwiceAtOnce({ question, reply }) {
    replies = [reply, reply];
    byId.get("question-input").value = question;
    await Promise.all([byId.get("ask-form").fire("submit"), byId.get("ask-form").fire("submit")]);
  },
  async exampleWhileAsking({ question, reply }) {
    replies = [reply, reply];
    byId.get("question-input").value = question;
    const first = byId.get("ask-form").fire("submit");
    const chip = Object.assign(new Node("button"), { textContent: "Another question" });
    await byId.get("starter-questions").fire("click", { target: { closest: () => chip } });
    await first;
  },
  async clearWhileAsking({ question, reply }) {
    replies = [reply];
    byId.get("question-input").value = question;
    const asked = byId.get("ask-form").fire("submit");
    await steps.clearData();
    await asked;
  },
  async clearData() {
    byId.get("clear-dialog").returnValue = "confirm";
    await byId.get("clear-dialog").fire("close");
  },
  async note({ text }) {
    byId.get("scratchpad-input").value = text;
    await byId.get("scratchpad-input").fire("input");
  },
  async tab({ name, reply }) {
    replies = reply ? [reply] : [];
    await document.fire("click", { target: { closest: () => ({ dataset: { tab: name } }) } });
  },
  async key({ key, ...held }) {
    await document.fire("keydown", { key, ...held, target: byId.get(focused) || byId.get("question-input") });
  },
  async focus({ id }) { byId.get(id).focus(); },
  async testerCode({ code }) {
    byId.get("tester-code").value = code;
    await byId.get("tester-code").fire("change");
  },
  async tick({ step }) {
    const box = byId.get("checklist-items").all().filter((n) => n.type === "checkbox")[step];
    box.checked = !box.checked;
    await box.fire("change");
  },
  async press({ within, label, reply, nth = 0 }) {
    replies = reply ? [reply] : [];
    await buttons(within, label)[nth].fire("click");
  },
  async write({ text, reply }) {
    replies = [reply, { json: { items: [reply.json] } }];
    byId.get("feedback-text").value = text;
    await byId.get("feedback-form").fire("submit");
  },
};
(async () => {
  const seen = [];
  for (const step of input.steps) {
    await steps[step.do](step);
    await settle();
    seen.push({
      error: byId.get("error-banner").hidden ? null : byId.get("error-banner").textContent,
      answer: byId.get("answer-panel").hidden ? null : byId.get("short-answer-text").textContent,
      ticks: byId.get("checklist-items").children.map((label) => [label.children[1].textContent, label.children[0].checked]),
      question: byId.get("question-input").value,
      noteStatus: byId.get("scratchpad-status").textContent,
      openTab: tabs.find((n) => n.attrs["aria-selected"] === "true").id,
      focused,
      inTabOrder: tabs.filter((n) => n.tabIndex === 0).map((n) => n.id),
      empty: !byId.get("answer-empty").hidden,
      testerCode: byId.get("tester-code").value,
      note: byId.get("scratchpad-input").value,
      removeLabels: byId.get("saved-list").all().map((n) => n.attrs["aria-label"]).filter(Boolean),
      loading: !byId.get("loading-indicator").hidden,
      feedbackButtons: byId.get("feedback-list").all().filter((n) => n.tagName === "BUTTON").map((n) => n.textContent),
    });
  }
  console.log(JSON.stringify({ seen, calls, storage: Object.fromEntries(store), labels: labelled.map((n) => n.attrs["aria-label"]).filter(Boolean) }));
})();
