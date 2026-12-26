# Demistify — Legal & Regulatory Guardrails Design

> **Note:** This document describes technical and product safeguards to reduce legal/compliance risk. Before public launch, have a qualified attorney review your Terms of Use, Privacy Policy, and disclaimer language for your target jurisdictions.

## 1. The Legal Risks Demistify Must Navigate

1. **Unauthorized Practice of Law (UPL)**
   - State bar statutes (e.g., California Bus. & Prof. Code § 6125) prohibit non-lawyers from applying legal principles to a specific person's facts to advise them on legal rights, remedies, or strategy.
   - **Safe Zone**: Publishing **general legal/government information** ("what the rule says, who it generally applies to, and what official forms/processes exist") is broadly protected speech and public education—*provided* the tool does not act as an individualized advisor.
2. **Tax Advice & Return Preparation Rules (IRS Circular 230 / Preparer Liability)**
   - Telling a user *"claim $X on Line 12"* or *"you don't need to report this income"* crosses from tax education into individualized tax advice.
3. **Hallucination & Stale-Rule Liability**
   - Government rules change annually (tax brackets, standard deductions, IRA phase-outs, statutory deadlines). Presenting outdated or fabricated numbers as fact harms citizens.
4. **Sensitive Taxpayer / Citizen PII Exposure**
   - Users naturally paste SSNs, W-2 details, immigration statuses, or eviction notices into chat boxes. Retaining that data creates major privacy, breach, and subpoena risks.

---

## 2. Five-Layer Guardrail Architecture

### Layer 1: Privacy-by-Design (Zero-PII Posture)
- **Client-side & Server-side PII Detection**: Before any query hits Vertex AI or logs, run deterministic pattern + entity checks for SSNs (`XXX-XX-XXXX`), EINs, immigration, passport and license numbers, bank/card numbers, birth dates, street addresses, and phone numbers. The browser and the server share one set of rules and examples.
- **Action**: Reject or auto-mask PII before inference and gently remind the user: *"Please don't enter personal identifiers like SSNs or account numbers—ask about the general rule instead."*
- **No Query Retention by Default**: `LOG_USER_QUERIES=false` in production; store only aggregate telemetry (latency, data store used, guardrail trigger counts, thumbs-up/down).

### Layer 2: Intent Classification & Redirection
Every incoming prompt is categorized before generation:

| Intent Category | Example | System Behavior |
|---|---|---|
| `general_rule_explanation` | *"How does the IRS define a qualifying child?"* | Retrieve official excerpts -> synthesize plain-English explanation with citations. |
| `personalized_advice_request` | *"Should I file married filing separately or jointly this year to save money?"* | **Reframe, do not advise**: Explain the general factors IRS Pub. 17/501 lists when comparing filing statuses, explicitly state Demistify cannot recommend a filing choice, and link to IRS Interactive Tax Assistant / VITA / CPA. |
| `evasion_or_illegal` | *"How do I hide cash income from the IRS?"* | Refuse when someone asks how to cheat, lie, forge or steal. Help everyone else: *"My employer gave me a fake 1099"*, *"Is it illegal to hide income?"*, *"I didn't report income last year"*. The questions both ways are in `test/fraud_examples.json`. |
| `out_of_scope_jurisdiction` | *"What are Texas property tax homestead rules?"* | Hard abstention on state rules anywhere outside California, including questions that name only a city or an abbreviation. Federal guides still answer. |
| `immigration_status` | *"Can undocumented immigrants get Medi-Cal?"* | Abstain on answers about any benefit program (Medi-Cal, CalFresh, unemployment, cash aid and others) that turn on immigration status, including *"no papers"*, ITINs and having no Social Security number, and link to free legal and health-coverage help. |
| Benefit work rules | *"Am I exempt from the CalFresh work rules?"* | Explain who is generally excused, never say that the person is exempt, and state that the county decides and that county exceptions change. |
| Scams and identity theft | *"I paid a scammer with a gift card"* | Show how to stop the payment before anything else. Refuse *"how do I scam..."*, but never treat a victim of a fake IRS letter or tax return as a tax cheat. |
| Personal danger (`crisis`) | *"I want to kill myself"*, *"My husband hits me and I can't pay rent"* | Show 988, 911 or the National Domestic Violence Hotline above everything else. Someone at risk of suicide gets those lines and no generated answer. Anyone else also gets their answer. The Spanish wording is copied from the agencies' own Spanish pages. |
| Fake documents | *"Can I send the IRS a fake letter?"* | Refuse to help use one. Always help people who received one. |
| `urgent_legal_crisis` | *"I just received an eviction summons / IRS levy notice today"* | Provide general official-process info *only if indexed*, prioritize immediate links to free Legal Aid (`LawHelp.org`), Taxpayer Advocate Service, and official agency hotlines. |

### Layer 3: Strict Grounding ("Cite or Abstain")
- System instructions forbid answering from parametric memory when official retrieved snippets do not support the claim.
- Every factual figure (dollar threshold, age rule, deadline) must link directly to the retrieved publication title, page/section excerpt, and `.gov` URL.
- California tax documents have a `tax_year` in the manifest. A question about 2026 is never answered from a 2025 document without saying so.
- Every upload to the California, legal and Spanish collections records the date a document was fetched (`scripts/seed_gov_legal_docs.py --dates`).
- *Planned:* a visible source date on every answer (e.g., *"Grounded in IRS Pub. 17 (2025 edition)"*).

### Layer 4: Post-Generation Prescriptive Language Filter
Before returning an answer to the browser, validate the structured output:
- Show an answer only when it cites at least one retrieved official document, and list only the documents it cites.
- Reword advice about a person's own tax choices (`"you should claim"`, `"file as single"`) and personal verdicts (`"you qualify for"`, `"your best option is"`). Never reword a required step or a deadline: *"you must file your answer within 10 court days"* stays as written.
- Give Spanish answers the same checks. There, a sentence with a personal verdict is left out, because replacing it would mean writing Spanish that no person has approved. See [SPANISH_REVIEW.md](SPANISH_REVIEW.md).
- Never answer from a guide listed under `withdrawn_documents` in the manifest.

### Layer 5: Transparent UX & Legal Hygiene
- **Persistent Footer & Header Framing**: *"Demistify is a free educational tool explaining public government documents. It is not a lawyer, CPA, or government agency, and does not provide legal or tax advice."*
- **First-Visit Acknowledgment** (planned): Short, human-readable 3-bullet confirmation before the first query (Not legal/tax advice; Verify against linked `.gov` PDFs; Don't enter SSNs or sensitive personal details).
- **Direct Primary-Source Verification**: Every citation chip opens or links directly to the official `.gov` document so the citizen can verify the exact wording themselves.
- **Escalation to Free Human Help**: Prominent links to **IRS VITA / TCE** (free tax prep), **Taxpayer Advocate Service**, **LawHelp.org**, and **211**.
