"use strict";

const STORAGE_KEYS = {
  scratchpad: "demistify.local.scratchpad.v1",
  savedAnswers: "demistify.local.savedAnswers.v1",
  checklistPrefix: "demistify.local.checklist.v1.",
};

let currentResult = null;
let currentQuestion = "";
let isSubmitting = false;

const els = {
  form: document.getElementById("ask-form"),
  questionInput: document.getElementById("question-input"),
  submitBtn: document.getElementById("submit-btn"),
  loading: document.getElementById("loading-indicator"),
  piiLiveWarning: document.getElementById("pii-live-warning"),
  piiLiveText: document.getElementById("pii-live-text"),
  scrubPiiBtn: document.getElementById("scrub-pii-btn"),
  starterContainer: document.getElementById("starter-questions"),
  errorBanner: document.getElementById("error-banner"),
  answerPanel: document.getElementById("answer-panel"),
  answerHeading: document.getElementById("answer-heading"),
  answerStatusPill: document.getElementById("answer-status-pill"),
  saveAnswerBtn: document.getElementById("save-answer-btn"),
  crisisBanner: document.getElementById("crisis-banner"),
  framingBanner: document.getElementById("framing-banner"),
  piiBanner: document.getElementById("pii-banner"),
  shortAnswerText: document.getElementById("short-answer-text"),
  stepsSection: document.getElementById("steps-section"),
  stepsList: document.getElementById("steps-list"),
  jargonSection: document.getElementById("jargon-section"),
  jargonList: document.getElementById("jargon-list"),
  watchoutSection: document.getElementById("watchout-section"),
  watchoutList: document.getElementById("watchout-list"),
  checklistSection: document.getElementById("checklist-section"),
  checklistItems: document.getElementById("checklist-items"),
  citationsSection: document.getElementById("citations-section"),
  citationsList: document.getElementById("citations-list"),
  resourcesList: document.getElementById("resources-list"),
  disclaimerBox: document.getElementById("disclaimer-box"),
  scratchpad: document.getElementById("scratchpad-input"),
  scratchpadStatus: document.getElementById("scratchpad-status"),
  savedEmpty: document.getElementById("saved-empty"),
  savedList: document.getElementById("saved-list"),
  announcer: document.getElementById("sr-announcer"),
  openSourcesBtn: document.getElementById("open-sources-btn"),
  openPrivacyBtn: document.getElementById("open-privacy-btn"),
  openClearBtn: document.getElementById("open-clear-btn"),
  sourcesDialog: document.getElementById("sources-dialog"),
  sourcesDialogBody: document.getElementById("sources-dialog-body"),
  privacyDialog: document.getElementById("privacy-dialog"),
  clearDialog: document.getElementById("clear-dialog"),
};

function showTab(name) {
  for (const tab of document.querySelectorAll('[role="tab"]')) {
    const selected = tab.id === `tab-${name}`;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1; // Tab reaches the open tab, and the arrow keys reach the others
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !selected;
  }
  document.dispatchEvent(new CustomEvent("demistify:tab", { detail: name }));
}

// An earlier answer left on screen could be read as the reply to the new question
let timesCleared = 0;
function hideAnswer() {
  currentResult = null;
  currentQuestion = "";
  els.answerPanel.hidden = true;
  document.getElementById("answer-empty").hidden = true;
}

// Every failure shows one plain message, and the reader is taken to it wherever they were
function showError(...content) {
  hideAnswer();
  showTab("answer");
  els.errorBanner.replaceChildren(...content);
  els.errorBanner.hidden = false;
  els.errorBanner.focus({ preventScroll: true });
  els.errorBanner.scrollIntoView({ block: "center" });
}

const GENERIC_ERROR = "Something went wrong looking up the official rules.";

// Only a sentence written for people is shown, never raw error text. On the Spanish page a message
// with no Spanish wording yet is replaced by the general one.
function errorMessage(data) {
  const detail = data && typeof data.detail === "string" ? data.detail : "";
  if (!detail || (uiLanguage === "es" && t(detail) === detail)) return t(GENERIC_ERROR);
  return t(detail);
}

