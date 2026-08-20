# Phase 0 — 10-K texte : concentration client & suivi des facteurs de risque

**Chantier 8, dernier de la roadmap.** Étude de faisabilité, lecture seule.
Aucun code produit, aucune branche.

Mesures du **2026-08-19**. Deux volets, deux verdicts.

| volet | objet | verdict |
|---|---|---|
| **A** | Concentration client / dépendance à la commande publique | **DÉCONSEILLÉ** |
| **B** | Suivi des facteurs de risque (Item 1A), N vs N−1 | **RÉSERVES** — forme réduite seulement |

Suite du DÉCONSEILLÉ USAspending : la question « dépendance à la commande
publique » bascule vers ce que les sociétés publient elles-mêmes. **Elles le
publient effectivement — mais pas d'une façon qu'une machine puisse lire de
manière fiable sans LLM.**

---

# VOLET A — Concentration client

## Verdict : DÉCONSEILLÉ

Les deux voies échouent, pour deux raisons indépendantes :

- **XBRL** : le tag existe chez **7 %** des émetteurs, et sa valeur est
  sémantiquement vide — le « qui » vit dans les dimensions, que ni
  `companyfacts` ni `frames` n'exposent.
- **Texte** : un extracteur déterministe atteint **83 % en échantillon** et
  **0 % hors échantillon**. Six émetteurs frais, six formulations neuves,
  aucune reconnue.

---

## A.1 — La voie XBRL

### Couverture mesurée sur le bulk

Échantillon **aléatoire de 2 500 émetteurs** tirés des 20 241 entrées de
`companyfacts.zip` (graine fixée, scan en 62 s) :

| | émetteurs | part |
|---|---|---|
| au moins un tag `Concentration*` | **201** | **8,0 %** |
| `ConcentrationRiskPercentage1` | **175** | **7,0 %** |
| `ConcentrationRiskCreditRiskFinancialInstrumentMaximumExposure` | 21 | 0,8 % |
| `ConcentrationRiskPercentage` | 13 | 0,5 % |
| `ConcentrationRiskNetAssetsAmountGeographicArea` | 2 | 0,1 % |

Recoupement par l'API `frames`, qui ne voit elle aussi que les faits sans
dimension : **28 émetteurs** sur `CY2024`, **25** sur `CY2025`.

### Le panel : les cibles sont précisément celles qui manquent

| ticker | tag présent ? |
|---|---|
| AXON, NOC, EOG | `us-gaap:ConcentrationRiskPercentage1` |
| **LMT, BA, RTX, GD, LHX, MSFT, AAPL** | **aucun** |

**7 sur 10, dont les cinq groupes de défense visés, ne portent rien.**

### Et chez les trois qui l'ont, la valeur ne dit rien

| ticker | faits | valeurs servies |
|---|---|---|
| AXON | 24 | **toutes à `1`** (soit 100 %) |
| NOC | 44 | **toutes à `1`** |
| EOG | **1** | `0.1`, exercice **2013** |

`1` = 100 %, c'est-à-dire **la ligne de total**, pas la part d'un client.
EOG sert un unique fait vieux de treize ans.

### La cause, et pourquoi elle est rédhibitoire

La sémantique d'une concentration vit dans les **dimensions** XBRL —
`ConcentrationRiskByBenchmarkAxis`, `ConcentrationRiskByTypeAxis`,
`MajorCustomersAxis` — qui portent le « par rapport à quoi » et le « qui ».

**`companyfacts` comme `frames` n'exposent que les faits NON dimensionnés.**
Un fait de concentration privé de ses dimensions est un pourcentage anonyme :
on sait qu'il y a une concentration, jamais de quoi ni envers qui.

Les récupérer imposerait de parser l'**instance XBRL brute** de chaque dépôt,
soit un chantier d'un ordre de grandeur supérieur à `xbrl_facts`, pour une
couverture qui plafonnerait de toute façon à ~7 %.

---

## A.2 — La voie texte

### Le chiffre existe, et il est en clair

Sur les six groupes à dépendance connue, la phrase est là, lisible :

| ticker | phrase publiée | localisation |
|---|---|---|
| **LMT** | « We derived **72%** of our total consolidated sales from the U.S. Government in 2025 » | Item 1A |
| **BA** | « In 2025, **35%** of our revenues were earned pursuant to U.S. government contracts » | Item 1A |
| **GD** | « In 2025, **68%** of our consolidated revenue was from the U.S. government » | Item 1 |
| **NOC** | « Sales to the U.S. government accounted for **84 percent**, 87 percent and 86 percent » | Item 1 |
| **LHX** | « the percentage of our revenue … was **75%** » | Item 1 |
| **RTX** | tableau : « Sales to the U.S. government as a percentage of total net sales \| **38** \| % » | Item 1 |

