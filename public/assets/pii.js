"use strict";

// On-device check for personal numbers. Runs in the browser before anything is sent.
// The server repeats it with the same rules in src/demistify/guardrails/pii.py. Both copies are
// tested against test/pii_examples.json, so change them together and add an example.

// One character in, one character out, so positions still match what the person typed.
function normalizeForPii(text) {
  return text
    .replace(/[\u2010-\u2015\u2212\uFE58\uFE63\uFF0D]/g, "-")
    .replace(/[\u00A0\u1680\u2000-\u200B\u202F\u205F\u2060\u3000\uFEFF]/g, " ")
    .replace(/[\uFF10-\uFF19]/g, (d) => String.fromCharCode(d.charCodeAt(0) - 0xfee0))
    .replace(/[\u2018\u2019]/g, "'");
}

const PII_GAP = "(?:\\s*(?:number|num|no|nos|card|cards|id|is|was|are|it|it's|its|the|my|a|ending|in|with|of|for|and|n[uú]mero|es|era|son|mi|de|del|la|el|#|:|,|=|\\(|\\)|-|\\.)){0,6}\\s*";
const PII_MONTH = "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)";
const PII_NOT_STREET = "(?!(?:days?|weeks?|months?|years?|hours?|minutes?|people|persons?|kids|children|percent|dollars?|bedrooms?|court|business|calendar|on|in|at|to|the|a|an|my|our|of|for|from|and|or|down|up|per|blocks?|miles?|units?|notice|times?|if|is|was|were|as|by|with)\\b)";

