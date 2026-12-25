"""Détection simple de la langue : fr, en, ar ou autre."""

import re

FR_WORDS = frozenset(
    """
    le la les un une des du de et est ce cette ces cet pas pour avec sur dans que
    qui quoi plus moins tres très bien mal mais nous vous ils elles elle je tu il
    on mon ma mes ton ta tes son sa ses leur leurs au aux en y ne non oui si comme
    aussi encore deja déjà toujours jamais beaucoup peu tout tous toute toutes
    autre autres meme même ici alors donc car parce quand comment pourquoi ou où
    sauf sans sous entre vers chez avant apres après depuis pendant jouer joue
    joues jouent joueur joueurs equipe équipe entraineur entraîneur arbitre
    arbitrage defense défense attaque milieu gardien defenseur défenseur supporter
    supporters tribune stade ligue championnat saison victoire defaite défaite nul
    resultat résultat premier première deuxieme deuxième place niveau jeu action
    occasion tir passe centre faute carton temps minute minutes but buts ballon
    coup franc vraiment franchement grave sympa grosse gros petit petite bonne
    mauvais mauvaise meilleur meilleure pire champion champions finale demi titre
    merite mérite honte scandale erreur decision décision video vidéo chaine chaîne
    resume résumé reaction réaction merci bravo super genial génial magnifique
    incroyable dommage voila voilà putain serieux sérieux genre truc chose fois an
    annee année jour soir nuit
    """.split()
)

EN_WORDS = frozenset(
    """
    the an and is are was were be been being this that these those not for with in
    of to it its they we you he she i my your his her our their as at by from on or
    but if then than so very too good bad game games team teams referee coach player
    players football soccer goal goals ball pass shot save foul kick win wins won
    lost loss draw drew season league cup final half time minute minutes first
    second last next more most much many some any all no yes yeah lol bro ref var
    offside defender keeper midfielder striker attack defense defence tactic support
    supporters fans stadium champion championship result great best worse worst nice
    awful happy sad angry thanks thank wow please love hate like really actually
    just still even also only well here there now today tonight yesterday tomorrow
    because when while before after again ever never always sometimes everything
    something nothing anyone everyone somebody guy guys dude man woman people thing
    things way day days night year years back out up down over under about into
    through during between own same other another such
    """.split()
)

ARABIZI_WORDS = frozenset(
    """
    khoya khowa walo walou bzaf bezzaf bezaf zwin zina ghadi ghada safi mzyan mezyan
    mabrouk allah wallah wallahi yarbi sahabi sahbi nari dima hamdullah hamdulillah
    inshallah inchallah mashallah hna houna kifach kifash ach chno chnou smahli
    smehli aji yallah yalla baba mama omi khti khou drari sghir kbir labas labes
    bslama mssa sbah m3a m3ak m3ana 3la 3liya 3ndi 3ndek 3ndna 9alb 9bel 9al 9adr
    7it 7na 7ta 7aja koulchi kolchi
    """.split()
)

WORD_RE = re.compile(r"[a-zàâçéèêëîïôûùüÿñæœ]+")
TOKEN_RE = re.compile(r"[a-z0-9]+")
ARABIC_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f]")
ACCENT_RE = re.compile(r"[àâçéèêëîïôûùüÿñæœ]")
# Nombre suivi d'un ordinal ou d'une unité : 1st, 2nd, 1er, 3e, 2eme, 90min, 3pts, 4k.
NOMBRE_RE = re.compile(r"^\d+(?:st|nd|rd|th|er|re|ere|e|eme|em|me|min|mn|pts?|h|k|m|x)$")
# Un chiffre suivi d'une lettre : la marque de l'arabizi (3la, m3a, 7ta).
CHIFFRE_LETTRE_RE = re.compile(r"\d[a-z]")

# Un mot accentué vaut deux points, dans la limite de trois mots.
ACCENT_BONUS = 2
ACCENT_MAX = 3


def is_arabizi(token: str) -> bool:
    """Vrai pour un mot arabe écrit en lettres latines, avec ou sans chiffres.

    En arabizi, un chiffre remplace une lettre et se lit au milieu du mot :
    « 3la », « m3a », « b7al ». Un nombre suivi d'une unité ou d'un ordinal
    (« 2nd », « 1er », « 90min ») n'en est pas, ni un nom suivi d'un numéro
    (« cr7 »).
    """
    if token in ARABIZI_WORDS:
        return True
    if NOMBRE_RE.match(token):
        return False
    return bool(CHIFFRE_LETTRE_RE.search(token))


def detect_language(text: str) -> str:
    """Choisit fr, en, ar ou autre avec des mots fréquents et un bonus d'accents.

    Un texte dont la majorité des lettres est en écriture arabe donne « ar ».
    L'arabizi (arabe en lettres latines) donne toujours autre. Un texte sans mot
    connu, comme « gg » ou des emojis, reste autre. Une égalité donne aussi autre.
    """
    texte = text or ""
    arabic = len(ARABIC_RE.findall(texte))
    latin = len(ACCENT_RE.findall(texte.lower())) + len(
        re.findall(r"[a-z]", texte.lower())
    )
    if arabic >= 2 and arabic > latin:
        return "ar"
    if any(is_arabizi(token) for token in TOKEN_RE.findall(texte.lower())):
        return "autre"
    words = WORD_RE.findall(texte.lower())
    if not words:
        return "autre"
    french = sum(word in FR_WORDS for word in words)
    english = sum(word in EN_WORDS for word in words)
    accents = min(sum(bool(ACCENT_RE.search(word)) for word in words), ACCENT_MAX)
    french += ACCENT_BONUS * accents
    if french == english:
        return "autre"
    return "fr" if french > english else "en"