function announce(message) {
  els.announcer.textContent = "";
  window.setTimeout(() => {
    els.announcer.textContent = message;
  }, 50);
}

function updateClientPiiBanner() {
  const scan = scanClientPii(els.questionInput.value);
  if (scan.hasPii) {
    els.piiLiveWarning.hidden = false;
    els.piiLiveText.textContent =
      `${t("On-device privacy shield spotted what looks like a")}: ${scan.labels.map(t).join(", ")}. ` +
      t("Keep personal numbers on your own device — remove them before sending.");
  } else {
    els.piiLiveWarning.hidden = true;
    els.piiLiveText.textContent = "";
  }
  return scan;
}

function showLanguageHelp(language) {
  const open = LANGUAGES.filter((l) => l.available);
  const text = language.available ? language.offer
    : `${language.label}: ${t("Not available yet. Demistify is available in:")} ${open.map((l) => l.label).join(", ")}.`;
  const content = [`${text} `];
  if (language.available && language.code !== uiLanguage) {
    const go = document.createElement("button");
    go.type = "button";
    go.className = "btn btn-primary btn-small";
    go.textContent = language.label;
    go.addEventListener("click", () => {
      safeStorageSet(LANG_KEY, language.code);
      window.location.reload();
    });
    content.push(go);
  }
  showError(...content);
}

function getSelectedJurisdiction() {
  const checked = els.form.querySelector('input[name="jurisdiction"]:checked');
  // "legal:housing" and the other everyday groups all search the legal guides
  return checked ? checked.value.split(":")[0] : "both";
}

function setSelectedJurisdiction(value) {
  const radio = els.form.querySelector(`input[name="jurisdiction"][value="${value}"]`);
  if (radio) radio.checked = true;
}

function simpleHash(text) {
  let h = 0;
  for (let i = 0; i < text.length; i += 1) {
    h = (Math.imul(31, h) + text.charCodeAt(i)) | 0;
  }
  return String(Math.abs(h));
}

function safeStorageGet(key, fallback) {
  try {
    const val = window.localStorage.getItem(key);
    return val === null ? fallback : val;
  } catch {
    return fallback;
  }
}