**Six émetteurs, six structures syntaxiques différentes**, et trois
localisations différentes.

### L'extracteur déterministe et son résultat

Six motifs `re`, écrits **après lecture des six phrases réelles**, zéro LLM.

**En échantillon — 5 / 6 = 83 %**

| ticker | attendu | extrait | verdict |
|---|---|---|---|
| LMT | 72 | 72,0 | OK |
| BA | 35 | 35,0 | OK |
| RTX | 38 | 38,0 | OK |
| NOC | 84 | 84,0 | OK |
| LHX | 75 | 75,0 | OK |
| **GD** | 68 | **[68,0 ; 70,0]** | **AMBIGU** |
| AXON · EOG · MSFT · AAPL | — | — | OK (`null`) |

**Hors échantillon — 0 / 6 = 0 %**

| ticker | attendu | extrait | verdict |
|---|---|---|---|
| LDOS | 87 | — | **MANQUE** |
| BAH | 98 | — | **MANQUE** |
| CACI | 95,6 | — | **MANQUE** |
| SAIC | 98 | — | **MANQUE** |
| HII | 81 | — | **MANQUE** |
| KBR | 57 | — | **MANQUE** |
| TDG · PLTR · KO | — | — | OK (`null`) |

Les six phrases manquées, toutes parfaitement lisibles par un humain :

- **LDOS** — « Leidos generated **87%** of revenues … from U.S. government contracts »
- **BAH** — « approximately **98 %** of the Company's revenue was generated from contracts with an agency or department of the U.S. government »
- **CACI** — « … as a prime contractor or a subcontractor, accounting for **95.6%** and 95.7% of our total revenues »
- **SAIC** — « **98%** of our total revenues were attributable to prime contracts with the U.S. government »
- **HII** — « approximately **81%**, 80%, and 81%, respectively, of our revenues were generated from the U.S. Government »
- **KBR** — « Revenues from the U.S. government represented **57%** of our total consolidated revenues »

**Douze émetteurs, douze formulations.** Ajouter six motifs rattraperait ces
six-là et échouerait sur les six suivants. Le périmètre est de ~6 900
émetteurs.

**Précision parfaite, rappel nul.** Zéro faux positif sur les 7 témoins
(AXON, EOG, MSFT, AAPL, TDG, PLTR, KO) : quand l'extracteur ne sait pas, il
se tait. C'est la seule bonne nouvelle, et elle ne suffit pas.

### Trois obstacles qui survivraient même à un extracteur parfait

**1. GD publie deux chiffres contradictoires dans le même dépôt.**

> Item 1, « CUSTOMERS » : « In 2025, **68%** of our consolidated revenue was
> from the U.S. government »
>
> Item 1A, Risk Factors : « Approximately **70%** of our consolidated revenue
> was from the U.S. government. »

Même société, même dépôt, même métrique, **deux valeurs**, aucun qualificatif
qui permette de trancher. Ce n'est pas un défaut d'analyse syntaxique, c'est
la source qui se contredit. Retenir « la première » ou « la plus élevée »
serait arbitraire.

**2. Les définitions divergent, donc les chiffres ne sont pas comparables.**

RTX note explicitement sous son tableau : *« Excludes foreign military sales
through the U.S. government »*. LHX, à l'inverse, écrit *« including foreign
military sales funded through the U.S. Government »*. BA inclut les FMS.

Afficher 38 % (RTX) à côté de 75 % (LHX) et 35 % (BA) laisserait croire à une
comparaison qui n'existe pas — l'écart tient en partie à la définition. La
note de bas de page qui le dit n'est pas extractible de façon fiable.

**3. Certains émetteurs ne publient pas la métrique demandée.**

TDG donne « approximately **35% to 40%** of our annual net sales » pour le
*marché de la défense* — une **fourchette**, et pas la part gouvernementale.
PLTR donne « **54%** of our revenue came from government customers » — tous
gouvernements confondus, US fédéral inclus mais non isolé. Dans les deux cas,
le `null` honnête est la bonne réponse, et l'extracteur la donne bien.

### Un piège méthodologique, rencontré et corrigé

Ma première passe donnait « LMT : 8 mentions de *Government* dans 456 000
caractères » — un chiffre absurde que j'ai failli rapporter. Cause : le
markdown d'edgartools **échappe la ponctuation** (`U\.S\.`), et ma regex
`U\.?\s?S\.?` ne franchissait pas la barre oblique inverse. Après
déséchappement : **189 mentions**.