// keep: how many leading groups of the match to leave in place
// unless: skip the match when the words just before it fit this pattern
const PII_RULES = [
  {
    label: "Social Security / ITIN number", placeholder: "[REDACTED_SSN]", highRisk: true,
    pattern: "(?<![\\d$])\\d{3}\\s*[-.\\s]\\s*\\d{2}\\s*[-.\\s]\\s*\\d{4}(?!\\d)",
  },
  {
    label: "Social Security / ITIN number", placeholder: "[REDACTED_SSN]", highRisk: true,
    pattern: "\\b(?:ssn|ss\\s?#|ss\\s+number|social(?:\\s+security)?|(?:n[uú]mero\\s+de\\s+)?seguro\\s+social|itin)\\b[^\\d\\n]{0,40}(?:\\d[-.\\s]{0,3}){8}\\d(?![-.\\s]?\\d)",
  },
  {
    label: "Social Security / ITIN number", placeholder: "[REDACTED_SSN]", highRisk: true,
    pattern: "(?<!\\d)(?<!\\d[-.\\s])(?:\\d[-.\\s]{0,3}){8}\\d(?![-.\\s]?\\d)[^\\d\\n]{0,20}\\b(?:ssn|social|seguro\\s+social|itin)\\b",
  },
  {
    label: "EIN", placeholder: "[REDACTED_EIN]", highRisk: true,
    pattern: "\\b(?:f?ein|employer\\s+id(?:entification)?|tax\\s+id)\\b[^\\d\\n]{0,30}(?:\\d[-.\\s]{0,3}){8}\\d(?![-.\\s]?\\d)",
  },
  {
    label: "EIN", placeholder: "[REDACTED_EIN]", highRisk: true,
    pattern: "(?<![\\d-])\\d{2}-\\d{7}(?![\\d-])",
    unless: "\\b(?:case|docket|cause|index|file|matter|citation|complaint|claim|confirmation|reference|caso|expediente|causa)\\s*(?:number|num|no\\.?|#|n[uú]mero|id)?\\s*(?:is|was|es|[:#-])?\\s*$",
  },
  {
    label: "government ID number", placeholder: "[REDACTED_ID]", highRisk: true,
    pattern: "\\bA[-#]?\\s?\\d{3}[-.\\s]?\\d{3}[-.\\s]?\\d{2,3}(?!\\d)",
    caseSensitive: true,
  },
  {
    label: "government ID number", placeholder: "[REDACTED_ID]", highRisk: true,
    pattern: "\\b(?:alien(?:\\s+registration)?|a-?number|uscis|green\\s+card|n[uú]mero\\s+de\\s+extranjero)\\b" + PII_GAP + "[a-z]{0,3}[-\\s]?\\d(?:[-.\\s]?\\d){6,12}(?!\\d)|\\b(?:eac|wac|lin|src|nbc|msc|ioe|ysc)[-\\s]?\\d{10}\\b",
  },
  {
    label: "government ID number", placeholder: "[REDACTED_ID]", highRisk: true,
    pattern: "\\b(?:driver'?s?\\s+licen[sc]e|licen[sc]e|licencia(?:\\s+de\\s+(?:conducir|manejar))?|dl|passport|pasaporte)\\b" + PII_GAP + "(?=[a-z\\d]*\\d{5})[a-z]{0,2}\\d(?:[-\\s]?\\d){5,11}(?!\\d)",
  },
  {
    label: "bank or card number", placeholder: "[REDACTED_ACCOUNT]", highRisk: true,
    pattern: "\\b(?:routing|account|acct|card|cuenta|tarjeta|ruta)\\b" + PII_GAP + "(?!(?:19|20)\\d{2}[-.\\s]+(?:19|20)\\d{2}(?![-.\\s]?\\d))\\d(?:[-.\\s]{0,3}\\d){7,18}(?!\\d)",
  },
  {
    label: "bank or card number", placeholder: "[REDACTED_ACCOUNT]", highRisk: true,
    // 16-digit and 15-digit cards, then Medi-Cal card (BIC) and client numbers
    pattern: "(?<!\\d)(?!20\\d{2}[-.\\s]+20\\d{2})(?:\\d{4}[-.\\s]{0,3}){3}\\d{4}(?!\\d)|(?<!\\d)3[47]\\d{2}[-.\\s]?\\d{6}[-.\\s]?\\d{5}(?!\\d)|\\b9\\d{7}[a-z](?:\\d{5})?\\b",
  },
  {
    label: "email address", placeholder: "[REDACTED_EMAIL]", highRisk: false,
    pattern: "\\b[a-z0-9._%+-]+@[a-z0-9.-]+\\.[a-z]{2,}\\b",
  },
  {
    label: "phone number", placeholder: "[REDACTED_PHONE]", highRisk: false,
    pattern: "(?<![\\d$])(?:\\+?1[-.\\s]{0,3})?\\(?\\d{3}\\)?[-.\\s]{0,3}\\d{3}[-.\\s]{0,3}\\d{4}(?!\\d)",
  },
  {
    // The year stays: tax and benefit rules depend on age
    label: "birth date", placeholder: "[REDACTED_DATE]", highRisk: false, keep: 1,
    pattern: "(\\b(?:born|birth\\s?date|date\\s+of\\s+birth|dob|birthday|nac[ií][oó]?|nacid[oa]|nacimiento)(?![a-z])[^\\d\\n]{0,20}?)(?:\\d{1,2}[-/.]\\d{1,2}(?:[-/.]\\d{2}(?!\\d))?|" + PII_MONTH + "\\.?\\s+\\d{1,2}(?:st|nd|rd|th)?\\b|\\d{1,2}(?:\\s+de)?\\s+" + PII_MONTH + "\\b)",
  },
  {
    label: "street address", placeholder: "[REDACTED_ADDRESS]", highRisk: false,
    pattern: "(?<![\\d$,.#-])\\b\\d{1,6}\\s+(?:[nsew]\\.?\\s+|(?:north|south|east|west)\\s+)?(?:" + PII_NOT_STREET + "[a-z0-9'.-]+\\s+){1,3}(?:street|st|avenue|ave|boulevard|blvd|road|rd|lane|ln|drive|dr|parkway|pkwy|highway|hwy|terrace)\\b\\.?(?:,?\\s*(?:apt|apartment|unit|suite|ste|#)\\.?\\s*#?\\s*[a-z]?\\d*[a-z]?\\b)?|\\b(?:calle|avenida)\\s+(?:[a-z\\u00e1-\\u00fa]+\\s+){1,3}#?\\d{1,6}\\b",
  },
  {
    // These street words are everyday words too, so the name must be capitalized
    label: "street address", placeholder: "[REDACTED_ADDRESS]", highRisk: false, caseSensitive: true,
    pattern: "(?<![\\d$,.#-])\\b\\d{1,6}\\s+(?:[NSEW]\\.?\\s+)?(?:(?!(?:Days?|Weeks?|Months?|Years?|Hours?|Business|Calendar|Court|Small|People|In|On|To|The|My|A|Of|For|By|At)\\b)[A-Z][A-Za-z'.-]*\\s+){1,3}(?:Court|Ct|Circle|Cir|Way|Place|Pl|Loop|Trail|Plaza|Alley)\\b\\.?(?:,?\\s*(?:Apt|Unit|Suite|Ste|#)\\.?\\s*#?\\s*[A-Za-z]?\\d*[A-Za-z]?\\b)?",
  },
].map((rule) => ({
  ...rule,
  regex: new RegExp(rule.pattern, rule.caseSensitive ? "g" : "gi"),
  unlessRegex: rule.unless ? new RegExp(rule.unless, "i") : null,
}));

function scanClientPii(text) {
  const labels = [];
  let hasHighRisk = false;
  let scrubbed = normalizeForPii(text);

  for (const rule of PII_RULES) {
    let found = false;
    scrubbed = scrubbed.replace(rule.regex, (match, ...args) => {
      const groups = rule.keep || 0;
      const offset = args[args.length - 2];
      const whole = args[args.length - 1];
      if (rule.unlessRegex && rule.unlessRegex.test(whole.slice(Math.max(0, offset - 40), offset))) {
        return match;
      }
      found = true;
      return (groups ? args[0] : "") + rule.placeholder;
    });
    if (found) {
      if (!labels.includes(rule.label)) labels.push(rule.label);
      if (rule.highRisk) hasHighRisk = true;
    }
  }
  const hasPii = labels.length > 0;
  return { hasPii, hasHighRisk, labels, scrubbed: hasPii ? scrubbed : text };
}
