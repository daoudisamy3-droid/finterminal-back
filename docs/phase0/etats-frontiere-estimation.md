# R149-1 / P25-1 — où finit le chiffre publié par l'État, où commence l'estimation du FMI

Complément de `etats-budget-dette.md` (R149), écrit avant la première ligne
dans `app/`. Rejouable : `python -m scripts.measure_r149_1_frontiere`.

## Pourquoi cette mesure

R149 a écrit « le WEO ne distingue pas l'observé de la prévision : aucun des
sept attributs de série ne le dit ». **C'était vrai des attributs de SÉRIE, et
faux du message** : la sonde ne lisait que les éléments `Series`. En relisant
la structure du flux (`dataflow/IMF.RES/WEO/latest?references=all`, 3,2 Mo) et
deux séries brutes (France et États-Unis, dette brute) avant d'écrire ce
fichier, un attribut `LATEST_ACTUAL_ANNUAL_DATA` apparaît, **attaché au GROUPE
(pays, indicateur)** (`GROUP_COUNTRY__INDICATOR`), servi dans un élément
`Group` à côté des séries : `2025` pour les deux. C'est la seule lecture faite
avant ces critères, et elle est dite ici.

## Critères, écrits avant la mesure du panel

Panel : les 40 pays du gel de R149 (`etats-budget-dette.json`, `panel.pays`),
pas un autre. Six grandeurs du WEO, deux du GDD, une requête par flux, le panel
dans la clé.

- **C1 — la frontière est servie** : pour chaque couple (pays, grandeur) du WEO
  qui a au moins une valeur, `LATEST_ACTUAL_ANNUAL_DATA` est une année à
  quatre chiffres. **Passe** à 95 % des couples ou plus ; sinon l'écran ne
  pourra pas dire « estimation du FMI » et la ligne se bloque.
- **C2 — la frontière sépare bien** : pour chaque couple, au moins une valeur
  au-delà de la frontière (les prévisions du WEO vont jusqu'à 2031) et au moins
  une en deçà. Un couple dont la frontière dépasse sa dernière année, ou
  précède sa première, est nommé.
- **C3 — la dette longue du GDD** : les attributs de groupe et de série servis,
  relevés tels quels ; si aucun ne date la frontière, c'est écrit, et le GDD
  (qui s'arrête à l'année publiée) est servi sans marque d'estimation.
- **C4 — la taille servie** : une réponse « un pays, huit grandeurs, tout
  l'historique » et une réponse « une grandeur, 40 pays, une année », en JSON
  compact (`separators=(",", ":")`), restent sous 200 Ko. La plus lourde du
  panel est nommée.

## Résultat

**Lu le 2027-01-01 vers 12:20 UTC, depuis le pilote local.** Deux requêtes,
contrôle à valeur connue tenu (dette France 1980 : 21,300088). Gel :
`etats-frontiere-estimation.json` (valeurs et groupes bruts),
`--offline` rejuge sans réseau.

**C1 — non rempli à la lettre : 197 couples sur 228 (86 %)** portent une année
à quatre chiffres. Mais l'attribut est servi sur **228 sur 228** : les 31
autres le portent en **exercice budgétaire**, `FY2024/25` (Inde, Singapour,
Thaïlande, Afrique du Sud, Iran) ou `FY2025/26` (Bangladesh). Et le
rattachement de l'exercice à l'année civile **change d'un pays à l'autre**, et
n'est écrit qu'en texte libre dans `METHODOLOGY_NOTES` :

| pays | exercice | rattachement écrit par le FMI |
|---|---|---|
| Bangladesh | juillet-juin | FY(t-1/t) = CY(t) |
| Iran | avril-mars | FY(t/t+1) = CY(t) |
| Afrique du Sud | avril-mars | moyenne pondérée 0,75 × FY(t/t+1) + 0,25 × FY(t-1/t) |
| Inde, Singapour, Thaïlande | avril-mars, octobre-septembre | non écrit dans la note |

Le critère disait « la ligne se bloque » : il visait une frontière **absente**,
pas une frontière écrite autrement. **Décision, sans rien deviner** : pour
`FYa/b`, une année **avant `a`** est publiée, une année **après `b`** est une
estimation, et les années `a` et `b` sortent `estimate: null` avec la raison
`fiscal_year_straddles` — quelle que soit la convention du pays, ces deux
bornes sont vraies. Les 34 autres pays ont la frontière exacte.

**C2 — rempli** : aucun couple dont la frontière sort de ses valeurs. Frontière
2025 pour 31 pays, 2024 pour 3 (sur chaque grandeur) ; **six années
d'estimation en médiane derrière la frontière** (jusqu'à 2031), sept au plus.
« Dernière année 2026 » de R149 est donc bien une estimation du FMI pour tous.

**C3 — le GDD ne porte AUCUN attribut**, ni de groupe ni de série : 69 couples
servis, zéro frontière. Ses valeurs s'arrêtent à la dernière année reçue (2024
en médiane, R149) ; elles sortent `estimate: null`, raison
`not_marked_by_source`, jamais `false` par défaut.

**C4 — rempli** : un pays, huit grandeurs, tout l'historique : **29,7 Ko** au
plus (Canada), 20,2 Ko en médiane ; une grandeur sur 40 pays pour une année :
3,1 Ko. Loin sous 200 Ko, aucune fenêtre à imposer.

**Éditions lues** (`PUBLICATION_DATE` du jeu) : WEO du **2026-10-13**, GDD du
**2025-09-17** — le GDD a quinze mois ; c'est pourquoi ses années s'arrêtent à
2024, et l'écran doit dater l'édition, pas seulement l'année.

**Le job, rejoué à blanc le même jour** (`python -m scripts.refresh_imf_fiscal
--dry-run`) : 228 séries WEO, 9 433 valeurs, 228 frontières ; 69 séries GDD,
3 809 valeurs, 0 frontière. Deux requêtes.

**Autres attributs servis par le groupe**, gardés pour l'écran :
`BASIS_OF_PROJECTIONS` (212 couples : l'hypothèse de la prévision, ex.
« baseline du CBO de février 2026 » pour les États-Unis), `METHODOLOGY_NOTES`
(222), la composition des administrations et la valorisation de la dette
(228).
