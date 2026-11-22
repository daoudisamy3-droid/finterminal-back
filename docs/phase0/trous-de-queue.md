# Phase 0 de la dette D14-b — combien de séries s'arrêtent avant le dernier exercice

**Protocole écrit et commité le 2026-11-22, avant toute lecture.** La sonde est
`python -m scripts.measure_trous_de_queue` ; ses critères sont fixés ici et ne
bougent plus une fois la lecture faite.

## 1. La question

D14 (`docs/phase0/dividende-rs.md` §7) a établi un cas : Reliance (RS) dépose
son dividende versé sous un tag maison depuis son 10-K 2015, absent des
companyfacts par construction. `dividends_paid` est donc servi de 2008 à 2014,
puis `null` jusqu'en 2025. Un seul cas ne dit pas s'il faut une autre lecture
que les companyfacts. **D14-b mesure l'étendue** : sur un panel fixé, combien
de couples (titre, concept) voient une série servie plusieurs années puis
muette jusqu'au dernier exercice de l'entité.

## 2. Pourquoi la lecture passe par les companyfacts, pas par le MCP

La ligne de la file disait « par le MCP ». Deux raisons de lire les
companyfacts depuis le pilote à la place, avec **la fonction même de la route**
(`xbrl_facts.extract_fundamentals`) :

1. le classement du §4 exige les lignes BRUTES de la chaîne (formulaire, durée)
   après l'arrêt, que `ticker_fundamentals_long` ne sert pas ;
2. depuis le 2026-11-22 (`#339`), le pilote joint `data.sec.gov` : la sonde est
   rejouable, ce qu'une série d'appels MCP recopiés ne serait pas.

La sonde ne prend que le CIK de `company_tickers.json`. Un titre dont ce CIK ne
porte aucun fait annuel (cas connu : `XOM`, substitué par la route) sort
`not_measured`, nommé, jamais compté comme « sans trou ». **Recoupement au
MCP** : au moins deux couples du résultat se relisent par
`ticker_fundamentals_long`, et leurs années servies doivent être identiques.

## 3. Le panel, fixé avant la lecture

23 symboles au format US, donc servis par le chemin SEC :

- **portefeuille** (`portfolio_summary` du 2026-11-22, lignes ouvertes et
  closes) : RIO, EOG, TMDX, TTAN, CRWD, NVO, VOXR — `AIXA` est au format US
  mais n'a pas de CIK : elle sortira `not_measured` si `company_tickers.json`
  ne la porte pas ;
- **liste de suivi** (`watchlist` du 2026-11-22) : NAVN, RS, MPWR, KEX, ARDX ;
- **titres déjà figés en Phase 0** (les companyfacts de
  `docs/phase0/bpa-echelle.md`) : AAPL, ASML, BHP, DEO, EQNR, GE, JNJ, SAP, TM,
  WMT, XOM.

AIXA compte dans les 23 ; `6525.T` et `AIXA.DE` sont sur le chemin Yahoo et
hors de la question.

## 4. Les critères, fixés avant la lecture

Pour chaque titre mesuré, `L` = `coverage.years_max` de `extract_fundamentals`
(le dernier exercice que l'entité sert, tous concepts confondus). Pour chaque
concept, `S` = ses années servies.

- **Arrêt de queue** : `|S| ≥ 3` et `max(S) ≤ L − 2` — au moins trois
  exercices servis, puis au moins les deux derniers muets. Un concept à
  `max(S) = L − 1` est compté à part (`lag_one_year`) et n'est pas un arrêt :
  un exercice de retard peut être un dépôt tardif.
- **Trace après l'arrêt**, lue sur les lignes BRUTES des tags de la chaîne du
  concept (toutes taxonomies de l'entité), datées d'une fin postérieure à
  `max(S)` :
  - `interim_only` — lignes présentes, toutes hors rapport annuel (10-Q, 6-K…) :
    l'émetteur publie encore le poste sous un tag standard, mais plus dans son
    rapport annuel — **le motif de RS** ;
  - `annual_rows_filtered` — des lignes de rapport annuel existent mais aucune
    ne passe la règle annuelle : c'est le filtre qu'il faudrait relire ;
  - `silent` — aucune ligne : le poste a quitté les taxonomies standard (tag
    maison) **ou** n'existe plus (dividende supprimé, goodwill déprécié) ; la
    sonde ne tranche pas entre les deux.

Verdict, exclusif, sur le nombre `T` de titres qui ont au moins un arrêt de
queue (RS compris) :

| verdict | condition | suite |
|---|---|---|
| `isolated` | `T` ≤ 1 (RS seul, ou personne) | D14-b se clôt sans code, la limite est nommée : un tag maison n'est jamais servi |
| `spread` | `T` ≥ 2 | D14-b-1 : lire l'instance XBRL du dernier rapport annuel de **ces seuls titres**, un tag maison accepté seulement s'il se chaîne aux années servies (règle K2 de `dividende-rs.md` §4, écart ≤ 0,5 % sur les exercices communs) |

Les trois classes de trace sont publiées avec le verdict mais ne le changent
pas : un `silent` peut cacher un tag maison, et seule l'instance le dira.

La sonde sort en **3 sans rien écrire** si `SEC_EDGAR_USER_AGENT` manque, ou si
une lecture échoue sur le réseau après cinq essais : un refus réseau ne doit
jamais se lire « aucun trou ». Un 404 de la SEC sur un CIK n'est pas une
panne : le titre sort `not_measured`.

## 5. Lancer

```
.venv/Scripts/python -m scripts.measure_trous_de_queue --fetch
```

fige `docs/phase0/trous-de-queue-brut.json` (années servies par concept et
traces brutes, jamais les companyfacts entiers) et écrit
`docs/phase0/trous-de-queue.json`. Sans `--fetch`, la mesure se rejoue sur le
figé.

## 6. Résultats

À remplir après la lecture.
