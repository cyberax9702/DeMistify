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

  async function load() {
    try {
      const resp = await fetch("/v1/feedback");
      if (!resp.ok) throw new Error();
      const { items } = await resp.json();
      $("list").replaceChildren(...items.map(row));
    } catch {
      $("status").textContent = t("Could not load feedback right now.");
    }
  }

  function row(item) {
    const li = document.createElement("li");
    const meta = document.createElement("strong");
    const kind = t(item.kind === "feature" ? "Feature request" : "Comment");
    const date = new Date(item.updated * 1000).toLocaleDateString(uiLanguage);
    meta.textContent = [kind, item.name, date].filter(Boolean).join(" · ");
    const text = document.createElement("p");
    text.textContent = item.text;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "btn btn-ghost btn-small";
    edit.textContent = t("Edit");
    edit.addEventListener("click", () => {
      editing = item.id;
      $("kind").value = item.kind;
      $("name").value = item.name;
      $("text").value = item.text;
      $("submit").textContent = t("Save changes");
      $("cancel").hidden = false;
      $("text").focus();
    });
    li.append(meta, text, edit);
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
  load();
})();
