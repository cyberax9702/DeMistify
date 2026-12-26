"use strict";

// What reviewers should try (scenarios.json), and their pass or fail sign-off.
(async () => {
  const list = document.getElementById("scenario-list");
  const code = document.getElementById("tester-code");
  const message = document.getElementById("tester-status");
  const CODE_KEY = "demistify.local.testerCode";
  code.value = safeStorageGet(CODE_KEY, "");
  code.addEventListener("change", () => safeStorageSet(CODE_KEY, code.value.trim()));
  document.addEventListener("demistify:cleared", () => {
    code.value = "";
    message.textContent = "";
    for (const note of list.querySelectorAll("input")) note.value = "";
  });

  const el = (tag, text = "", cls = "") => {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const button = (label, cls, onClick) => {
    const b = el("button", t(label), `btn btn-small ${cls}`);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  };
  const badges = new Map();

  function show(status) {
    for (const [id, badge] of badges) {
      const s = status[id];
      if (!s) continue;
      const label = { untested: "Untested", review: "In review", passed: "Passed", failed: "Failed" }[s.state];
      badge.className = `test-badge state-${s.state}`;
      badge.replaceChildren(el("strong", `${t(label)} (${s.passes}/${s.needed})`),
        ...s.fails.map((f) => el("span", ` ${f.name}: ${f.note}`)));
    }
  }

  async function send(scenario, verdict, note) {
    message.textContent = "";
    try {
      const resp = await fetch("/v1/results", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code.value.trim(), scenario, verdict, note }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(typeof data.detail === "string" ? data.detail : "");
      show(data.status);
      message.textContent = `${scenario}: ${t("Recorded. Thank you.")}`;
    } catch (error) {
      message.textContent = `${scenario}: ${t(error.message || "Could not save. Please try again.")}`;
    }
    message.scrollIntoView({ block: "nearest" });
  }

  // Nothing here is needed until someone opens the tab
  await new Promise((opened) => {
    document.addEventListener("demistify:tab", (event) => {
      if (event.detail === "tests") opened();
    });
  });
  const scenarios = await (await fetch("/assets/scenarios.json")).json();
  let group = "";
  for (const s of scenarios) {
    if (s.group !== group) list.append(el("h3", t((group = s.group))));
    const card = el("div", "", "scenario");
    const badge = el("p");
    badges.set(s.id, badge);
    const note = el("input");
    note.maxLength = 500;
    note.placeholder = t("What went wrong (needed for a fail)");
    note.setAttribute("aria-label", note.placeholder);
    card.append(el("strong", `${s.id} · ${s.question || t(s.title)}`), badge,
      el("p", `${t("What to check")}: ${t(s.expected)}`, "muted-note"));
    if (s.question) {
      card.append(button("Run", "btn-primary", () => {
        if (isSubmitting) return;
        setSelectedJurisdiction(s.jur);
        els.questionInput.value = s.question;
        updateClientPiiBanner();
        els.form.requestSubmit();
      }));
    }
    card.append(button("Pass", "btn-secondary", () => send(s.id, "pass", "")),
      button("Fail", "btn-ghost", () => send(s.id, "fail", note.value)), note);
    list.append(card);
  }
  const resp = await fetch("/v1/results");
  if (resp.ok) show((await resp.json()).status);
})();
