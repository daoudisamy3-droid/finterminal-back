# Phase 0 — lot 7, initiés et détenteurs hors US

Rédigé le 2026-11-09 à 03:20 UTC par le réveil de 04h (Paris) de la routine.
Sonde : `scripts/measure_inities_hors_us.py`, tests hors ligne :
`tests/test_measure_inities_hors_us.py`.

**État : sonde livrée, mesure NON faite.** Ce document dit ce qui est tranché
sans réseau, ce qui ne l'est pas, et la commande qui le tranchera. Aucun chiffre
de couverture ci-dessous n'est supposé.

## Ce que la feuille demande

L'arborescence (feuille P2, promue au lot 7) : « Initiés et détenteurs hors US :
`major_holders`, `insider_purchases`, `insider_roster_holders` », source
yfinance, parce que le Form 4 ne couvre que les US. Sa fiche a déjà été corrigée
une fois, le 24/10/2026 : `get_major_holders` n'est branché nulle part dans le
dépôt, la feuille coûte une implémentation entière.

## 1. Tranché sans réseau, par lecture du code

**`insider_purchases` est un module déjà écarté sur mesure.** Dans yfinance
0.2.66 (`yfinance/scrapers/holders.py`), `insider_purchases` est rempli par
`_parse_net_share_purchase_activity`, c'est-à-dire le module Yahoo
`netSharePurchaseActivity`. C'est la feuille « Achats nets des initiés sur
6 mois » que l'arborescence a **écartée le 24/10/2026** : 0 achat et
0 transaction sur 7 titres hors US sur 7, levée sur `VOXR.DE`. Yahoo dérive
cette synthèse des Form 4, absents hors US. La feuille du lot 7 nomme donc,
sous un autre nom, un attribut déjà refusé. La sonde le re-mesure sur 31 titres
au lieu de recopier le refus. Elle compte à part les cadres qui répondent avec
des zéros (`status: "zeros"`) : un cadre tout à zéro n'est pas une absence
d'achats, c'est une absence de source.

**Un seul appel par titre.** yfinance tire les sept modules de détenteurs
(`institutionOwnership`, `fundOwnership`, `majorDirectHolders`,
`majorHoldersBreakdown`, `insiderTransactions`, `insiderHolders`,
`netSharePurchaseActivity`) d'un seul `quoteSummary`. Brancher les six
attributs coûte donc une requête Yahoo par fiche, pas six : le coût réseau
n'est pas un argument pour en retenir moins.

**Les deux outils MCP existants n'aident pas.** Sur `AIXA.DE`, vérifié sur le
payload servi le 2026-11-09 : `ticker_holders` et `ticker_insiders` rendent
`404 out_of_coverage`, comme leurs descriptions et `US_ONLY_TOOLS` l'épinglent.
Aucun outil MCP n'expose les modules de détenteurs Yahoo. La production ne peut
donc pas servir de sonde de substitution.

## 2. Pas tranché : il faut que la sonde lise Yahoo

Les trois questions de la sonde, et ses critères **fixés avant la mesure** pour
que la décision ne s'ajuste pas au résultat :

| question | mesure | critère |
|---|---|---|
| qui répond | cadre non vide et non nul, par attribut, sur 31 cotations locales, contre 5 ADR et 7 US | `servable` ≥ 50 %, `partiel` 20 à 50 %, `refuse` < 20 % |
| de quand | date la plus récente par cadre daté, âge médian | ≤ 400 j (un exercice plus le délai d'un rapport annuel) |
| ce que ça compte | `zeros` séparé de `empty`, `exception` séparée des deux | une levée sort du dénominateur |

**La sonde refuse de conclure quand elle est aveugle.** La première trace,
lancée depuis la session cloud, rendait `refuse` sur les six attributs : 258
levées comptées comme 258 absences. C'est le défaut qu'aucun test ne voyait,
trouvé en relisant la sortie. Corrigé : les levées sortent du dénominateur. Si
le contrôle US ne répond sur aucun attribut, la sonde n'écrit **aucun verdict**,
le dit en tête de trace, et sort en **3**. Deux tests l'épinglent.

## 3. Pourquoi la mesure n'est pas faite

La session cloud de la routine n'atteint pas Yahoo, mesuré le 2026-11-09 à
03:07 UTC : `CONNECT tunnel failed, response 403` sur `fc.yahoo.com`,
`query1.finance.yahoo.com` et `query2.finance.yahoo.com`. Le refus ne se limite
pas aux sites de méthodologie du lot 3 : `www.sec.gov`, `efts.sec.gov`,
`financialmodelingprep.com`, `www.bafin.de`, `bdif.amf-france.org` et
`api.data.fca.org.uk` sortent pareil. Seuls passent les index de paquets
(`pypi.org`), GitHub et le MCP FinTerminal.

**Débloquer, au choix :**

- depuis le poste de Daoudi, à la racine du dépôt :

  ```bash
  python -m scripts.measure_inities_hors_us --out docs/phase0/inities-hors-us-mesure.md --json docs/phase0/inities-hors-us-mesure.json
  ```

  Durée attendue : environ 43 requêtes utiles, moins d'une minute. Sortie `0`
  avec verdicts, `3` si Yahoo est injoignable depuis ce poste aussi ;
- ou autoriser `fc.yahoo.com`, `query1.finance.yahoo.com` et
  `query2.finance.yahoo.com` dans l'environnement cloud de la routine. Le réveil
  suivant lance alors la même commande.

## 4. Ce que la mesure ne décidera pas seule

Les sources réglementaires européennes (déclarations de dirigeants selon
l'article 19 du règlement MAR : BaFin, AMF BDIF, FCA NSM) sont la vraie
couverture des initiés hors US. Elles ne sont pas dans la feuille et elles sont
hors réseau elles aussi. Si les modules Yahoo d'initiés sortent `refuse`, la
question « faut-il une source réglementaire par pays ? » devient un arbitrage de
périmètre : un parseur par régulateur, sans format commun. Elle se posera alors
par un ticket, avec la mesure en main, et pas avant.
