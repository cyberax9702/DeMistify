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
  const AUTHOR_KEY = "demistify.local.author";
  const OWN_KEY = "demistify.local.ownFeedback";
  const VOTES_KEY = "demistify.local.votes";
  let items = [];
  let owner = false; // the server says whether this browser's code is the site owner's

  const codes = {}; // kept for this visit when the browser refuses to store anything
  const storageWorks = () => safeStorageSet("demistify.local.check", "1");
  function randomCode(key) {
    // "Clear my data" empties the storage, and then a new code has to be made and kept
    let code = safeStorageGet(key, storageWorks() ? "" : codes[key] || "");
    if (!/^[a-f0-9]{32}$/.test(code)) {
      code = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
      safeStorageSet(key, code);
    }
    codes[key] = code;
    return code;
  }

  function saved(key, fallback) {
    try {
      const value = JSON.parse(safeStorageGet(key, ""));
      return value && typeof value === "object" && Array.isArray(value) === Array.isArray(fallback) ? value : fallback;
    } catch {
      return fallback;
    }
  }

  // Random codes per browser. They name nobody. "voter" lets each person count once. "author" shows
  // that a post is yours, and the server keeps only a hash of it.
  const voter = () => randomCode(VOTER_KEY);
  const author = () => randomCode(AUTHOR_KEY);
  const mine = saved(VOTES_KEY, {});

  // The site owner's tester code, if this browser has one, lets them change any post
  const code = () => safeStorageGet("demistify.local.testerCode", "").trim().slice(0, 40);
  const isOwn = (id) => saved(OWN_KEY, []).includes(id);
  function remember(id) {
    safeStorageSet(OWN_KEY, JSON.stringify([...saved(OWN_KEY, []), id].slice(-200)));
  }

  async function send(url, method, body) {
    const resp = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) throw new Error();
    return resp.json();
  }

  // Asks once more before removing, with the same two words, since it can't be undone
  function removeButtons(id, replyId, onDone) {
    const box = el("span");
    const ask = button(t("Remove"), () => {
      const yes = button(t("Remove"), async () => {
        yes.disabled = true;
        try {
          onDone(await send(`/v1/feedback/${id}/remove`, "POST", { reply_id: replyId, author: author(), code: code() }));
        } catch {
          $("status").textContent = t("Could not save. Please try again.");
          box.replaceChildren(ask);
        }
      });
      yes.className = "btn btn-danger btn-small";
      box.replaceChildren(yes, button(t("Cancel"), () => box.replaceChildren(ask)));
      yes.focus();
    });
    box.append(ask);
    return box;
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

  document.addEventListener("demistify:cleared", () => {
    owner = false;
    for (const id of Object.keys(mine)) delete mine[id];
    $("name").value = "";
    reset();
    render();
  });

  async function load() {
    try {
      const resp = await fetch("/v1/feedback", { headers: { "X-Tester-Code": encodeURIComponent(code()) } });
      if (!resp.ok) throw new Error();
      ({ items, owner = false } = await resp.json());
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
            const changed = await send(`/v1/feedback/${item.id}/vote`, "POST", {
              voter: voter(), value: next, reply_id: reply ? reply.id : "",
            });
            mine[target.id] = next;
            safeStorageSet(VOTES_KEY, JSON.stringify(mine));
            replace(changed);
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
        const changed = await send(`/v1/feedback/${item.id}/replies`, "POST",
          { name: name.value, text: text.value, author: author() });
        remember(changed.replies.at(-1).id); // the server adds a new reply at the end
        replace(changed);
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
      }));
    // The server decides who may change a post. The buttons only show where they can work.
    if (isOwn(item.id) || owner) {
      actions.append(button(t("Edit"), () => {
        editing = item.id;
        $("kind").value = item.kind;
        $("name").value = item.name;
        $("text").value = item.text;
        $("submit").textContent = t("Save changes");
        $("cancel").hidden = false;
        $("text").focus();
      }), removeButtons(item.id, "", () => {
        if (editing === item.id) reset();
        items = items.filter((old) => old.id !== item.id);
        render();
      }));
    }
    const replies = el("ul", "", "reply-list");
    for (const reply of item.replies) {
      const entry = el("li");
      const votes = el("div", "", "feedback-actions");
      votes.append(...voteButtons(item, reply));
      if (isOwn(reply.id) || owner) votes.append(removeButtons(item.id, reply.id, replace));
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
        body: JSON.stringify({
          kind: $("kind").value, name: $("name").value, text: $("text").value, author: author(), code: code(),
        }),
      });
      if (!resp.ok) throw new Error();
      if (!editing) remember((await resp.json()).id);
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
  // Reading every post costs time and storage calls, so it waits until someone opens the tab
  document.addEventListener("demistify:tab", (event) => {
    if (event.detail === "feedback") load();
  });
})();
