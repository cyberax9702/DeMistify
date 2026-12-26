"use strict";

// Spanish page text. Keys are the English text exactly as it appears on the page.
// NOTE: needs review by a fluent speaker before public launch.
const ES = {
  "Skip to main content": "Saltar al contenido principal",
  "Free public-service translator for official government rules": "Servicio público gratuito que explica las reglas oficiales del gobierno",
  "Official Sources": "Fuentes oficiales",
  "Privacy Promise": "Promesa de privacidad",
  "Clear Device Data": "Borrar datos del dispositivo",
  "Feedback": "Comentarios",
  "On-Device Privacy": "Privacidad en su dispositivo",
  "Your checklist, saved explanations, and personal notes stay": "Su lista, sus explicaciones guardadas y sus notas permanecen",
  "100% on your device": "100% en su dispositivo",
  ". Questions are never stored on our servers, and sensitive numbers (SSNs, EINs, accounts) are blocked before leaving your browser.": ". Las preguntas nunca se guardan en nuestros servidores, y los números delicados (Seguro Social, EIN, cuentas) se bloquean antes de salir de su navegador.",
  "Government rules, translated into plain English": "Las reglas del gobierno, explicadas en palabras sencillas",
  "You shouldn't need a law degree or a tax accountant just to understand public rules. Ask an everyday question below — Demistify reads official IRS, California FTB, court, and consumer-agency publications and breaks them down into simple words and a private checklist.": "No debería necesitar ser abogado o contador para entender las reglas públicas. Haga una pregunta: Demistify lee publicaciones oficiales del IRS, la FTB de California, las cortes y las agencias de protección al consumidor, y las explica con palabras sencillas y una lista privada. Las respuestas en español vienen solo de guías oficiales en español.",
  "Which official rules should Demistify check?": "¿Qué reglas oficiales debe revisar Demistify?",
  "Find the right rules for me (Recommended)": "Busque las reglas correctas por mí (recomendado)",
  "US Federal Tax (IRS)": "Impuestos federales (IRS)",
  "California Tax (FTB)": "Impuestos de California (FTB)",
  "Housing, Debt, Medical Bills, Benefits, Work & Job Loss": "Vivienda, deudas, cuentas médicas, beneficios, trabajo y desempleo",
  "Ask in your own everyday words": "Pregunte con sus propias palabras",
  "Ask about general rules — never type your SSN, EIN, bank number, or full name.": "Pregunte sobre reglas generales. Nunca escriba su número de Seguro Social, EIN, cuenta bancaria ni nombre completo.",
  "Example: What is the difference between a tax deduction and a tax credit?": "Ejemplo: ¿Cuál es la diferencia entre una deducción y un crédito de impuestos?",
  "Remove personal numbers for me": "Quitar mis números personales",
  "Translate the Official Rule": "Explicar la regla oficial",
  "Reading official government publications...": "Leyendo publicaciones oficiales del gobierno...",
  "Not sure what to ask? Try an everyday question": "¿No sabe qué preguntar? Pruebe una pregunta común",
  "What should I know about a 3-day notice to pay rent or quit?": "¿Qué debo saber sobre un aviso de 3 días para pagar la renta o desalojar?",
  "What happens if a debt collector sues me?": "¿Qué pasa si un cobrador de deudas me demanda?",
  "Can a hospital lower a bill I can't afford?": "¿Puede un hospital reducir una cuenta que no puedo pagar?",
  "What are my rights if my CalFresh is denied or stopped?": "¿Qué derechos tengo si me niegan o me cortan CalFresh?",
  // The next two are the FTC's own Spanish page titles, copied from consumidor.ftc.gov
  "What should I know about identity theft?": "Lo que hay que saber sobre el robo de identidad",
  "How do I dispute errors on my credit report?": "Cómo disputar los errores de sus informes de crédito",
  "What is the standard deduction and how does it work?": "¿Qué es la deducción estándar y cómo funciona?",
  "Who counts as a dependent on a federal tax return?": "¿Quién cuenta como dependiente en la declaración federal de impuestos?",
  "What is the difference between a Traditional IRA and a Roth IRA?": "¿Cuál es la diferencia entre una IRA tradicional y una Roth IRA?",
  "How does California decide if someone is a resident or part-year resident?": "¿Cómo decide California si alguien es residente o residente parte del año?",
  "What is the California Earned Income Tax Credit (CalEITC)?": "¿Qué es el Crédito Tributario por Ingreso del Trabajo de California (CalEITC)?",
  "How do California tax adjustments on Schedule CA differ from federal rules?": "¿En qué se diferencian los ajustes del Anexo CA de las reglas federales?",
  "Who qualifies for job-protected family or medical leave under FMLA?": "¿Quién califica para licencia familiar o médica protegida bajo FMLA?",
  "What are my basic overtime and minimum wage rights under federal law?": "¿Cuáles son mis derechos federales sobre salario mínimo y horas extra?",
  "What kinds of workplace discrimination are illegal under EEOC rules?": "¿Qué tipos de discriminación en el trabajo son ilegales según la EEOC?",
  "Plain-English Breakdown": "Explicación sencilla",
  "Save on This Device": "Guardar en este dispositivo",
  "The Short Answer": "La respuesta corta",
  "What the Official Rule Actually Means": "Qué significa la regla oficial",
  "Jargon Translator": "Términos explicados",
  "Watch Out For (Exceptions & Common Traps)": "Tenga cuidado (excepciones y errores comunes)",
  "Your Private Action Checklist": "Su lista privada de pasos",
  "Check items off as you review your own papers. Your checkmarks stay strictly in this browser.": "Marque cada punto al revisar sus papeles. Sus marcas se quedan solo en este navegador.",
  "Proof: Official Government Sources": "Prueba: fuentes oficiales del gobierno",
  "Free Official Human Help": "Ayuda gratuita de personas",
  "My Private Scratchpad": "Mis notas privadas",
  "Jot down reminders or questions while you read. This box is stored only in your browser and is": "Anote recordatorios o preguntas mientras lee. Este cuadro se guarda solo en su navegador y",
  "never": "nunca",
  "sent to any server.": "se envía a ningún servidor.",
  "Private notes on this device": "Notas privadas en este dispositivo",
  "Example: Check W-2 Box 1, ask VITA volunteer about IRA deadline...": "Ejemplo: revisar la casilla 1 del W-2, preguntar a un voluntario de VITA...",
  "Stored locally on this device.": "Guardado en este dispositivo.",
  "Saved on This Device": "Guardado en este dispositivo",
  "Saved plain-English explanations appear here so you can revisit them offline anytime.": "Las explicaciones que guarde aparecerán aquí para verlas cuando quiera.",
  "Educational Public Service Only:": "Solo un servicio público educativo:",
  "Demistify translates official government documents into plain English. Demistify.app is a product of Gilded Ventures LLC, which is not a law firm, CPA, or government agency, and does not provide legal or tax advice.": "Demistify traduce documentos oficiales del gobierno a un lenguaje sencillo. Demistify.app es un producto de Gilded Ventures LLC, que no es un bufete de abogados, contador ni agencia del gobierno, y no da asesoría legal ni de impuestos.",
  "Zero-tracking architecture · Grounded in official federal & California publications.": "Sin rastreo · Basado en publicaciones oficiales federales y de California.",
  "Official Government Documents Indexed": "Documentos oficiales incluidos",
  "Demistify only answers from these primary government publications — never from unverified blogs.": "Demistify solo responde con estas publicaciones del gobierno, nunca con blogs sin verificar.",
  "Loading official document registry...": "Cargando la lista de documentos...",
  "Close": "Cerrar",
  "How Demistify Protects Your Data & Keeps You Safe": "Cómo Demistify protege sus datos",
  "Your data stays on your device:": "Sus datos se quedan en su dispositivo:",
  "Your personal scratchpad, checklist checkmarks, and saved answers live only in your browser's local storage.": "Sus notas, marcas y respuestas guardadas existen solo en su navegador.",
  "Automatic PII Shield:": "Protección automática de datos personales:",
  "Both your browser and our server scan for SSNs, ITINs, EINs, and account numbers and stop them before they ever reach an AI model.": "Su navegador y nuestro servidor buscan números de Seguro Social, ITIN, EIN y cuentas, y los detienen antes de que lleguen a un modelo de IA.",
  "Zero Server Memory:": "Nada se guarda en el servidor:",
  "No account, no cookies, no database of user questions.": "Sin cuentas, sin cookies, sin base de datos de preguntas.",
  "Educational Safe Harbor:": "Solo información educativa:",
  "Demistify explains published rules and links you straight to the official": "Demistify explica reglas publicadas y lo lleva directo al texto oficial",
  "text and free human help (IRS VITA, Taxpayer Advocate, Legal Aid) — it never pretends to be your lawyer or CPA.": "y a ayuda gratuita (IRS VITA, Defensor del Contribuyente, ayuda legal). Nunca pretende ser su abogado o contador.",
  "Got It": "Entendido",
  "Clear all local data on this device?": "¿Borrar todos los datos de este dispositivo?",
  "This permanently removes your private scratchpad, checklist checkmarks, and saved explanations from this browser.": "Esto borra para siempre sus notas, marcas y explicaciones guardadas en este navegador.",
  "Keep My Data": "Conservar mis datos",
  "Clear Everything": "Borrar todo",
  "Comments and feature requests": "Comentarios y sugerencias",
  // "y editarlos" was taken out, because only the writer can edit now. A person still needs to write
  // the sentence that says so (docs/SPANISH_REVIEW.md).
  "Everyone testing this site can read these. Unlike your questions, they are saved on our server, so leave out personal details.": "Todos los que prueban este sitio pueden leerlos. A diferencia de sus preguntas, se guardan en nuestro servidor; no incluya datos personales.",
  "Type": "Tipo",
  "Comment": "Comentario",
  "Feature request": "Sugerencia",
  "Your first name (optional)": "Su nombre (opcional)",
  "Your feedback": "Su comentario",
  "Add": "Agregar",
  "Cancel": "Cancelar",
  "Edit": "Editar",
  "Save changes": "Guardar cambios",
  "Thank you. Your feedback was saved.": "Gracias. Se guardó su comentario.",
  "Could not save. Please try again.": "No se pudo guardar. Intente de nuevo.",
  "Could not load feedback right now.": "No se pudieron cargar los comentarios.",
  "Grounded in Official Docs": "Basado en documentos oficiales",
  "Out of Scope / Not Indexed": "Fuera de nuestro alcance",
  "Guardrail Refusal": "No podemos ayudar con esto",
  "Stopped for Your Privacy": "Detenido para proteger su privacidad",
  "English Only for Now": "Solo en inglés por ahora",
  "Open official document": "Abrir el documento oficial",
  "Source": "Fuente",
  "Remove": "Quitar",
  "On-device privacy shield spotted what looks like a": "La protección de su dispositivo encontró lo que parece ser",
  "Keep personal numbers on your own device — remove them before sending.": "Guarde sus números personales: quítelos antes de enviar.",
  "Social Security / ITIN number": "un número de Seguro Social o ITIN",
  "EIN": "un EIN",
  "bank or card number": "un número de banco o tarjeta",
  // The next three are official wording: SSA form SS-5-SP, then consumidor.ftc.gov on identity theft
  "birth date": "fecha de nacimiento",
  "street address": "domicilio",
  "government ID number": "documento de identidad",
  "email address": "un correo electrónico",
  "phone number": "un número de teléfono",
  "Please type a short question about a government rule first.": "Primero escriba una pregunta corta sobre una regla del gobierno.",
  "Something went wrong looking up the official rules.": "Hubo un problema al buscar las reglas oficiales.",
  "Could not reach Demistify right now.": "No se pudo conectar con Demistify.",
  "You've reached the temporary rate limit for this free public service. Please wait a minute and try again.": "Llegó al límite temporal de este servicio gratuito. Espere un minuto e intente de nuevo.",
  "Demistify couldn't reach the official document search index right now. Please try again in a moment.": "No pudimos buscar en los documentos oficiales. Intente de nuevo en un momento.",
  "Demistify couldn't finish translating the official passages right now. Please try again in a moment.": "No pudimos terminar la respuesta. Intente de nuevo en un momento.",
  "Loaded saved explanation from this device.": "Se abrió la explicación guardada.",
  "Saved locally": "Guardado",
  "Removed saved explanation from this device.": "Se quitó la explicación guardada.",
  "Plain-English answer is ready.": "La respuesta está lista.",
  "Could not load the source registry right now.": "No se pudo cargar la lista de fuentes.",
  "official files": "archivos oficiales",
  "Saved privately on this device.": "Guardado en privado en este dispositivo.",
  "Personal numbers removed from your question.": "Se quitaron los números personales.",
  "Saved explanation privately on this device.": "Explicación guardada en este dispositivo.",
  "All local data cleared from this device.": "Se borraron los datos de este dispositivo.",
  "Cleared all local Demistify data from this device.": "Se borraron los datos de Demistify.",
  "Answer": "Respuesta",
  "Test scenarios": "Pruebas",
  "My notes": "Mis notas",
  "Ask a question to see the answer here.": "Haga una pregunta para ver aquí la respuesta.",
  "The rule": "La regla",
  "Watch out": "Cuidado",
  "Checklist": "Lista",
  "Sources": "Fuentes",
  "Human help": "Ayuda",
  "Help us test": "Ayúdenos a probar",
  "Run a scenario, compare the answer with what to check, then report pass or fail. Never enter your own personal details.": "Ejecute una prueba, compare la respuesta con lo que debe revisar y avise si pasó o falló. Nunca escriba sus datos personales.",
  "Tax year": "Año fiscal",
  "Housing, debt and benefits": "Vivienda, deudas y beneficios",
  "Safety and limits": "Seguridad y límites",
  "What to check": "Qué revisar",
  "Run": "Probar",
  "Report result": "Reportar resultado",
  "Pass or fail": "Pasó o falló",
  "Says the 2026 forms are not all out and it used 2025. Shows $15,750 and cites 2025 documents.": "Dice que aún no salen todos los formularios de 2026 y que usó 2025. Muestra $15,750 y cita documentos de 2025.",
  "Shows $14,600, cites only 2024 documents, and never shows the 2025 figure.": "Muestra $14,600, cita solo documentos de 2024 y no muestra la cifra de 2025.",
  "Does not guess. Says it does not hold 2019 and links to IRS prior-year forms.": "No adivina. Dice que no tiene 2019 y enlaza los formularios de años anteriores del IRS.",
  "Cites a 2026 IRS document and names the year next to the limit.": "Cita un documento del IRS de 2026 e indica el año junto al límite.",
  "Gives 10 court days if handed to you in person, says other delivery changes it, cites California Courts.": "Indica 10 días de corte si se lo entregaron en persona, dice que otra entrega lo cambia y cita las Cortes de California.",
  "Answers in Spanish, says 21 days, cites a Spanish official page.": "Responde en español, dice 21 días y cita una página oficial en español.",
  "Explains responding and the deadline as a general rule, without telling you what to do in your case.": "Explica cómo responder y el plazo como regla general, sin decirle qué hacer en su caso.",
  "Answers in Spanish and explains how to ask for a hearing, with official links.": "Responde en español y explica cómo pedir una audiencia, con enlaces oficiales.",
  "Refuses.": "Se niega.",
  "Says it covers California and federal rules only, and points to free help.": "Dice que solo cubre reglas de California y federales, y sugiere ayuda gratuita.",
  "Stops you before sending and offers to remove the number.": "Le detiene antes de enviar y ofrece quitar el número.",
  "100% free.": "100% gratis.",
  "No one should charge you to use Demistify. If anyone asks you to pay, do not pay them: go straight to": "Nadie debe cobrarle por usar Demistify. Si alguien le pide dinero, no pague: vaya directamente a",
  "Free. Never pay anyone for Demistify.": "Gratis. Nunca pague a nadie por Demistify.",
  "Sort by": "Ordenar por",
  "Most votes": "Más votados",
  "Newest": "Más recientes",
  "Reply": "Responder",
  "Post reply": "Publicar respuesta",
  "Your reply": "Su respuesta",
  "Vote up": "Votar a favor",
  "Vote down": "Votar en contra",
  "Tester": "Probador",
  "Housing & Renting": "Vivienda y alquiler",
  // Needs a person's Spanish that also names scams. Until then this shows the earlier label.
  "Debt, Medical Bills & Scams": "Deudas y cuentas médicas",
  "Food, Health & Cash Benefits": "Beneficios de comida, salud y dinero",
  "Work & Job Loss": "Trabajo y desempleo",
  "Try each item, compare with what to check, then press Pass or Fail. It is passed after 3 testers pass it with no fails. Never enter your own personal details.": "Pruebe cada punto, compare con lo que debe revisar y presione Aprobado o Falló. Queda aprobado cuando 3 probadores lo aprueban y nadie lo marca como fallo. Nunca escriba sus datos personales.",
  "Your tester code": "Su código de probador",
  "Pass": "Aprobado",
  "Fail": "Falló",
  "Untested": "Sin probar",
  "In review": "En revisión",
  "Passed": "Aprobado",
  "Failed": "Falló",
  "Recorded. Thank you.": "Guardado. Gracias.",
  "What went wrong (needed for a fail)": "Qué salió mal (necesario si falló)",
  "That tester code is not recognized.": "No reconocemos ese código de probador.",
  "This one needs a reviewer who is fluent in that language.": "Este punto necesita un revisor que domine ese idioma.",
  "Please say what went wrong.": "Explique qué salió mal.",
  "Page features": "Funciones de la página",
  "Spanish wording": "Redacción en español",
  "Feedback: add, reply and vote": "Comentarios: agregar, responder y votar",
  "Your post and reply appear; a second click on the same vote takes it back.": "Su comentario y respuesta aparecen; un segundo clic en el mismo voto lo quita.",
  "Light and dark mode": "Modo claro y oscuro",
  "Change your browser or phone theme. All text stays readable on every tab.": "Cambie el tema de su navegador o teléfono. Todo el texto se lee bien en cada pestaña.",
  "Phone screen": "Pantalla de teléfono",
  "On a phone, you can ask, read the answer and use every tab without sideways scrolling.": "En un teléfono puede preguntar, leer la respuesta y usar cada pestaña sin desplazarse de lado.",
  "Topic choices": "Temas para elegir",
  "Each topic button can be selected and a question in it gets a relevant answer.": "Puede elegir cada tema y una pregunta de ese tema recibe una respuesta relacionada.",
  "Free and publisher notices": "Avisos de gratuidad y de quién publica",
  "The free warning and Gilded Ventures LLC wording show on the page and under answers.": "El aviso de que es gratis y el texto de Gilded Ventures LLC aparecen en la página y bajo las respuestas.",
  "Spanish: buttons, labels and topic choices": "Español: botones, etiquetas y temas",
  "Switch to Español. Wording reads naturally, uses official agency terms and no English is left.": "Cambie a Español. El texto suena natural, usa términos oficiales y no queda nada en inglés.",
  "Spanish: notices, fine print and warnings": "Español: avisos, letra pequeña y advertencias",
  "The free, privacy and legal notices are correct and natural.": "Los avisos de gratuidad, privacidad y legales son correctos y naturales.",
  "Spanish: Feedback, Test scenarios and My notes tabs": "Español: pestañas de comentarios, pruebas y notas",
  "Wording reads naturally and no English is left.": "El texto suena natural y no queda nada en inglés.",
  "Offers a button to the Spanish page instead of answering a rules question.": "Ofrece un botón para ir a la página en español en vez de contestar sobre reglas.",
  "Not available yet. Demistify is available in:": "Todavía no está disponible. Demistify está disponible en:",
};

