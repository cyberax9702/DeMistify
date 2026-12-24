"use strict";

(() => {
  const $ = (id) => document.getElementById(`feedback-${id}`);
  const form = $("form");
  let editing = null;

  function reset() {
    editing = null;
    $("text").value = "";
    $("submit").textContent = t("Add");
    $("cancel").hidden = true;
  }

  const VOTER_KEY = "demistify.local.voter";
  const VOTES_KEY = "demistify.local.votes";
  let items = [];

  // A random code per browser, so each person counts once. It names nobody.
  let voter = safeStorageGet(VOTER_KEY, "");
  if (!voter) {
    voter = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
    safeStorageSet(VOTER_KEY, voter);
  }
  const mine = JSON.parse(safeStorageGet(VOTES_KEY, "{}"));

  async function send(url, method, body) {
    const resp = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) throw new Error();
    return resp.json();
  }

  function replace(item) {
    items = items.map((old) => (old.id === item.id ? item : old));
    render();
  }

  function render() {
    const score = (i) => i.up - i.down;
    const byNew = (a, b) => b.created - a.created;
    const order = $("order").value === "top" ? (a, b) => score(b) - score(a) || byNew(a, b) : byNew;
    $("list").replaceChildren(...[...items].sort(order).map(row));
  }

  async function load() {
    try {
      const resp = await fetch("/v1/feedback");
      if (!resp.ok) throw new Error();
      items = (await resp.json()).items;
      render();
    } catch {
      $("status").textContent = t("Could not load feedback right now.");
    }
  }

  function el(tag, text = "", cls = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function button(label, onClick) {
    const b = el("button", label, "btn btn-ghost btn-small");
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function voteButtons(item, reply) {
    const target = reply || item;
    return [["▲", 1, target.up, "Vote up"], ["▼", -1, target.down, "Vote down"]].map(
      ([arrow, value, count, label]) => {
        const b = button(`${arrow} ${count}`, async () => {
          const next = mine[target.id] === value ? 0 : value;
          try {
            const saved = await send(`/v1/feedback/${item.id}/vote`, "POST", {
              voter, value: next, reply_id: reply ? reply.id : "",
            });
            mine[target.id] = next;
            safeStorageSet(VOTES_KEY, JSON.stringify(mine));
            replace(saved);
          } catch {
            $("status").textContent = t("Could not save. Please try again.");
          }
        });
        b.setAttribute("aria-label", `${t(label)} (${count})`);
        b.setAttribute("aria-pressed", String(mine[target.id] === value));
        return b;
      });
  }

  const when = (seconds) => new Date(seconds * 1000).toLocaleDateString(uiLanguage);

  function replyForm(item) {
    const box = el("form", "", "reply-form");
    const name = el("input");
    name.maxLength = 40;
    name.placeholder = t("Your first name (optional)");
    name.value = $("name").value;
    const text = el("textarea");
    text.rows = 2;
    text.maxLength = 2000;
    text.required = true;
    text.setAttribute("aria-label", t("Your reply"));
    text.placeholder = t("Your reply");
    const submit = el("button", t("Post reply"), "btn btn-primary btn-small");
    box.append(name, text, submit);
    box.addEventListener("submit", async (event) => {
      event.preventDefault();
      submit.disabled = true;
      try {
        replace(await send(`/v1/feedback/${item.id}/replies`, "POST", { name: name.value, text: text.value }));
      } catch {
        $("status").textContent = t("Could not save. Please try again.");
        submit.disabled = false;
      }
    });
    return box;
  }

  function row(item) {
    const li = el("li");
    const kind = t(item.kind === "feature" ? "Feature request" : "Comment");
    const meta = el("strong", [kind, item.name, when(item.updated)].filter(Boolean).join(" · "));
    const actions = el("div", "", "feedback-actions");
    actions.append(
      ...voteButtons(item),
      button(t("Reply"), () => {
        if (!li.querySelector(".reply-form")) li.append(replyForm(item));
        li.querySelector(".reply-form textarea").focus();
      }),
      button(t("Edit"), () => {
        editing = item.id;
        $("kind").value = item.kind;
        $("name").value = item.name;
        $("text").value = item.text;
        $("submit").textContent = t("Save changes");
        $("cancel").hidden = false;
        $("text").focus();
      }));
    const replies = el("ul", "", "reply-list");
    for (const reply of item.replies) {
      const entry = el("li");
      const votes = el("div", "", "feedback-actions");
      votes.append(...voteButtons(item, reply));
      entry.append(el("strong", [reply.name || t("Tester"), when(reply.created)].join(" · ")),
        el("p", reply.text), votes);
      replies.append(entry);
    }
    li.append(meta, el("p", item.text), actions, replies);
    return li;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    $("submit").disabled = true;
    try {
      const resp = await fetch(editing ? `/v1/feedback/${editing}` : "/v1/feedback", {
        method: editing ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: $("kind").value, name: $("name").value, text: $("text").value }),
      });
      if (!resp.ok) throw new Error();
      reset();
      $("status").textContent = t("Thank you. Your feedback was saved.");
      await load();
    } catch {
      $("status").textContent = t("Could not save. Please try again.");
    } finally {
      $("submit").disabled = false;
    }
  });

  $("cancel").addEventListener("click", reset);
  $("order").addEventListener("change", render);
  load();
})();