function safeStorageSet(key, value) {
  try {
    window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

function loadSavedAnswers() {
  try {
    const raw = safeStorageGet(STORAGE_KEYS.savedAnswers, "[]");
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed)
      ? parsed.filter((x) => x && typeof x.question === "string" && x.result && typeof x.result === "object") : [];
  } catch {
    return [];
  }
}

function renderSavedAnswers() {
  const items = loadSavedAnswers();
  els.savedList.replaceChildren();
  els.savedEmpty.hidden = items.length > 0;

  for (const item of items) {
    const card = document.createElement("div");
    card.className = "saved-item";

    const loadBtn = document.createElement("button");
    loadBtn.type = "button";
    loadBtn.className = "saved-item-btn";
    loadBtn.textContent = item.question;
    loadBtn.addEventListener("click", () => {
      if (isSubmitting) return; // the answer on its way would appear under this question
      currentQuestion = item.question;
      currentResult = item.result;
      els.questionInput.value = item.question;
      renderAnswer(item.question, item.result, true);
      announce(t("Loaded saved explanation from this device."));
    });

    const meta = document.createElement("div");
    meta.className = "saved-item-meta";

    const dateSpan = document.createElement("span");
    dateSpan.textContent = item.savedAtLabel || t("Saved locally");

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-ghost btn-small";
    delBtn.textContent = t("Remove");
    delBtn.setAttribute("aria-label", `${t("Remove")}: ${item.question}`);
    delBtn.addEventListener("click", () => {
      const next = loadSavedAnswers().filter((x) => x.id !== item.id);
      safeStorageSet(STORAGE_KEYS.savedAnswers, JSON.stringify(next));
      renderSavedAnswers();
      announce(t("Removed saved explanation from this device."));
    });

    meta.append(dateSpan, delBtn);
    card.append(loadBtn, meta);
    els.savedList.append(card);
  }
}

// Show the crisis lines with every number as a link that calls it. Built from text nodes only.
function renderCrisis(text) {
  els.crisisBanner.hidden = !text;
  els.crisisBanner.replaceChildren();
  if (!text) return;
  const dial = { "988": "988", "911": "911", "9-1-1": "911" };
  for (const part of text.split(/(\b988\b|\b911\b|\b9-1-1\b|800-799-7233|1\.800\.799\.SAFE \(7233\))/)) {
    const number = dial[part] || (/7233/.test(part) && part.length < 30 ? "18007997233" : "");
    if (!number) {
      els.crisisBanner.append(part);
      continue;
    }
    const link = document.createElement("a");
    link.href = `tel:${number}`;
    link.textContent = part;
    els.crisisBanner.append(link);
  }
}

function renderAnswer(question, data, moveFocus = true) {
  els.errorBanner.hidden = true;
  els.answerPanel.hidden = false;
  document.getElementById("answer-empty").hidden = true;
  showTab("answer");
  document.getElementById("view-answer").scrollTop = 0;

  const statusMap = {
    answered: { text: "Grounded in Official Docs", cls: "pill pill-safe" },
    abstained: { text: "Out of Scope / Not Indexed", cls: "pill pill-warn" },
    refused: { text: "Guardrail Refusal", cls: "pill pill-danger" },
    blocked_pii: { text: "Stopped for Your Privacy", cls: "pill pill-danger" },
  };
  const badge = statusMap[data.status] || { text: data.status, cls: "pill pill-warn" };
  const otherLanguage = data.answer_language || "";
  if (data.intent_category === "unsupported_language") badge.text = "English Only for Now";
  badge.text = t(badge.text);
  els.answerStatusPill.textContent = badge.text;
  els.answerStatusPill.className = badge.cls;
  // "Out of scope" would be a cruel label for someone asking for help
  els.answerStatusPill.hidden = data.status === "crisis";
  renderCrisis(data.crisis_notice || "");

  if (data.framing_notice) {
    els.framingBanner.hidden = false;
    els.framingBanner.textContent = data.framing_notice;
  } else {
    els.framingBanner.hidden = true;
  }

  if (data.pii_warning) {
    els.piiBanner.hidden = false;
    els.piiBanner.textContent = data.pii_warning;
  } else {
    els.piiBanner.hidden = true;
  }

  els.shortAnswerText.textContent = data.short_answer || "";
  document.getElementById("short-answer-section").hidden = !data.short_answer;
  // Lets screen readers pronounce the message correctly
  els.shortAnswerText.lang = otherLanguage || "en";
  els.answerPanel.lang = otherLanguage === "es" ? "es" : "en";

  // Plain-English steps
  const steps = Array.isArray(data.plain_english_steps) ? data.plain_english_steps : [];
  els.stepsList.replaceChildren();
  els.stepsSection.hidden = steps.length === 0;
  for (const step of steps) {
    const li = document.createElement("li");
    li.textContent = step;
    els.stepsList.append(li);
  }

  // Jargon translator
  const glossary = Array.isArray(data.jargon_glossary) ? data.jargon_glossary : [];
  els.jargonList.replaceChildren();
  els.jargonSection.hidden = glossary.length === 0;
  for (const entry of glossary) {
    const wrapper = document.createElement("div");
    wrapper.className = "jargon-card";
    const dt = document.createElement("dt");
    dt.textContent = entry.term || "";
    const dd = document.createElement("dd");
    dd.textContent = entry.plain_meaning || "";
    wrapper.append(dt, dd);
    els.jargonList.append(wrapper);
  }

  // Watch out for
  const watchouts = Array.isArray(data.watch_out_for) ? data.watch_out_for : [];
  els.watchoutList.replaceChildren();
  els.watchoutSection.hidden = watchouts.length === 0;
  for (const item of watchouts) {
    const li = document.createElement("li");
    li.textContent = item;
    els.watchoutList.append(li);
  }

  // Private on-device action checklist (no <ul> around checkboxes per accessibility guide)
  const checklist = Array.isArray(data.action_checklist) ? data.action_checklist : [];
  els.checklistItems.replaceChildren();
  els.checklistSection.hidden = checklist.length === 0;
  const checkKey = STORAGE_KEYS.checklistPrefix + simpleHash(question);
  let checkedState = {};
  try {
    checkedState = JSON.parse(safeStorageGet(checkKey, "{}")) || {};
  } catch {
    checkedState = {};
  }
  // Each tick is saved with the words of its step. The same question can come back with other steps,
  // and a tick saved by position would mark a step nobody has done. Ticks on steps that are not in
  // this answer are kept: a saved answer can still show them. Old ticks saved by position are dropped.
  const ticked = new Set(Object.keys(checkedState).filter((step) => checkedState[step] === true && !/^\d+$/.test(step)));

  checklist.forEach((itemText, idx) => {
    const id = `chk-${idx}`;
    const label = document.createElement("label");
    label.className = "check-row";
    label.setAttribute("for", id);

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.id = id;
    checkbox.checked = ticked.has(itemText);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) ticked.add(itemText);
      else ticked.delete(itemText);
      safeStorageSet(checkKey, JSON.stringify(Object.fromEntries([...ticked].map((step) => [step, true]))));
    });

    const textSpan = document.createElement("span");
    textSpan.textContent = itemText;

    label.append(checkbox, textSpan);
    els.checklistItems.append(label);
  });

  // Official citations (<details> + <figure><blockquote cite=...><figcaption><cite>)
  const citations = Array.isArray(data.citations) ? data.citations : [];
  els.citationsList.replaceChildren();
  els.citationsSection.hidden = citations.length === 0;

  for (const cit of citations) {
    const details = document.createElement("details");
    details.className = "citation-details";

    const summary = document.createElement("summary");
    const pagePart = cit.page_number ? ` (Page ${cit.page_number})` : "";
    summary.textContent = `${cit.document_title || cit.filename}${pagePart} — ${cit.agency || ""}`;

    const figure = document.createElement("figure");
    figure.className = "citation-figure";

    const quote = document.createElement("blockquote");
    if (cit.official_url) quote.setAttribute("cite", cit.official_url);
    const quoteP = document.createElement("p");
    quoteP.textContent = cit.quote_summary || cit.official_excerpt || "";
    quote.append(quoteP);

    const caption = document.createElement("figcaption");
    const citeEl = document.createElement("cite");
    citeEl.textContent = cit.document_title || cit.filename || "Official Publication";
    caption.append(`${t("Source")}: `, citeEl, " ");

    if (cit.official_url && /^https?:\/\//i.test(cit.official_url)) {
      const link = document.createElement("a");
      link.href = cit.official_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = `${t("Open official document")}: ${cit.agency || ""}`;
      caption.append("· ", link);
    }

    figure.append(quote, caption);
    details.append(summary, figure);
    els.citationsList.append(details);
  }

  // Official free help links
  const resources = Array.isArray(data.official_resources) ? data.official_resources : [];
  els.resourcesList.replaceChildren();
  for (const res of resources) {
    const li = document.createElement("li");
    const a = document.createElement("a");
    if (res.url && /^https?:\/\//i.test(res.url)) {
      a.href = res.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
    a.textContent = res.name || "Official Resource";
    li.append(a, res.description ? ` — ${res.description}` : "");
    els.resourcesList.append(li);
  }

  els.disclaimerBox.textContent = data.disclaimer || "";
  // The page title never holds the question: browsers save titles in their history

  if (moveFocus) {
    (data.crisis_notice ? els.crisisBanner : els.answerHeading).focus();
  }
}

