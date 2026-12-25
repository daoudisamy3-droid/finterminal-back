"""Deux gardes sur le symbole : ce qui entre dans une URL, ce qui entre dans un journal.

**D248.** Elles sont ici, et non dans la route, parce que l'audit sécurité du
2026-12-19 a trouvé le même symbole non vérifié à deux endroits de nature
différente :

- **F7 (HIGH)** — `/tear-sheet` bâtit **huit** chemins de relais interne à
  partir du symbole brut. `relay_get` les passe à `httpx`, qui les lit comme des
  URL : un `?` dans le symbole y devient une **query string**, un `#` tronque.
  La route peut donc être amenée à s'appeler elle-même, et l'appel de boucle
  **porte la clé partagée** — l'amplification serait authentifiée.
- **F60 et ses neuf variantes (LOW)** — un saut de ligne dans le symbole est
  écrit tel quel dans le journal, ce qui permet d'y **forger une ligne**.

Deux fonctions et pas une, parce que les deux besoins sont opposés : bâtir une
URL exige de **refuser** ce qu'on ne reconnaît pas, journaliser exige de **ne
jamais refuser** — un journal qui lève sur une entrée hostile fait perdre la
trace de l'attaque qu'il devait enregistrer.
"""
import re

# Longueur reprise de `watchlist.SYMBOL_MAX_LENGTH` (64) et non du plus long
# symbole RÉEL de l'univers (19, mesuré le 2026-09-13 sur 112 671 lignes) : la
# borne large y est justifiée par le fait que l'univers est un instantané
# rafraîchi à la main. Le même raisonnement vaut ici, et deux bornes
# différentes pour la même notion finiraient par diverger.
SYMBOL_MAX_LENGTH = 64

# Les caractères des symboles RÉELLEMENT servis par le dépôt, et rien de plus :
# lettres et chiffres (`RIO`, `6525.T`), le point des places étrangères
# (`AIXA.DE`, `ISDW.L`), le tiret des catégories d'actions (`BC-PC`), le signe
# égal des contrats à terme (`GC=F`, `CL=F`, cf. PORTFOLIO_COMMODITY_MAPPING) et
# le circonflexe des indices (`^GSPC`).
#
# `/` est volontairement ABSENT : c'est lui que F7 exploite. Le jour où une
# source impose un symbole à barre oblique, il faudra l'encoder, pas l'admettre.
# Un symbole COMMENCE par une lettre, un chiffre ou le circonflexe des indices,
# et ne porte jamais deux points de suite. Les deux conditions sont là parce
# qu'un test a trouvé le trou : `..` passait la classe de caractères, le point
# y étant admis pour `AIXA.DE` — et `..` est une remontée de chemin.
_SYMBOLE_SUR = re.compile(r"\A[A-Z0-9^][A-Z0-9.=^-]*\Z")

# Tout ce qui termine ou commence une ligne de journal. `\v`, `\f`, `\x85`,
# ` ` et ` ` sont là parce qu'un lecteur de journaux peut couper
# dessus même quand Python ne le fait pas.
_COUPURES = re.compile(r"[\r\n\v\f\x85  ]")
_INVISIBLES = re.compile(r"[\x00-\x1f\x7f]")


def est_un_symbole_sur(symbole: str) -> bool:
    """Vrai si `symbole` peut être inséré tel quel dans un chemin d'URL.

    La comparaison se fait sur le symbole DÉJÀ mis en majuscules par l'appelant,
    comme le fait le reste du dépôt (`Cache.build_key`, `WatchlistItemIn`).
    """
    return (
        bool(symbole)
        and len(symbole) <= SYMBOL_MAX_LENGTH
        and ".." not in symbole
        and _SYMBOLE_SUR.match(symbole) is not None
    )


def pour_journal(valeur: object, *, maximum: int = SYMBOL_MAX_LENGTH) -> str:
    """Rend `valeur` inoffensive dans une ligne de journal. **Ne lève jamais.**

    Les coupures de ligne deviennent `⏎`, visible, plutôt que d'être
    supprimées : une tentative d'injection doit laisser une trace dans le
    journal, pas disparaître proprement.
    """
    texte = str(valeur)
    texte = _COUPURES.sub("⏎", texte)
    texte = _INVISIBLES.sub("?", texte)
    if len(texte) > maximum:
        texte = texte[:maximum] + "…"
    return texte
