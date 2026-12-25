"""D262 — une capitalisation de CLASSE n'est pas une capitalisation d'ÉMETTEUR.

Mesuré le 2026-12-25 sur la production (`screener`, `mic="BVMF"`,
`country="Brazil"`, les 50 plus grosses lignes) : **8 racines sur 41 portent
DEUX classes cotées, chacune avec sa propre capitalisation `computed`**, et la
plus grosse des deux ne pèse que **52 % à 67 %** du total de l'émetteur.

    PETR3   61,0 Md $   |  PETR4   39,6 Md $   -> émetteur 100,6 Md $
    ITUB3   43,9 Md $   |  ITUB4   37,5 Md $   -> émetteur  81,5 Md $
    BBDC4   14,1 Md $   |  BBDC3   13,0 Md $   -> émetteur  27,0 Md $

Servi tel quel, **Petrobras paraît peser 61,0 Md $ au lieu de 100,6** : amputée
de 39 %. Itaú de 46 %.

**LES DEUX VOIES N'ÉCRIVENT PAS LA MÊME GRANDEUR, et chacune a raison chez
elle :**

- la voie B3 (`scripts/refresh_b3_market_cap.py`) écrit la capitalisation d'UNE
  classe, parce que `b3_market_cap.shares_for_class` refuse délibérément
  `totalNumberShares` — l'appliquer à une ligne PN doublerait son chiffre
  (PETR4 : 12,89 Md contre 5,45 Md d'actions, soit ×2,37) ;
- la voie US (`app/services/discovery_metrics.py`) écrit celle de l'ÉMETTEUR,
  et son propre commentaire le dit : `GOOG` et `GOOGL` « reçoivent tous deux le
  nombre TOTAL d'actions », d'où le refus `secondary_ticker_of_the_same_cik`
  qui n'en laisse servir qu'un.

Donc une colonne unique porte deux grandeurs, et **rien ne disait laquelle**.
Le screener trie et filtre dessus, et `peer_selection` en fait une distance et
une bande : un émetteur à deux classes entre dans la mauvaise bande sans qu'un
seul champ ne le signale.

**CE QUE CE MODULE FAIT : il NOMME la grandeur. Il ne la corrige pas.**
Servir la capitalisation de l'émetteur demande une colonne de plus sur
`discovery_metrics`, donc un `ALTER TABLE` sur une table PEUPLÉE — et
`refresh_b3_market_cap.py` porte déjà la règle mot pour mot : « un `ALTER
TABLE` sur une table peuplée est une décision du product owner et pas un effet
de bord d'un script » (`docs/no-nominal-ddl.md`). La moitié lisible est livrée
ici, la moitié qui corrige le tri attend ce go, et c'est dit dans la file.

Mesures : `docs/phase0/d262-capitalisation-b3.md`.
"""

from __future__ import annotations

#: La capitalisation porte sur l'ÉMETTEUR entier.
EMETTEUR = "issuer"
#: Elle ne porte que sur UNE classe d'actions de l'émetteur.
CLASSE = "share_class"
#: Aucune capitalisation servie : il n'y a pas de grandeur à nommer.
AUCUNE = "no_capitalisation"
#: Une base d'actions que ce module ne connaît pas. JAMAIS rangée par défaut.
INCONNUE = "unknown_share_basis"

#: La grandeur de chaque base d'actions, MESURÉE dans le code qui l'écrit.
#:
#: Les deux bases B3 viennent de `shares_for_class`, qui refuse explicitement
#: le total ; les trois bases US viennent d'un compte total d'actions, dont le
#: double emploi est écarté par `secondary_ticker_of_the_same_cik`.
GRANDEUR_PAR_BASE: dict[str, str] = {
    "b3_common_shares_undated": CLASSE,
    "b3_preferred_shares_undated": CLASSE,
    "dei_cover_page": EMETTEUR,
    "xbrl_period_end": EMETTEUR,
    "xbrl_diluted_average": EMETTEUR,
}

#: Ce que chaque grandeur veut dire, servi avec elle.
SENS: dict[str, str] = {
    EMETTEUR: (
        "Capitalisation de l'EMETTEUR entier : le nombre d'actions est un "
        "total, et le second ticker du meme emetteur est ecarte pour ne pas "
        "la compter deux fois."
    ),
    CLASSE: (
        "Capitalisation d'UNE CLASSE d'actions seulement (ON ou PN). "
        "L'emetteur pese davantage : mesure le 2026-12-25, la plus grosse "
        "classe ne vaut que 52 a 67 % du total sur les 8 racines a deux "
        "classes du perimetre B3. NE PAS la comparer a une capitalisation "
        "d'emetteur sans le savoir."
    ),
    AUCUNE: "Aucune capitalisation servie : voir market_cap_status.",
    INCONNUE: (
        "Base d'actions inconnue de la table : la grandeur n'est PAS devinee. "
        "Un defaut silencieux ici reintroduirait exactement la comparaison que "
        "ce champ existe pour empecher."
    ),
}


def capitalisation_basis(shares_basis: str | None, market_cap: float | None) -> str:
    """La grandeur de `market_cap`, d'apres la base de son nombre d'actions.

    `AUCUNE` quand rien n'est servi — nommer la grandeur d'un chiffre absent
    promettrait un chiffre. `INCONNUE` sur une base que la table ne connait
    pas : jamais `EMETTEUR` par defaut, qui est precisement la lecture fausse.
    """
    if market_cap is None:
        return AUCUNE
    if shares_basis is None:
        return INCONNUE
    return GRANDEUR_PAR_BASE.get(shares_basis, INCONNUE)


def comparable_entre_elles(bases: list[str]) -> bool:
    """Vrai si toutes ces grandeurs se comparent, `AUCUNE` mise a part.

    Sert a dire d'une LISTE — des pairs, une page de screener — si son
    classement par capitalisation a un sens. Une seule ligne de classe suffit a
    rendre la reponse fausse, et c'est voulu : le tri est global.
    """
    retenues = {b for b in bases if b != AUCUNE}
    return retenues <= {EMETTEUR}