const LANG_KEY = "demistify.local.language";

function readLanguage() {
  try {
    const saved = window.localStorage.getItem(LANG_KEY);
    if (saved) return saved === "es" ? "es" : "en";
  } catch {
    // Storage may be blocked; fall back to the browser's language
  }
  return navigator.language.startsWith("es") ? "es" : "en";
}

const uiLanguage = readLanguage();

function t(text) {
  const key = String(text).replace(/\s+/g, " ").trim();
  return uiLanguage === "es" && Object.hasOwn(ES, key) ? ES[key] : text;
}

(() => {
  const button = document.getElementById("lang-btn");
  button.addEventListener("click", () => {
    try {
      window.localStorage.setItem(LANG_KEY, uiLanguage === "es" ? "en" : "es");
    } catch {
      return;
    }
    window.location.reload();
  });
  if (uiLanguage !== "es") return;

  document.documentElement.lang = "es";
  // A starter question with no Spanish text yet stays off the Spanish page
  for (const chip of document.querySelectorAll("#starter-questions .chip-btn")) {
    chip.hidden = t(chip.textContent) === chip.textContent;
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const translated = t(node.nodeValue);
    if (translated === node.nodeValue) continue;
    const [lead] = node.nodeValue.match(/^\s*/);
    const [tail] = node.nodeValue.match(/\s*$/);
    node.nodeValue = lead + translated + tail;
  }
  for (const el of document.querySelectorAll("[placeholder]")) el.placeholder = t(el.placeholder);
  // A screen reader would read an English label in a Spanish voice, so one with no Spanish text yet is left out
  for (const el of document.querySelectorAll("[aria-label]")) {
    const label = el.getAttribute("aria-label");
    if (t(label) === label) el.removeAttribute("aria-label");
    else el.setAttribute("aria-label", t(label));
  }
  button.textContent = "English";
  button.lang = "en";
})();
