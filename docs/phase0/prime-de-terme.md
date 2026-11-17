# Phase 0 — R58 : la prime de terme à 10 ans (Kim-Wright)

Ligne **R58** de `docs/chantiers.md` (feuille « Prime de terme », P3,
Macro › Courbe & taux réels, source annoncée « FRED THREEFYTP10 », « modèle
Kim-Wright » dans `docs/arborescence-sources.md`). Découpée le 2026-11-17 :
**R58-0** (cette mesure), R58-1 (back), R58-2 (front).

**Ce protocole est commité et poussé AVANT la mesure.** Les sections 1 à 4 ne
bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

- **Rien de ce qui est servi ne la porte** : `THREEFYTP10` n'est dans aucune
  des 72 clés de `macro_us_series` (schéma de l'outil lu le 2026-11-17 à
  23:05 UTC), ni dans `app/`.
- **La mesure ne se fait pas depuis le cloud** : `fred.stlouisfed.org` et
  `api.stlouisfed.org` y sortent en `CONNECT 403` (2026-11-17, 23:05 UTC), et
  aucun outil MCP ne sert la série. La sonde est donc livrée avec ses critères,
  et la lecture se fait **sur le poste** (doctrine : « une Phase 0 se mesure
  par le MCP ou ne se mesure pas »). **Aucune valeur de la série n'a été lue
  avant ce commit.**
- **Une estimation de modèle, pas une prévision.** La doctrine écarte les
  prévisions (`docs/macro-extended.md`, « Séries écartées », GDPNow). La prime
  de Kim-Wright à la date *t* est la décomposition, par un modèle publié par la
  Fed, des rendements **observés** à *t* : elle ne prédit aucune publication à
  venir, et aucune valeur publiée plus tard ne la « réalise ». C'est la famille
  de `RECESSION_PROBABILITY` (Chauvet-Piger), déjà au registre étendu.
  Conséquence de service, fixée ici : la note servie dit « estimation du modèle
  Kim-Wright, non observable sur le marché ».

## 1. Lecture

Une seule passe depuis le poste :

    .venv/Scripts/python -m scripts.measure_prime_de_terme --fetch

Elle fige dans `docs/phase0/prime-de-terme-brut.json` les exports
`fredgraph.csv` (tous les points) de `THREEFYTP10` (prime), `THREEFY10`
(rendement ajusté du même modèle) et `DGS10` (rendement observé du Trésor),
chacun avec son statut HTTP et sa durée, plus de la fiche
`fred.stlouisfed.org/series/THREEFYTP10` les textes « Updated » et « Units ».
Un `.` de l'export est une absence, jamais un 0. Si la prime ne répond pas
200, rien n'est figé et la sonde sort en **3**.

Puis, sans réseau, `.venv/Scripts/python -m scripts.measure_prime_de_terme`
relit le brut et écrit `docs/phase0/prime-de-terme.json`. Brut absent : sortie
**3**, rien d'écrit.

## 2. Ce qui est mesuré

- **S1** nombre de points, premier et dernier point de la prime ;
- **S2** âge du dernier point en jours calendaires à l'heure de lecture ;
- **S3** part des jours du lundi au vendredi sans valeur, du 2000-01-03 au
  dernier point (les fériés du marché obligataire y comptent : le seuil en
  tient compte) ;
- **S4** écart |`THREEFY10` − `DGS10`| sur les jours communs depuis le
  2000-01-03 : part des jours à 0,25 point ou moins, et écart maximal ;
- **S5** durée de lecture de l'export de la prime ;
- **S6** poids des 120 derniers points au format servi (JSON compact,
  `{date, value}`, les plus récents d'abord) ;
- **S7**, informatif : le chemin anticipé des taux courts, `THREEFY10` −
  `THREEFYTP10`, nombre de jours et dernier point.

## 3. Critères, fixés avant la lecture

| | critère | seuil | s'il tombe |
|---|---|---|---|
| C1 | la prime répond sans clé | HTTP 200 et ≥ 1 000 points | rien à servir |
| C2 | la série est vivante | dernier point ≤ 30 jours | série arrêtée ou trop en retard : pas au registre (cas `USSLIND`) |
| C3 | elle est complète | ≤ 5 % de jours ouvrés sans valeur depuis 2000 | trous à nommer avant de servir : R58-1 attend une décision |
| C4 | le modèle colle aux rendements observés | ≥ 95 % des jours à ≤ 0,25 pt de `DGS10` | **ne bloque pas** : l'écart mesuré entre dans la note servie. Absent (export en échec) : `null` nommé |
| C5 | la lecture tient dans une requête | ≤ 5 s | à servir par un cache plus long que celui des quotidiennes |
| C6 | le défaut tient dans le transport | 120 points ≤ 20 Ko | à servir par échantillonnage |

**Verdict** : C1, C2, C3, C5 et C6 tenus → **servir**. Sinon **ne pas servir**
en l'état, avec le critère tombé nommé.

## 4. Ce que « servir » veut dire pour R58-1

Une clé `TERM_PREMIUM_10Y` au registre étendu (`app/services/macro_extended.py`),
groupe `rates`, unité lue sur la fiche (S1/« Units »), quotidienne,
`rate_like` vrai, avec la note du §0 et, si C4 tombe, l'écart mesuré. Elle
devient lisible par `macro_us_series` et par le tableau de bord étendu ;
aucun outil neuf, donc aucun compteur MCP touché. Le chemin anticipé (S7)
n'est **pas** servi : c'est une soustraction de deux sorties de modèle, et la
ligne ne le demande pas.

## 5. Résultats

*(vide jusqu'à la lecture sur le poste)*
