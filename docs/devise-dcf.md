# La devise du DCF — décision du 2026-10-04

**Mesure qui fonde cette décision : `docs/phase0/devise-dcf.md`** (883 lignes,
six mesures M1→M6, panel et sondes nommés). Ce document-ci ne mesure rien : il
tranche, et dit ce que la décision coûte.

La question posée au chantier était : **quel taux de change pour un exercice
clos — clôture, moyen, ou jour ?**

La mesure répond d'abord que **la question est mal posée**, puis qu'elle **ne
débloque rien aujourd'hui**. Les deux réponses comptent, et la seconde commande
ce qui est livré.

---

## D1 — Le taux suit la NATURE de la grandeur, pas l'exercice

**Il n'y a pas un taux par exercice clos. Il y en a deux**, et le choix entre
eux ne dépend pas de la date mais de ce qu'on convertit.

Le témoin n'est pas une doctrine recopiée, c'est un émetteur qui a publié les
deux colonnes. **Diageo sert 54 périodes dans les DEUX devises** (20-F 2023 et
2024, GBP et USD) : le rapport entre deux colonnes d'une même ligne **est le
taux que l'émetteur a réellement appliqué**. Mesuré sur l'exercice clos au
2022-06-30 :

| grandeur | recoupe | écart | écart à l'autre candidat |
| --- | --- | --- | --- |
| les **12 lignes de FLUX** (produits, résultat, capex, D&A) | le taux **MOYEN** de l'exercice | **−0,21 %** | +9,79 % de la clôture |
| les **13 lignes de POSITION** (dette, trésorerie, les 3 jambes du BFR) | le taux de **CLÔTURE** | **−0,03 %** | −9,13 % de la moyenne |

Exercice 2023-06-30 : **−0,47 %** et **−0,48 %**. Deux exercices, deux fois la
même séparation.

**Donc : taux MOYEN de l'exercice pour les flux, taux de CLÔTURE pour les
positions.** C'est la règle d'IAS 21, mais ce n'est pas pour ça qu'elle est
retenue : elle est retenue parce qu'elle est **mesurée sur les comptes publiés
de l'émetteur**, à 0,2 % et 0,03 % près. Un taux unique — quel qu'il soit — se
trompe de **9,13 %** sur la moitié des grandeurs.

**Le taux du JOUR est écarté** pour un exercice clos : il ne recoupe aucune des
deux colonnes. Il garde un emploi, et un seul : convertir une grandeur
d'aujourd'hui (un cours, une capitalisation).

### D1 bis — Une grandeur n'obéit à AUCUN taux, et elle borne tout le reste

`RetainedEarnings` est à **+45,86 %** du meilleur candidat. Ce n'est pas un
défaut de mesure : les réserves sont une **accumulation historique**, convertie
exercice par exercice au fil de leur formation. Aucun taux d'exercice ne les
retrouve.

Conséquence à retenir avant d'écrire une ligne de conversion : **les capitaux
propres comptables ne sont pas traduisibles** par la règle D1. Toute
valorisation qui s'y adosse hériterait d'une erreur qu'aucun choix de taux ne
corrige.

---

## D2 — La source : BCE `EXR`, et trois limites mesurées qui la contraignent

**Source retenue : le flux BCE SDMX `EXR`**, déjà consommé par le dépôt, sans
clé. Le patron à réutiliser existe : `b3_market_cap.usd_per_brl` (`:363`) — il
rend **`(taux, date)` et jamais un taux nu**, et écrit la date à côté du montant.
Même règle ici : **un taux servi sans sa date et sa source est refusé.**

Trois faits mesurés encadrent cette source :

1. **`EUR` rend 404.** Toutes les paires BCE sont contre l'euro, donc une
   conversion **vers ou depuis l'EUR est une jambe unique**, et toute autre paire
   est **dérivée par division de deux jambes au MÊME fixing** (USD/GBP : 3 264
   fixings communs 2014→2026, zéro jour orphelin). Cette division est une
   opération à **nommer dans le payload**, pas à cacher.

