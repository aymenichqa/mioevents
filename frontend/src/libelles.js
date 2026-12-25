// Libellés affichés dans l'interface, partagés par toutes les pages.

export const TONS = { positif: "Positif", neutre: "Neutre", negatif: "Négatif" };

export const LANGUES = { fr: "Français", en: "Anglais", ar: "Arabe" };

export const THEMES = {
  arbitrage: "Arbitrage",
  entraineur: "Entraîneur",
  joueurs: "Joueurs",
  tactique: "Tactique",
  diffusion: "Diffusion",
  autre: "Autre",
};

// Le thème dans une phrase : « Sujet principal : l'arbitrage ».
export const THEMES_EN_PHRASE = {
  arbitrage: "l'arbitrage",
  entraineur: "l'entraîneur",
  joueurs: "les joueurs",
  tactique: "la tactique",
  diffusion: "la diffusion",
};

// Dans l'ordre de la liste de choix du formulaire.
export const TYPES_SOURCE = [
  ["resume", "Résumé"],
  ["reactions", "Réactions"],
  ["conference", "Conférence"],
  ["rediffusion", "Rediffusion"],
  ["autre", "Autre"],
];

export function libelleType(valeur) {
  return TYPES_SOURCE.find(([cle]) => cle === valeur)?.[1] ?? valeur;
}