Second piège de la même famille : toute classe de caractères en `[^.]{0,N}`
casse sur `U.S.` — **le point est à l'intérieur de l'ancre elle-même**. Il
faut `.{0,N}?`. Deux motifs sur six étaient morts pour cette seule raison.

À retenir pour tout futur travail d'extraction sur ces textes.

---

## A.3 — Ce qu'il faudrait pour rendre le volet A faisable

Aucune des trois voies n'est ouverte :

1. **Élargir le jeu de motifs.** Réfuté par la mesure : 12 émetteurs,
   12 formulations, aucune convergence. Le coût croît linéairement avec le
   périmètre et la couverture ne converge pas.
2. **Parser les dimensions XBRL.** Plafonne à ~7 % de couverture, pour un
   chantier plus lourd que `xbrl_facts`.
3. **Un LLM d'extraction.** **Exclu par la contrainte du projet**, sans
   exception. Et ce serait de toute façon le mauvais outil : il ne résoudrait
   ni la contradiction interne de GD, ni l'incomparabilité des définitions.

**La question métier reste sans réponse automatisable.** Si elle compte, la
seule voie honnête est une saisie manuelle sur une liste blanche courte, avec
la source et la définition citées ticker par ticker — c'est-à-dire la même
conclusion qu'USAspending, atteinte par un autre chemin.

---

# VOLET B — Suivi des facteurs de risque

## Verdict : RÉSERVES

Le découpage par item est **excellent** (23 items sur 19/19 émetteurs,
deux exercices). L'ambition initiale — comparer les **intitulés** des facteurs
d'une année sur l'autre — n'est atteignable que sur **37 %** du panel. Reste
une forme réduite, fiable à 100 %, mais dont la valeur informative est
mince.

---

## B.1 — Le découpage par item est solide

| mesure | résultat |
|---|---|
| Émetteurs testés | **19** (10 du panel initial + 9 hors échantillon) |
| `Item 1A` obtenu | **19 / 19** |
| Items détectés par dépôt | **23 / 23**, sur les deux exercices |
| Taille d'`Item 1A` | 23 184 (GD) → 298 634 (PLTR) caractères |
| Taille d'`Item 7` | 18 018 (AAPL) → 124 298 (RTX) caractères |

Aucun échec. `edgartools` expose en plus des accesseurs nommés
(`risk_factors`, `management_discussion`, `business`), et `tk["Item 1A"]`
fonctionne sur la totalité du panel.

## B.2 — Les intitulés de facteurs : 37 %

Deux méthodes déterministes ont été mesurées.

**Méthode 1 — découpage du markdown par ancres `ITEM 1A` / `ITEM 1B`.**
16 fenêtres sur 19, mais **au moins 7 débordent massivement** : en comparant
à la longueur qu'`edgartools` attribue à l'item,

| ticker | item réel | fenêtre obtenue | rapport |
|---|---|---|---|
| BA | 57 151 | 270 979 | **4,7×** |
| KO | 92 467 | 400 000 | **4,3×** |
| EOG | 67 666 | 271 177 | **4,0×** |
| HII | 76 929 | 284 883 | **3,7×** |
| AXON | 118 644 | 396 905 | **3,3×** |
| PLTR | 298 634 | 183 239 | 0,6× (tronqué) |
| LHX | 59 396 | 43 023 | 0,7× (tronqué) |

Les « intitulés » récoltés dans ces fenêtres sont pollués : *« Goodwill »*
(BAH), *« First Kuwaiti Trading Company arbitration »* (KBR),
*« Interest Income »* (KO) — tout cela vient d'autres items.

**Fenêtre saine (rapport 0,9–1,4) ET ≥ 5 intitulés : 7 / 19 = 37 %**
(LMT 20, RTX 25, NOC 17, AAPL 27, LDOS 41, CACI 35, TDG 26).

**Méthode 2 — ancrage sur le contenu qu'`edgartools` attribue à l'item.**
Plus rigoureuse en principe : on cherche dans le markdown les 120 premiers et
120 derniers caractères du texte de l'item. Résultat : **4 / 19 = 21 %** —
le texte brut et le markdown ne partagent pas de sous-chaînes littérales
(rendu des tableaux, entités, caractères de substitution). Mais quand elle
fonctionne, elle est **exacte** : rapport 1,00 et 20 à 42 intitulés propres.

