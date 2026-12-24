"use strict";

// To add a language, add one entry. "names": what people call it, in any language.
// "filler": the everyday words used to ask for it. Set "available" once the site is translated.
const LANGUAGES = [
  { code: "en", label: "English", available: true, offer: "Demistify is available in English.",
    names: ["english", "ingles", "inggles"],
    filler: "where is the in a do you speak have there page site please how can i get to switch change language it this version" },
  { code: "es", label: "Español", available: true, offer: "Demistify está disponible en español.",
    names: ["espanol", "spanish", "castellano", "espanyol"],
    filler: "donde esta estas el la los en de un una version pagina sitio por favor quiero ver como cambiar a habla hablas hablan tienen tiene hay idioma" },
  { code: "tl", label: "Tagalog", available: false, names: ["tagalog", "filipino", "pilipino"],
    filler: "nasaan ang sa po ba may marunong kayo ka magsalita ng wika pahina" },
  { code: "pt", label: "Português", available: false, names: ["portugues", "portuguese"],
    filler: "onde esta em o voce fala tem pagina versao por favor" },
  { code: "hi", label: "हिन्दी", available: false, names: ["hindi", "हिन्दी", "हिंदी"],
    filler: "में है क्या आप बोलते हैं" },
];

// The language a short message is asking for, or null if it is a real question.
function requestedLanguage(text) {
  const words = text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .match(/[\p{L}\p{M}]+/gu) || [];
  const plain = (list) => list.map((w) => w.normalize("NFD").replace(/[\u0300-\u036f]/g, ""));
  const filler = new Set(plain(LANGUAGES.flatMap((l) => l.filler.split(" "))));
  const asked = LANGUAGES.find((l) => plain(l.names).some((n) => words.includes(n)));
  const names = new Set(plain(LANGUAGES.flatMap((l) => l.names)));
  return asked && words.every((w) => names.has(w) || filler.has(w)) ? asked : null;
}