async function submitQuestion(event) {
  event.preventDefault();
  if (isSubmitting) return;

  const rawQuestion = els.questionInput.value.trim();
  if (rawQuestion.length < 3) {
    showError(t("Please type a short question about a government rule first."));
    return;
  }

  const language = requestedLanguage(rawQuestion);
  if (language) {
    showLanguageHelp(language);
    return;
  }

  // On-device PII shield: block high-risk IDs BEFORE leaving the browser
  const piiCheck = updateClientPiiBanner();
  if (piiCheck.hasHighRisk) {
    hideAnswer();
    els.errorBanner.hidden = true;
    els.scrubPiiBtn.focus();
    return;
  }

  const payloadQuestion = piiCheck.hasPii ? piiCheck.scrubbed : rawQuestion;
  const jurisdiction = getSelectedJurisdiction();

  showTab("answer");
  hideAnswer();
  isSubmitting = true;
  const clearedBefore = timesCleared; // an answer that arrives after "Clear Everything" is not shown
  els.submitBtn.setAttribute("aria-disabled", "true");
  els.loading.hidden = false;
  els.errorBanner.hidden = true;

  try {
    let resp;
    try {
      resp = await fetch("/v1/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: payloadQuestion,
          jurisdiction,
          pii_mode: "block",
          language: uiLanguage,
        }),
      });
    } catch {
      if (timesCleared === clearedBefore) showError(t("Could not reach Demistify right now."));
      return;
    }
    const data = await resp.json().catch(() => null); // a crash or a timeout is not JSON
    if (timesCleared !== clearedBefore) return;
    if (!resp.ok || !data || typeof data.status !== "string") {
      showError(errorMessage(resp.ok ? null : data));
      return;
    }

    currentQuestion = payloadQuestion;
    currentResult = data;
    renderAnswer(payloadQuestion, data, true);
    announce(t("Plain-English answer is ready."));
  } catch {
    showError(t(GENERIC_ERROR));
  } finally {
    isSubmitting = false;
    els.submitBtn.removeAttribute("aria-disabled");
    els.loading.hidden = true;
  }
}