2. **La clé annuelle `.A` EST la moyenne arithmétique des fixings quotidiens —
   écart 0,0 % sur 22 observations** (11 ans × USD et GBP). La BCE sert donc
   nativement le taux moyen de D1… **pour une année CIVILE seulement**. Diageo
   clôt au 30 juin : pour tout exercice décalé, la moyenne **se recalcule depuis
   le quotidien**. Ne pas prendre `.A` pour la moyenne d'un exercice.

3. **La passerelle BCE rend des 504 erratiques, et ce n'est PAS une affaire de
   longueur de fenêtre.** C'est une correction de ma propre conclusion : la
   première mesure annonçait « 10 ans = 200 en 15,2 s, 13 ans = 504 en 30,7 s »
   et j'en avais déduit qu'un historique long devait être **découpé**. Le rejeu
   du même jour dit l'inverse : des fenêtres de **trois** ans ont rendu 504
   **quatre lancements de suite** (l'échec se déplaçant de fenêtre en fenêtre,
   aucun lancement n'aboutissant) pendant qu'une fenêtre de **dix** ans passait
   en **0,5 s**, et la fenêtre de 28 ans **bornée** rendait 504 là où la **même
   série non bornée** rendait 200.
   **Le déterminant est la CHARGE de la passerelle, pas la taille de la
   demande** — et un découpage en fenêtres courtes ne protège donc de rien par
   lui-même. La parade est la **reprise de la MÊME fenêtre** (jusqu'à 4
   tentatives espacées, chacune journalisée), et le **refus de servir un chiffre**
   quand elles échouent toutes.
   Ce qui reste vrai de la première mesure : un 504 se lit « source
   indisponible », pas « requête trop longue » — contre le `httpx.Timeout(30.0)`
   de `ecb.py:127`, le mode de panne **mentirait sur sa cause**.
   **La preuve que ces 504 sont du bruit et non une absence** : les devises qui
   tombent changent d'une passe à l'autre (la première perd JPY, AUD et BRL ; le
   rejeu les obtient et perd EUR, CNY, ZAR, ILS et SGD), et sur la profondeur
   l'une obtient USD en perdant GBP quand l'autre fait l'inverse — **avec, des
   deux côtés, exactement les mêmes 7 106 fixings et les mêmes 53 trous.**

4. **Un taux se sert avec son SENS, pas seulement avec sa date et sa source.**
   Les deux sondes de la Phase 0 calculaient la même paire **en sens opposés** :
   l'une rend **GBP pour 1 USD**, l'autre **USD pour 1 GBP**. Le tableau M5.2
   publié (1,48334 en 2015) est celui de la seconde. Deux mesures justes, et une
   comparaison entre elles aurait confronté un taux à son inverse.
   **Un taux nu est donc interdit sur trois axes et non deux : sa valeur, sa
   date, sa source — et la DIRECTION de la paire.**

**53 jours de semaine sans fixing depuis 2016** (fériés TARGET) : le dépôt a
déjà trois règles de traitement écrites et assumées, on les réutilise plutôt que
d'en inventer une quatrième. **3 exercices de RIO sur 11 ne closent pas un jour
de fixing** : le report arrière est donc la règle, et **la date effectivement
retenue est servie**, jamais la date demandée.

---

## D3 — CE QUI EST LIVRÉ, et pourquoi ce n'est PAS la conversion

**Trancher le change ne débloque AUCUN DCF aujourd'hui. Mesuré, pas supposé.**

Les 7 déposants étrangers que le dépôt porte sont **tous en 20-F**, donc arrêtés
en amont par le verrou du ratio ADR inconnu (`non-us-coverage.md` §6 : aucune
source gratuite fiable). Les 3 dont la devise diffère de l'USD en sont un
sous-ensemble **strict**. Preuve directe : **SAP avec sa devise de cotation
forcée à `"EUR"` reste refusé**, et la raison servie est le ratio ADR, pas la
devise. Par ailleurs **6 des 10** symboles à devise divergente du périmètre n'ont
de toute façon **pas de taux sans risque** (JPY, TWD, CNY, CAD absents de
`RISK_FREE_BY_CURRENCY`), et **la série TWD de la BCE est morte depuis le
2020-10-30**, donc TSM est hors d'atteinte quoi qu'on code.

Écrire un module de conversion aujourd'hui produirait donc du **code
spéculatif qui ne sert aucun émetteur** — ce que la doctrine de ce dépôt
interdit explicitement.

**Mais il y a un défaut réel, et il est armé pour la suite.**

`margin_of_safety_pct` (`dcf.py:1268`) divise **déjà** une valeur par action en
devise de PUBLICATION par un cours en devise de COTATION, **sans aucune garde et
sans aucun champ de devise**. Ce qui empêche le chiffre faux aujourd'hui est
**indirect** : devise divergente → capitalisation `undefined` → WACC `null` →
tout `null`. Or `price` et `shares` sont **remplis même sur refus** (`cap_extra`)
et relus par `build_dcf` (`:1747-1748`). **Seule l'absence de WACC arrête le
calcul.** Qui lèvera le verrou ADR — et c'est le but du dépôt — transformera un
refus franc en **chiffre faux de 15,81 %** (écart maximal mesuré entre candidats
sur un exercice de RIO), **et aucun test existant ne cassera.**

**Donc ce lot livre la GARDE, pas la conversion :**

1. **Un contrôle de devise EXPLICITE** à la conclusion (`dcf.py:1265-1268`) :
   cotation ≠ publication → la marge de sécurité est refusée avec une **raison
   nommée**, au lieu de dépendre d'un `null` de WACC obtenu par accident.
2. **Un champ qui dit en quelle devise le DCF CONCLUT.** Le payload porte
   aujourd'hui **un seul** champ de devise — l'en-tête `currency`, celle de
   publication — et **rien** ne dit la devise de la conclusion. Une valeur par
   action sans sa devise est inutilisable, exactement comme la capitalisation
   sans son unité.
3. **Le facteur de sous-unité reste séparé du change, et il est nommé comme
   tel.** `GBp → GBP` est un facteur **100**, pas un taux. Les confondre est la
   faute mesurée par `docs/pence-total-return.md` (+50,8 % de rendement total
   servi au lieu de +112,2 %). `MINOR_UNIT_PARENT` et `MINOR_UNIT_FACTOR` vivent
   dans `total_return.py`, à côté de l'ensemble des sous-unités, et le module qui
   CONVERTIRA un jour les importera — il ne les recopiera pas.
4. **Un test qui épingle le piège** : lever le verrou de couverture sans la garde
   doit faire ROUGIR la suite. C'est tout l'objet de ce lot.

**Ce qui n'est pas livré, et l'est volontairement** : la lecture d'un taux
d'exercice, la conversion des flux et des positions, la série d'un émetteur ayant
changé de devise. La règle D1 est écrite, datée et sourcée **avant** que le code
en ait besoin — comme la prime de risque Damodaran l'est déjà — pour que celui
qui lèvera le verrou ADR trouve la décision prise et sa mesure, et n'ait pas à la
refaire.

---

## D4 — Deux refus que le change ne peut pas lever, et il faut les nommer

### Le stockage ne garde QU'UNE devise par émetteur — et ce n'est pas un problème de taux

`xbrl_facts.profile()` lit la devise sur le **DERNIER rapport annuel** et
`extract_fundamentals` l'applique à **tous** les exercices ; tout fait dans une
autre devise est **écarté**, et seulement **compté** (`currency_mismatched`,
`other_currencies`). Aucune dimension par exercice n'existe, et le chemin
yfinance (`financialCurrency`) n'en a même pas la possibilité.

Coût chiffré sur le cas réel — **Diageo, GBP → USD, 470 faits écartés**,
8 exercices dont la devise dominante diffère : le résultat opérationnel servi
tombe de **10 à 4 exercices**, et **capex et D&A à 0**. **Le FCFF de Diageo est
donc impossible aujourd'hui** — et aucun taux de change n'y change rien, parce
que les faits sont *jetés avant* qu'un taux puisse s'appliquer.

C'est un défaut **plus gros que celui du taux**, et d'une autre nature. Nommé
ici, non traité dans ce lot.

**Piège de lecture à ne pas redécouvrir** : SAP (25 faits USD) et TM (133) sont
des **faux amis**. Ce sont des traductions de commodité ; leur devise dominante
n'a pas changé. La distinction est **invisible sans descendre à l'exercice** —
donc un compteur de faits en devise étrangère ne suffit pas à conclure à un
changement de devise.

### Les grandeurs qu'aucun taux ne traduit

`RetainedEarnings` (cf. D1 bis) et, plus généralement, tout agrégat de capitaux
propres comptables. Refus nommé plutôt que chiffre converti.

---

## D5 — Trois affirmations du dépôt mesurées FAUSSES, corrigées ici

1. **RIO n'est pas le cas canonique de la devise. Ce n'est même pas un cas.**
   `RIO.L` rend **404** avant d'atteindre une ligne de code de change (le DCF est
   cantonné par `_require_us_coverage`, `^[A-Z]{1,5}$`, vérifié à `ticker.py:2092`
   et `:2202`). Et `RIO` à New York **cote en USD et publie en USD** — relation
   `same`, mesurée : le verrou de devise ne se déclenche jamais sur lui ; il est
   refusé pour `foreign_private_issuer_adr_ratio_unknown`.
   **Le témoin de devise du périmètre est SAP. Le témoin du changement de devise
   est DEO.** Les notes du dépôt qui désignent RIO comme le cas de référence de
   ce chantier sont à lire comme l'illustration d'une *relation* (cotation ≠
   publication), pas comme un cas servi.