**Cause structurelle** : `tk["Item 1A"]` rend du **texte brut**, sans aucun
marqueur de structure — zéro `#`, zéro `**` sur les 19 émetteurs. Les
intitulés n'existent que dans le markdown, dont les frontières d'item ne sont
pas fiables. Les deux moitiés dont on a besoin ne sont jamais disponibles
ensemble.

## B.3 — La forme réduite, elle, est parfaite

Comparaison exercice N vs N−1, sur 10 émetteurs :

| ticker | N | car. | N−1 | car. | Δ | items |
|---|---|---|---|---|---|---|
| MSFT | 2026-07-29 | 81 066 | 2025-07-30 | 68 824 | **+17,8 %** | 23/23 |
| CACI | 2026-08-06 | 53 284 | 2025-08-07 | 47 576 | +12,0 % | 23/23 |
| LDOS | 2026-02-17 | 138 442 | 2025-02-11 | 124 893 | +10,8 % | 23/23 |
| NOC | 2026-01-27 | 75 777 | 2025-01-30 | 71 360 | +6,2 % | 23/23 |
| LMT | 2026-01-29 | 78 572 | 2025-01-28 | 75 289 | +4,4 % | 23/23 |
| KO | 2026-02-20 | 92 467 | 2025-02-20 | 90 883 | +1,7 % | 23/23 |
| AAPL | 2025-10-31 | 68 163 | 2024-11-01 | 68 887 | −1,1 % | 23/23 |
| BA | 2026-01-30 | 57 151 | 2025-02-03 | 58 157 | −1,7 % | 23/23 |
| AXON | 2026-02-25 | 118 644 | 2025-05-07 | 125 484 | −5,5 % | 23/23 |
| RTX | 2026-02-06 | 98 583 | 2025-02-03 | 109 419 | **−9,9 %** | 23/23 |

**10 / 10.** Latence pour deux 10-K : **4,0 s min · 7,9 s médiane · 14,0 s max**.

## B.4 — La réserve honnête sur cette forme réduite

**Une variation de longueur ne dit pas ce qui a changé.** Les −9,9 % de RTX
peuvent être une refonte éditoriale, une fusion de deux facteurs, ou le
retrait d'un risque devenu sans objet. Sans les intitulés, on ne peut pas
distinguer les trois — et c'est précisément ce que les intitulés devaient
apporter.

Ce qu'on servirait, honnêtement libellé, se réduit à : *« La section Facteurs
de risque a gagné 17,8 % en volume par rapport à l'exercice précédent »*,
plus un lien vers le dépôt. C'est vrai, c'est déterministe, c'est
reproductible. C'est aussi **mince**.

L'étude initiale posait la forme minimale comme « un suivi de mots-clés, une
liste de lecture, pas un signal ». La mesure réduit encore : **une métrique de
volume, un lien de lecture**. À toi de dire si ça mérite un endpoint.

## B.5 — Architecture, si tu retiens la forme réduite

Le TTL est **annuel de fait** : un 10-K ne change plus une fois déposé. Deux
options, la seconde recommandée :

| | à la demande + cache | pré-extraction en base |
|---|---|---|
| latence 1ʳᵉ requête | 4 à 14 s | 0 |
| dépendance edgartools au chemin chaud | oui | non |
| coût | nul | un script de refresh |

**Recommandation : pré-extraction**, pour la même raison que
`refresh_bulk_facts` — 14 s au pire sur le chemin chaud, avec `SEC_LIMITER`
partagé et deux dépôts à télécharger, c'est trop près du timeout front de
20 s pour un premier appel non caché. Une table
`risk_factor_snapshots (symbol, fiscal_year, filed_date, accession, item_1a_chars, item_7_chars)`
tient en quelques centaines de Ko pour tout l'univers US.

Payload proposé, sobre et sans promesse excédentaire :

```json
{
  "source": "edgar",
  "symbol": "MSFT",
  "family": "risk_factors",
  "data": {
    "latest": {
      "fiscal_year": 2026,
      "filed_date": "2026-07-29",
      "accession": "0000950170-26-000000",
      "item_1a_chars": 81066,
      "item_7_chars": 53403,
      "edgar_url": "https://www.sec.gov/Archives/..."
    },
    "previous": {
      "fiscal_year": 2025,
      "filed_date": "2025-07-30",
      "item_1a_chars": 68824,
      "item_7_chars": 51002
    },
    "change": {
      "item_1a_chars_delta": 12242,
      "item_1a_chars_pct": 17.8,
      "basis": "volume_only"
    },
    "titles_available": false
  }
}
```