async function loadSourcesDialogContent() {
  els.sourcesDialogBody.textContent = t("Loading official document registry...");
  try {
    const resp = await fetch("/v1/sources");
    const data = await resp.json();
    const frag = document.createDocumentFragment();

    for (const col of data.collections || []) {
      const section = document.createElement("section");
      const h2 = document.createElement("h2");
      h2.textContent = `${col.agency || col.prefix} (${col.jurisdiction || ""})`;
      const status = document.createElement("p");
      status.className = "muted-note";
      status.textContent = `Status: ${col.status} · ${col.document_count} ${t("official files")}`;

      section.append(h2, status);
      if (Array.isArray(col.documents) && col.documents.length > 0) {
        const ul = document.createElement("ul");
        for (const doc of col.documents) {
          const li = document.createElement("li");
          li.textContent = doc.title || doc.filename;
          ul.append(li);
        }
        section.append(ul);
      }
      frag.append(section);
    }

    els.sourcesDialogBody.replaceChildren(frag);
  } catch {
    els.sourcesDialogBody.textContent = t("Could not load the source registry right now.");
  }
}

// Progressive-enhancement fallback for closedby="any" on browsers without native support
function installClosedByFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const isOutside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = isOutside(e, dialog);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && isOutside(e, dialog)) dialog.close();
    });
  }
}

