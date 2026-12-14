# GDELT, recherche d'articles — Phase 0 (R86)

Sonde : `python -m scripts.measure_gdelt collecte` puis `python -m scripts.measure_gdelt`.

## Critères, écrits le 2026-12-14 AVANT toute lecture d'article

**Question** : la recherche GDELT apporte-t-elle, sur les titres détenus et suivis,
une information que `ticker_news` ne sert pas ?

**Panel** — les cinq émetteurs détenus (`portfolio_summary`) et les six suivis
(`watchlist`), le 2026-12-13 à 23:56 UTC. Une requête par émetteur : son nom entre
guillemets, sans forme juridique ; `mode=artlist`, `maxrecords=250`,
`timespan=1week`, `sort=datedesc`. Deux tours, **6 s** entre deux requêtes (la
limite annoncée est 5 s), **aucune reprise**.

**Comparaison** — `ticker_news(<titre>, limit=200)` au MCP, le même soir.

**Article retenu** — son titre porte le nom cherché (comparaison sans casse, sans
accent, sans ponctuation). C'est la seule règle qu'une route pourrait appliquer.
Les articles écartés se comptent par langue. Un doublon (même titre normalisé)
compte une fois.

**Article neuf** — retenu, et ni son titre normalisé ni son adresse ne sont chez
`ticker_news`.

| critère | seuil |
| --- | --- |
| C0 — conditions de l'auteur | usage gratuit permis, obligations relevées |
| C1 — fiabilité | refus 429 et erreurs ≤ 5 % des 22 requêtes |
| C2 — apport en nombre | ≥ 3 articles neufs sur 7 jours pour au moins 6 des 11 émetteurs |
| C3 — apport en contenu | au moins la moitié de l'échantillon porte un fait |

**Échantillon de C3** — les 10 articles neufs les plus récents de chaque émetteur
(tous s'il y en a moins), lus au titre et au domaine, classés en une seule
catégorie :

- `fait` : un événement de l'émetteur (résultats, contrat, produit, direction,
  justice, réglementation, opération, incident) ;
- `avis` : notice automatique (position d'un fonds, mouvement du cours, objectif
  ou note d'analyste, « faut-il acheter ») ;
- `reprise` : le même événement qu'un article déjà compté dans l'échantillon ou
  déjà chez `ticker_news`, sous un autre titre ;
- `hors_sujet` : homonyme, ou nom cité sans que l'article porte sur l'émetteur.

**Décision** — C0 à C3 tenus : une ligne de code s'ouvre (route bornée, limiteur
propre à 1 requête / 5 s). Un seul manqué : R86 se clôt sans code. Aucun seuil ne
bouge après lecture. Ni score de « ton », ni jeu brut.

## C0 — conditions, lues le 2026-12-14

`https://www.gdeltproject.org/about.html`, « Terms of Use » : les jeux de données
du projet sont « available for unlimited and unrestricted use for any academic,
commercial, or governmental use of any kind without fee » ; « any use or
redistribution of the data must include a citation to the GDELT Project » et un
lien vers le site. La page parle des **jeux de données**, pas nommément de la
réponse de l'API, et ne porte aucune date de mise à jour. **C0 tenu**, avec la
citation et le lien obligatoires.

## Résultat — lu le 2026-12-14 à 00:04 UTC, depuis le poste (gel `gdelt.json`)

**C1 manqué : la ligne R86 se clôt sans code.**

| critère | mesuré | verdict |
| --- | --- | --- |
| C0 | usage gratuit, citation et lien obligatoires | tenu |
| C1 | **17 requêtes ratées sur 22** (16 refus 429, 1 panne réseau), à 6 s d'écart | **manqué** (seuil 5 %) |
| C2 | 6 émetteurs sur 11 sans aucune réponse | non mesurable |
| C3 | — | non lu |

- Une requête **isolée**, quelques instants après la collecte, rend encore 429. Le
  texte du refus redit « one every 5 seconds » et renvoie les gros usagers vers un
  jeu de n-grammes (autre produit, non mesuré ici).
- Cinq réponses réussies : `Adobe` 33 articles, **quatre à zéro article** sur une
  semaine (`EOG Resources`, `Insulet`, `ServiceTitan`, `Monolithic Power`). Le
  corps n'a pas été gardé : rien ne dit si ce sont des absences réelles ou des
  réponses vides sous la limite. Une route ne saurait pas le dire non plus.
- `Adobe` : **1 article sur 33** porte le nom dans son titre (en néerlandais) ; les
  32 autres, dont 21 en anglais, sont écartés par la règle du titre.
- `ticker_news` n'a pas été relu : sans réponses, il n'y avait rien à comparer.
  Les homonymes n'ont donc pas été comptés.

**Limite de la mesure** : une seule fenêtre de six minutes, depuis l'adresse du
poste. P19 avait déjà relevé deux 429 sur trois appels le 2026-12-11. Une adresse
de serveur n'a pas été mesurée. Rouvrir seulement si une mesure neuve, critères
écrits d'avance, tient C1 (autre cadence, ou depuis le serveur).