2. **`app/services/currency.py` n'existe pas**, et `total_return.py:63-65` le
   cite comme s'il existait. La citation est corrigée en « module à venir », pour
   qu'un lecteur n'aille pas le chercher.

3. **`docs/phase0/working-capital-and-currency.md` et
   `docs/working-capital-and-currency.md` n'existent pas**, et `dcf.py` les cite
   **trois fois** (`:41`, `:48`, `:297`). Corrigé vers les fichiers qui existent
   réellement : **ce document** et `docs/phase0/devise-dcf.md`.
   Rappel du piège inverse, déjà payé : `docs/phase0/currency-conversion.md`
   (782 lignes) et `docs/phase0/retrait-multidevise.md` **ne parlent PAS de ce
   sujet** — ils traitent le type de transaction `CURRENCY_CONVERSION` du
   portefeuille, un mouvement entre poches de devises. Même mot, autre chantier.

---

## Ce qu'il faudra mesurer avant d'aller plus loin

- **Le ratio ADR**, qui est le vrai verrou : tant qu'il est inconnu, la devise ne
  débloque rien. C'est lui qui commande l'ordre des chantiers, pas le change.
- **La devise par EXERCICE** dans `xbrl_facts` (cf. D4) : sans elle, un émetteur
  qui a changé de devise de publication voit son historique tronqué en silence.
- **Le découpage des fenêtres BCE** : la limite de 13 ans a été mesurée, le seuil
  propre ne l'a pas été (comportement erratique : 28 ans rendent 200 en 25,9 s
  quand 13 ans rendent 504 en 30,7 s).
- **Les devises de VOXR.DE et AMX.MX** : la source n'en sert aucune, et VOXR.DE
  est une **ligne du portefeuille**. Le dépôt ne sait ni sa cotation ni sa
  publication.