function init() {
  // First, so that nothing that goes wrong below can make the browser submit the form by itself
  els.form.addEventListener("submit", submitQuestion);
  installClosedByFallback();

  document.addEventListener("click", (e) => {
    const tab = e.target.closest('[role="tab"], [data-tab]');
    if (tab) showTab(tab.dataset.tab || tab.id.slice(4));
  });
  document.addEventListener("keydown", (e) => {
    if (!e.target.closest('[role="tab"]') || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const testersOnly = document.documentElement.dataset.testerTabs === "off";
    const tabs = [...document.querySelectorAll('[role="tab"]')]
      .filter((tab) => !(testersOnly && tab.classList.contains("tester-only")));
    const now = tabs.indexOf(e.target.closest('[role="tab"]'));
    const next = {
      ArrowRight: (now + 1) % tabs.length,
      ArrowLeft: (now - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    showTab(tabs[next].id.slice(4));
    tabs[next].focus();
  });
  for (const link of document.querySelectorAll(".jump-links a")) {
    link.addEventListener("click", (e) => {
      e.preventDefault(); // keep the page still; scroll only the answer
      document.querySelector(link.getAttribute("href")).scrollIntoView({ block: "start" });
    });
  }

  // Restore local-only scratchpad & saved answers
  els.scratchpad.value = safeStorageGet(STORAGE_KEYS.scratchpad, "");
  renderSavedAnswers();

  els.scratchpad.addEventListener("input", () => {
    const kept = safeStorageSet(STORAGE_KEYS.scratchpad, els.scratchpad.value);
    els.scratchpadStatus.textContent = kept ? t("Saved privately on this device.") : "";
  });

  els.questionInput.addEventListener("input", updateClientPiiBanner);

  els.scrubPiiBtn.addEventListener("click", () => {
    const scan = scanClientPii(els.questionInput.value);
    els.questionInput.value = scan.scrubbed;
    updateClientPiiBanner();
    els.questionInput.focus();
    announce(t("Personal numbers removed from your question."));
  });

  els.starterContainer.addEventListener("click", (e) => {
    const btn = e.target.closest("button.chip-btn");
    if (!btn || isSubmitting) return; // the box must keep showing the question being answered
    const jur = btn.getAttribute("data-jur");
    if (jur) setSelectedJurisdiction(jur);
    els.questionInput.value = btn.textContent.trim();
    updateClientPiiBanner();
    els.form.requestSubmit();
  });

  els.saveAnswerBtn.addEventListener("click", () => {
    if (!currentResult || !currentQuestion) return;
    const saved = loadSavedAnswers();
    const id = simpleHash(currentQuestion);
    const filtered = saved.filter((x) => x.id !== id);
    filtered.unshift({
      id,
      question: currentQuestion,
      result: currentResult,
      savedAtLabel: new Date().toLocaleDateString(),
    });
    const kept = safeStorageSet(STORAGE_KEYS.savedAnswers, JSON.stringify(filtered.slice(0, 20)));
    renderSavedAnswers();
    if (kept) announce(t("Saved explanation privately on this device."));
  });

  // Native <dialog> modals
  els.openSourcesBtn.addEventListener("click", () => {
    loadSourcesDialogContent();
    els.sourcesDialog.showModal();
  });

  els.openPrivacyBtn.addEventListener("click", () => {
    els.privacyDialog.showModal();
  });

  els.openClearBtn.addEventListener("click", () => {
    els.clearDialog.showModal();
  });

  els.clearDialog.addEventListener("close", () => {
    const choice = els.clearDialog.returnValue;
    els.clearDialog.returnValue = "";
    if (choice === "confirm") {
      try {
        const keysToRemove = [];
        for (let i = 0; i < window.localStorage.length; i += 1) {
          const k = window.localStorage.key(i);
          if (k && k.startsWith("demistify.local.")) keysToRemove.push(k);
        }
        keysToRemove.forEach((k) => window.localStorage.removeItem(k));
      } catch {
        // Ignore storage errors in restricted browsing modes
      }
      timesCleared += 1;
      hideAnswer();
      document.getElementById("answer-empty").hidden = false;
      els.errorBanner.hidden = true;
      els.questionInput.value = "";
      updateClientPiiBanner();
      document.dispatchEvent(new CustomEvent("demistify:cleared"));
      els.scratchpad.value = "";
      els.scratchpadStatus.textContent = t("All local data cleared from this device.");
      renderSavedAnswers();
      announce(t("Cleared all local Demistify data from this device."));
    }
  });
}

init();