`basis: "volume_only"` et `titles_available: false` sont là pour que le front
**ne puisse pas** présenter ça comme un inventaire de risques. Le jour où
l'extraction d'intitulés dépasserait un seuil de fiabilité, le champ bascule
et le contrat ne casse pas.

**Aucun verdict, aucune couleur sémantique.** Une section qui s'allonge n'est
ni bon ni mauvais signe.

---

# Ce que je n'avais pas anticipé

1. **Un extracteur peut être parfait en précision et nul en rappel.** Zéro
   faux positif sur 7 témoins, zéro extraction sur 6 cibles hors échantillon.
   Les deux erreurs ne se compensent pas : la première rassure, la seconde
   condamne.
2. **GD se contredit dans son propre 10-K** — 68 % en Item 1, 70 % en Item 1A.
   Aucune méthode d'extraction, LLM compris, ne peut trancher ce que la source
   n'a pas tranché.
3. **Les définitions divergent sur l'inclusion des ventes militaires
   étrangères.** RTX les exclut et le dit ; LHX et BA les incluent. Les
   pourcentages ne sont donc pas comparables entre émetteurs, même correctement
   extraits.
4. **`[^.]` est un piège sur ces textes** : le point vit à l'intérieur de
   l'ancre (`U.S.`). Deux de mes six motifs étaient morts pour cette seule
   raison, et je l'ai pris pour un échec de la méthode avant de le voir.
5. **Le markdown d'edgartools échappe la ponctuation.** Sans déséchappement,
   LMT semblait mentionner « Government » 8 fois au lieu de 189 — un faux
   négatif que j'ai failli rapporter comme mesure.
6. **Texte brut et markdown ne sont pas alignables.** `tk["Item 1A"]` a des
   frontières fiables mais aucune structure ; le markdown a la structure mais
   des frontières que mes ancres ratent 7 fois sur 19. Les deux moitiés
   nécessaires ne sont jamais disponibles ensemble — c'est ce qui bloque le
   volet B, pas la qualité des dépôts.
7. **7 % de couverture XBRL, et la valeur vaut `1`.** Je m'attendais à une
   couverture faible ; je ne m'attendais pas à ce que le fait servi soit la
   ligne de total, donc informativement vide même là où il existe.

---

# Récapitulatif des coûts mesurés

| | mesuré |
|---|---|
| Clé requise | non (SEC EDGAR, `SEC_EDGAR_USER_AGENT`) |
| Coût | 0 € |
| **Volet A — couverture XBRL** | **8,0 %** tout tag · **7,0 %** `ConcentrationRiskPercentage1` (n = 2 500) |
| Sémantique des faits servis | valeur `1` (= total) chez AXON et NOC |
| **Volet A — extraction texte, en échantillon** | **83 %** (5/6) |
| **Volet A — extraction texte, hors échantillon** | **0 %** (0/6) |
| Faux positifs sur témoins | **0 / 7** |
| Formulations distinctes rencontrées | **12 sur 12 émetteurs** |
| Scan du bulk (2 500 émetteurs) | 62 s · index lu en 0,10 s |
| **Volet B — découpage par item** | **19 / 19** · 23 items par dépôt |
| **Volet B — intitulés isolables** | **7 / 19 = 37 %** |
| **Volet B — couple N / N−1** | **10 / 10** |
| Latence, deux 10-K | 4,0 s · **7,9 s médiane** · 14,0 s |
| Stockage si pré-extraction | quelques centaines de Ko |

---

# Recommandation

**Volet A : abandonner.** La question « dépendance à la commande publique » a
maintenant reçu deux DÉCONSEILLÉ par deux chemins indépendants — la donnée
fédérale (USAspending) et la donnée d'émetteur (10-K). Ce n'est pas un échec
d'exécution : c'est que ni le gouvernement ni la SEC ne publient cette
information sous une forme lisible par machine de façon fiable. La conclusion
est solide, elle mérite d'être considérée comme définitive.

**Volet B : à ta main.** La forme réduite est irréprochable techniquement
(10/10, déterministe, pré-extractible, TTL annuel) mais informativement
mince — une métrique de volume et un lien. Je ne la recommande pas
spontanément ; je ne m'y oppose pas si tu veux le lien de lecture dans le
produit. Si tu la retiens, `basis: "volume_only"` et `titles_available: false`
sont non négociables : ils empêchent le front de promettre un inventaire de
risques qu'on ne sait pas produire.

---

*Rapport non commité. Mesures reproductibles : sondages en scratchpad de
session, aucun fichier ajouté au dépôt.*
