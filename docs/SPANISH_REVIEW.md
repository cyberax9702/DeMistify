# Spanish that needs a person

Machine translation is not allowed on Demistify. Every Spanish line has to be written or approved by a person who is fluent. This page lists what is missing, what the Spanish page does in the meantime, and what a reviewer signs before the site opens to the public.

The Spanish *answers* are written by the model from official Spanish guides and are not translated from English. The lines below are the site's own words.

## Lines with no Spanish yet

| Where it shows | English | What Spanish readers see now |
|---|---|---|
| Above an answer about someone's own case | General Rules Only: Demistify can't tell you what to do in your own case, so here is an explanation of the official rules. The free help below can look at your situation. | Two sentences of the existing disclaimer |
| Tax question about a year the Spanish guides don't cover | Demistify's Spanish tax guides are for 2025 only, so it can't answer for another year. | "No encontré esto en las guías oficiales en español..." with a link to the IRS page, which is in English |
| Tax question with no year | This answer uses the 2025 forms. | No notice |
| Benefits question that turns on immigration status | Benefit rules that depend on immigration status are changing, and a wrong answer could affect someone's case, so Demistify doesn't explain them. The free help below can look at the situation. | "No encontré esto en las guías oficiales en español..." with links to free legal help |
| Refusing to help with identity theft | Demistify can't help with tricking people or using someone else's identity. If someone did this to you, I can explain the official steps to report it and recover. | The refusal about hiding income and false documents |
| One visitor's daily limit | You've reached today's limit for this free public service. Please try again tomorrow. For help today, call 211. | "Hubo un problema al buscar las reglas oficiales." |
| The site's daily limit | This free service has answered as many questions as it can today. Please try again tomorrow. For help today, call 211. | "Hubo un problema al buscar las reglas oficiales." |
| Feedback tab | You can edit or remove your own from the browser you wrote them in. | The English sentence |
| Privacy Promise | What Google handles: Your question is sent to Google Cloud to find the answer. Google's hosting records that a visit happened, which can include your IP address, but not what you asked. | The English sentence |
| Clear Device Data | It also clears the question and answer on the screen, your language choice, your tester code, and the codes that let you edit your own feedback. | The English sentence |
| Read aloud by screen readers | Primary (the buttons at the top) | Nothing is read |
| Read aloud by screen readers | Views (the tabs) | Nothing is read |
| Read aloud by screen readers | Jump to part of the answer | Nothing is read |
| Topic choice | Debt, Medical Bills & Scams | "Deudas y cuentas médicas", which leaves out scams |
| Example question | What are the new Medi-Cal work rules? | Hidden |
| Example question | What can I do if I paid a scammer? | Hidden |
| Test scenarios C1, C2, C3, M1, M2, M3 and S3 | The "What to check" text in `public/assets/scenarios.json` | The English text |

To add a line, put it in `public/assets/i18n.js` (page text and error messages) or `src/demistify/spanish.py` (answers and notices). A test checks that `GENERAL_RULES` in `spanish.py` only repeats the disclaimer: change that test when a person writes a better one.

## To read and approve before launch

Write the reviewer's name and the date when each is done.

| What | Reviewer | Date |
|---|---|---|
| All Spanish page text in `public/assets/i18n.js` (scenario E1) | | |
| The notices, refusals and disclaimer in `src/demistify/spanish.py` (scenario E2) | | |
| The Feedback, Test scenarios and My notes tabs (scenario E3) | | |
| Two sentences that were shortened, not rewritten: the one about who can read feedback, and `PRIVACY` | | |
| The message for unsupported languages in `src/demistify/language.py` | | |
| The EEOC page `es-eeoc-cargo.html`: complete, but some sentences read oddly. Keep it or take it off the list | | |
| The courts' wage garnishment page `es-cortes-embargo.html`: its steps are in English | | |
| The CFPB garnishment page `es-cfpb-embargo.html`: on December 26, 2026 the Spanish address returned English text. The loader now refuses it if that happens | | |
