# D107 — sur quel symbole tombent les achats d'initiés

## 1. Relevé

Le 2026-12-06 au MCP `screener_insider_cluster_buys` (50 premières lignes, jeu
`2026q1`) : `SRZNW`, `SPG-PJ`, `NEWTP`, `BETRW`, `COCHW` sont servis à la place
de l'action. `stage_insiders` construit `{cik: symbol}` sur le périmètre trié :
le dernier symbole d'un CIK écrase les autres.

## 2. Mesure (critères fixés AVANT la lecture du jeu)

Source : le jeu trimestriel Form 345 `2026q1` et `company_tickers_exchange.json`
de la SEC. Le périmètre de production (`financial_metrics`) n'est pas lisible du
pilote : il est approché par les symboles de ce fichier cotés `Nasdaq`, `NYSE`
ou `CBOE`.

Règles comparées, sur les émetteurs à achats qui ont au moins deux symboles :

- **R0** (code servi) : le dernier symbole par ordre alphabétique.
- **R1** : `primary_tickers` (le plus court, puis l'alphabet).
- **R2** (candidate) : le symbole que les déclarants écrivent eux-mêmes
  (`ISSUERTRADINGSYMBOL` de `SUBMISSION.tsv`). Texte mis en majuscules, `.` lu
  `-`, coupé sur tout ce qui n'est ni lettre, ni chiffre, ni `-`. Chaque dépôt
  compte une fois par symbole du CIK qu'il nomme ; le plus nommé gagne, égalité
  départagée par R1. Aucun symbole du CIK nommé : aucune ligne écrite.

Critères :

- **K0** (le périmètre approché vaut-il) : sur les 50 lignes servies ci-dessus,
  R0 rend le symbole servi pour au moins 48 des émetteurs présents.
- **K1** : R2 désigne un symbole pour au moins 95 % des émetteurs à plusieurs
  symboles.
- **K2** : R2 rend `HTGC`, `SPG`, `NEWT`, `SRZN`, `BETR`, `COCH`.
- **K3** : aucun choix de R2 n'a la forme d'un autre papier (suffixe `-P…`,
  `-W…`, `-U…`, `-R…` ; ou cinquième lettre `W`, `P`, `R`, `U` ajoutée à un
  autre symbole du même CIK).
- Les désaccords R1 / R2 sont tous listés et lus.

## 3. Résultat sur `2026q1`, et la règle amendée

`symbole-inities.json` : 969 émetteurs à achats dans le périmètre approché, dont
136 à plusieurs symboles.

| critère | résultat |
|---|---|
| K0 | 49 servis présents, 49 reproduits par R0 (`SRZNW` n'est plus dans le fichier SEC) |
| K1 | 133 / 136 résolus (97,8 %) |
| K2 | cinq sur six ; `SRZN` n'a qu'un symbole dans le périmètre approché, faute de `SRZNW` |
| K3 | **échoue** : `XSLLU`, `ACAAU`, `AACOU`, `WLIIU` (unités de SPAC, que les déclarants écrivent) |

R2 échoue donc telle quelle. Règle amendée **R3** (D107-1), écrite avant la
lecture de `2025q4` :

1. des symboles du CIK, écarter ceux qui ont la forme d'un autre papier (K3) ;
   si tous l'ont, les garder tous ;
2. s'il en reste un seul, c'est lui ;
3. sinon, le plus nommé par les déclarants, égalité départagée par R1 ;
4. aucun nommé : aucune ligne écrite.

Critères, `SRZNW` (CIK 1824893, servi) remis dans le périmètre :

- **L1** : R3 désigne un symbole pour au moins 95 % des émetteurs à plusieurs
  symboles de `2025q4`.
- **L2** : aucun choix n'a la forme d'un autre papier quand le CIK en a un autre.
- **L3** : les désaccords R1 / R3 de `2025q4` sont lus un à un ; aucun ne doit
  désigner une préférence, une dette cotée, un bon ou une unité.
- **L4** : sur `2026q1`, R3 rend les six témoins de K2.

## 4. R3 mesurée

`2025q4` (`symbole-inities-2025q4.json`, jamais lu avant §3) puis `2026q1` :

| critère | `2025q4` | `2026q1` |
|---|---|---|
| L1 résolus / à plusieurs symboles | 129 / 129 | 137 / 137 |
| L2 choix en forme d'autre papier | aucun | aucun |
| L3 désaccords R1 / R3 | 10, lus | 7, lus |
| L4 six témoins | — | les six |

L3, un à un : R3 rend `CCIF`, `SPMC`, `DFDV`, `PFLT`, `AOMR`, `KMPR`, `DCOM`,
`HTGC`, `PRU` là où R1 rend une préférence ou une dette cotée (`CCID`, `SPMA`,
`CHAD`, `PFLA`, `AOMD`, `KMPB`, `DCBG`, `HCXY`, `PFH`) ; `BATRK` et `GLIBK`
contre `BATRA` et `GLIBA` sont deux classes d'actions, la plus déclarée gagne.

Le code livré rejoué sur les deux jeux rend les mêmes choix (0 écart) et le
même nombre de lignes qu'avant (936, 969) : aucun acheteur n'est perdu, 121 et
130 lignes changent de symbole.

## 5. Limites

- Le périmètre est approché (fichier SEC et non `financial_metrics`) ; K0 le
  corrobore sur les 49 lignes servies présentes.
- La forme d'un symbole ne reconnaît ni une dette cotée à quatre lettres
  (`HCXY`) ni une préférence à cinquième lettre `O`, `M`, `N` : la déclaration
  les écarte. Un émetteur à un seul symbole dans le périmètre le garde, quel
  qu'il soit.
- La production ne change qu'à la prochaine relecture du jeu (D57).

## 6. Vu en passant, hors de ce lot

La capitalisation suit encore R1 (`primary_tickers`). Au MCP `screener`
(`sic=6311`, cours du 2026-12-04) : `PRU` à `null`
(`secondary_ticker_of_the_same_cik`) et `PRH`, une obligation à 20,42 $, à
7,00 Md$ ; `CRBG` à `null` et `CRBD` à 8,60 Md$. Ligne D108 de la file.
