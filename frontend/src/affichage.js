// Mise en forme des nombres et des dates, et style commun des graphiques.

export const FUSEAU_DEFAUT = "Europe/Paris";

export const COULEURS_TON = {
  positif: "#4f8a6b",
  neutre: "#a99f96",
  negatif: "#c0553f",
  incertain: "#dcd3c8",
};

export const STYLE_BULLE = {
  background: "#fffdf9",
  border: "1px solid #e7ded2",
  borderRadius: 10,
  fontSize: 13,
  color: "#2b2335",
};

export function nombre(valeur) {
  return Number(valeur).toLocaleString("fr-FR", { maximumFractionDigits: 1 });
}

export function decimal(valeur) {
  return Number(valeur).toLocaleString("fr-FR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function signe(valeur) {
  return `${valeur > 0 ? "+" : ""}${nombre(valeur)}`;
}

// Part d'un compte dans un total, arrondie : « 36 % ».
export function part(compte, total) {
  if (!total) return "0 %";
  return `${Math.round((100 * compte) / total)} %`;
}

// Une date sans heure (AAAA-MM-JJ) : « 13/12 ».
export function jourCourt(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
  });
}

export function heureCourte(iso, fuseau) {
  return new Date(iso).toLocaleTimeString("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: fuseau,
  });
}

export function heureLongue(iso, fuseau) {
  const jour = new Date(iso).toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    timeZone: fuseau,
  });
  return `${jour} ${heureCourte(iso, fuseau)}`;
}

export function nomFuseau(fuseau) {
  return fuseau === FUSEAU_DEFAUT ? "heure de Paris" : `fuseau ${fuseau}`;
}

export function depuis(iso) {
  if (!iso) return "date inconnue";
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  const heures = Math.round(minutes / 60);
  if (heures < 48) return `il y a ${heures} h`;
  return `il y a ${Math.round(heures / 24)} jours`;
}
