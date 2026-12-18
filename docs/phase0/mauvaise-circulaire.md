# D203-18 : une circulaire d'assemblée extraordinaire lue à la place de l'annuelle (Modine)

Cause, règle et critères écrits le 2026-12-18, après avoir lu l'index de dix titres nommés (`MOD`, `FFAI`, `ANVS`,
`JSPR`, `LKFN`, `FLNT`, `PGY`, `FORM`, `EOG`, `CRWD`) et **avant** de lire la population et un seul document.
Rejouer : `python -m scripts.measure_mauvaise_circulaire`.

## Constat

`select_proxy` prend la dernière `DEF 14A`. Une convocation extraordinaire se dépose sous la même forme : déposée
après l'annuelle, elle la cache, et toute la fiche gouvernance est vide (paie, ratio, administrateurs).

L'index de la SEC, déjà lu, porte `isInlineXBRL`. Depuis 2023 l'annuelle balise la paie contre la performance ;
une convocation extraordinaire ne balise rien. Chez `MOD`, `FFAI`, `ANVS` et `JSPR`, l'annuelle de 2026 est
balisée et la dernière ne l'est pas. `LKFN` a déposé un simple avis en `DEF 14A` et la vraie circulaire le même
jour en `DEFR14A`, balisée. `FLNT` n'a pas balisé son annuelle de 2026 : la dernière balisée est celle de 2025.

## Règle

- **R1** : la dernière `DEF 14A` balisée reste choisie, comme avant.
- **R2** : si la dernière `DEF 14A` n'est pas balisée, on prend la plus récente `DEF 14A` ou `DEFR14A` balisée
  déposée **au plus 300 jours avant elle**, ou après elle. À défaut, rien ne change.
- **R3** : 300 jours, parce qu'une annuelle suit la précédente d'environ un an : au-delà, la dernière non balisée
  peut être l'annuelle suivante (`FLNT`, 377 jours), et l'on servirait des chiffres périmés.
- **R4** : la circulaire écartée est nommée dans `proxy.later_filing` (forme, date, numéro, lien). Elle n'est pas cachée.

## Critères (fixés avant lecture)

- **C0** : `MOD`, `FFAI`, `ANVS`, `JSPR`, `LKFN` passent à leur circulaire annuelle de 2026 ; `FLNT`, `PGY`, `FORM`, `EOG`,
  `CRWD` ne changent pas.
- **C1** : population entière, toutes les sociétés de `company_tickers.json` dont les index trimestriels de la SEC
  (2025 T1 à 2026 T4) portent une autre `DEF 14A` ou `DEFR14A` à 300 jours ou moins de la dernière. Pour chaque
  société changée, le document écarté est lu : **aucun ne doit être une circulaire annuelle d'un exercice plus récent
  que celui du document choisi**. Le tri est fait par le texte (« annual meeting » contre « special meeting », tableau de
  paie), et tout document écarté qui porte un tableau de paie ou convoque une assemblée annuelle est relu à la main.
- **C2** : sur dix sociétés changées tirées à rang régulier, plus les cinq nommées, la chaîne complète lit la
  circulaire choisie : au moins treize sur quinze servent des dirigeants, et aucune n'en sert moins qu'avant.
- **C3** : le choix ne lit rien de plus que l'index déjà en cache.
- **Refus** : une seule société à qui la règle ferait servir un exercice plus ancien que celui qu'elle sert aujourd'hui.
