# Phase 0 de R47 — les sections du 10-K, sous forme réduite

Feuille : *Sections du 10-K : activité, facteurs de risque, MD&A* (Fiche
ticker › News & Filings). Option **B** tranchée par Daoudi sur `#414`
(2026-11-20) : « sous forme réduite avec toutes les infos importantes ».

Protocole écrit et poussé **avant** la lecture du panel (2026-11-24, pilote
local, réveil de 08:10 UTC). Aucun 10-K n'a été ouvert pour l'écrire : ce qui
suit vient de `docs/phase0/phase0_10k_text.md` (volet B, 2026-08-19, mesures
faites en scratchpad, **non rejouables**) et du code d'edgartools 5.49.0.

## 0. Ce qui est acquis, et ce qui ne l'est pas

- Acquis (volet B, 19 émetteurs) : `TenK["Item 1A"]` rend le texte de la
  section sur 19/19, 23 items par dépôt ; le couple N / N−1 sur 10/10 ; 4,0 à
  14,0 s pour deux 10-K.
- Écarté sur mesure : les **intitulés** des facteurs de risque (7/19 = 37 %).
  Ils ne sont pas remesurés ici.
- **Jamais mesuré** : (a) les titres que Daoudi suit (EOG, TMDX, TTAN…),
  aucun n'était au panel ; (b) une fin de section qui déborde, vue seulement
  sur le markdown et pas sur `TenK[...]` ; (c) la **stabilité** d'un compte
  relu deux fois, sans laquelle un jeu stocké se contredit ; (d) **ce qui a
  changé**, pas seulement de combien : la réserve B.4 (« une variation de
  longueur ne dit pas ce qui a changé ») est précisément ce que « toutes les
  infos importantes » demande de lever.

La question : **sur les titres suivis, peut-on servir pour l'activité (Item 1),
les facteurs de risque (Item 1A) et le commentaire de la direction (Item 7),
exercice N contre N−1, le volume, la part de paragraphes repris mot pour mot,
et le début des paragraphes NOUVEAUX — sans résumer, sans juger, à un coût et
un poids tenables ?**

## 1. Panel (15 émetteurs), fixé avant lecture

- Suivis qui déposent un 10-K (portefeuille et watchlist lus au MCP le
  2026-11-24 à 08:15 UTC) : `EOG`, `TMDX`, `TTAN`, `CRWD`, `NAVN`, `RS`,
  `MPWR`, `KEX`, `ARDX`. (`RIO`, `NVO`, `VOXR`, `AIXA.DE`, `6525.T` déposent
  20-F, 40-F ou rien : hors du 10-K par construction.)
- Témoins : `AAPL`, `MSFT`, `BA`, `RTX`, `KO` (couple N/N−1 du volet B) et
  `PLTR` (la plus longue Item 1A du volet B, 298 634 caractères).

Lecture : par edgartools 5.49.0, `Company(sym).get_filings(form="10-K",
amendments=False)`, les **deux plus récents**. Un 10-K/A n'est pas lu.

## 2. Ce qui est figé (`docs/phase0/sections-10k-brut.json`)

Par 10-K : accession, date de dépôt, période, document principal, longueur du
texte entier (`filing.text()`), secondes de téléchargement et d'analyse, et
pour chacun des items `1`, `1A`, `1C`, `7`, `7A` : la longueur du texte rendu
par `TenK["Item X"]` (`null` si absent), puis la même longueur **relue sur un
second objet `TenK`** (stabilité). Pour `1`, `1A`, `7` : la liste des
paragraphes (§3) en empreinte (12 premiers caractères hexadécimaux de SHA-1)
et longueur ; pour `1A` seulement, les **160 premiers caractères** de chaque
paragraphe (sinon le gel pèserait plusieurs Mo).

## 3. Règles, fixées avant lecture

- **Paragraphe** : le texte de la section coupé sur les sauts de ligne, chaque
  morceau aux espaces réduits ; gardé s'il fait **au moins 40 caractères**
  (les intitulés de page, numéros et lignes de tableau courtes tombent).
- **Repris** : un paragraphe de N dont l'empreinte se trouve dans N−1 (même
  item). **Nouveau** : les autres. La part reprise = repris / paragraphes de N.
- **Débordement** : une section plus longue que **50 %** du texte entier du
  dépôt, ou la somme 1 + 1A + 7 plus longue que le texte entier.
- **Section lue** : au moins **1 000 caractères**. En dessous, la section est
  comptée absente (un renvoi « voir ailleurs » ou « non requis » d'une petite
  société n'est pas une section).

## 4. Critères, fixés avant lecture

| | critère | seuil |
|---|---|---|
| **S1** couverture | cellules (émetteur suivi × item 1, 1A, 7) lues sur le dernier 10-K | ≥ 24 / 27 |
| **S2** couple | émetteurs suivis avec N et N−1 lus pour 1A | ≥ 7 / 9 ; chaque absence de N−1 nommée |
| **S3** bornes | débordements (§3) sur tout le panel | 0 |
| **S4** stabilité | longueurs relues identiques, tout le panel, tous items | 100 % |
| **P1** découpage | couples (1A) dont N a au moins 20 paragraphes | ≥ 90 % des couples |
| **P2** non dégénéré | couples (1A) dont la part reprise est entre 5 % et 99 % | ≥ 80 % des couples |
| **P3** à la main | sur 3 suivis tirés au §5 (le plus petit, le médian, le plus grand nombre de nouveaux en 1A), les 3 premiers « nouveaux » relus contre N−1 : vraiment absents de N−1 (ni repris à une virgule près) | ≥ 7 / 9 |
| **C1** coût | secondes par 10-K (téléchargement + analyse), médiane et pire | relevé ; > 5 s en médiane → jeu hebdomadaire, jamais à la requête |
| **C2** poids | bloc servi pour un titre : 3 items × (N, N−1, volume, paragraphes, repris, nouveaux) + liens | ≤ 5 000 o (JSON compact) |
| **C3** poids des nouveaux | 160 premiers caractères de chaque nouveau paragraphe 1A, pire suivi | relevé ; > 30 000 o → plafond de nombre à fixer en R47-1 |

Lecture des issues : S1 à S4 tiennent → le volume N/N−1 et le lien se servent
(la forme réduite du volet B). P1 à P3 tiennent en plus → la part reprise et
les débuts des nouveaux paragraphes 1A se servent aussi. Un P qui tombe :
volume seul, avec `basis: "volume_only"` (B.5).

## 5. Résultats

*À remplir après la lecture.*
