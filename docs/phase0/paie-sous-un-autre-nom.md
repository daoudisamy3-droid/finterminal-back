# D219-5 : la paie d'un patron balisée aussi sous le nom d'un autre (Marqeta, Zillow, Trane)

Protocole, règle et critères (§1 à §4) écrits le 2026-12-18, **avant** de lire le panel neuf ; résultat au §5.
Sonde : `python -m scripts.measure_paie_sous_un_autre_nom --fetch [--neuf]` (lit la SEC, fige), puis sans `--fetch`.

## 1. Ce qui est relevé

Les 26 sociétés du gel de D219 où deux patrons d'un même exercice partagent un montant (43 exercices), circulaire ouverte :

- **La piste de la file ne suffit pas.** Le tableau de paie contredit le second nom chez Credit Acceptance, Zillow et
  Marqeta 2023. Mais un patron parti n'y figure plus : absent chez Citi Trends (Makuen), à tort ; absent aussi chez
  TheRealReal (Julian), alors qu'il a bien touché le même total que Levesque. L'absence ne prouve rien.
- **La circulaire elle-même tranche.** L'émetteur balise le même montant dans deux tableaux : le tableau principal
  (« rémunération contre performance », une ligne par exercice, avec le rendement pour l'actionnaire) et le détail du calcul. Quand il se
  trompe de nom, c'est dans un seul des deux. Marqeta imprime 600 764 une fois sur la ligne 2023, balisé Milotich, et une
  fois dans le détail, balisé Gardner.
- **De vrais codirecteurs sont deux sur la ligne principale** : deux cases, deux noms (Rexford, Warby Parker, IREN,
  Amylyx, Lemonade, Blue Owl, TheRealReal…).

Le nom juste est tantôt celui du tableau principal (Credit Acceptance, Zillow, Trane), tantôt celui du détail (Marqeta,
Citi Trends, Under Armour, XWELL, Alaunos). La place de la balise dit qu'il n'y a qu'une personne, pas laquelle.

## 2. Population

- **Développement** : le gel de D219, 26 sociétés, toutes ouvertes pour écrire la règle.
- **Neuf** : les circulaires de 2023, 2024 et 2025 déjà gelées (D219-2 à D219-4), même filtre. Leurs montants balisés ont
  été lus ; leurs tableaux (où est la balise, le tableau de paie) jamais. Lu une seule fois, règle figée. Beaucoup de
  sociétés y reviennent d'un an sur l'autre : celles absentes du développement sont comptées à part.

## 3. Règle candidate

Deux patrons nommés d'un même exercice ne font qu'une personne quand :

1. chaque montant qu'ils portent tous deux est égal à 1 $ près, un non nul au moins ;
2. pour **chacun** de ces montants, la ligne principale (celle qui porte aussi `TotalShareholderRtnAmt`) n'est balisée
   qu'au nom de **l'un** des deux ;
3. le tableau de paie n'imprime pas ce total pour deux personnes la même année.

Le nom servi (utile seulement s'il reste un autre patron cette année-là) est celui que le tableau de paie confirme, ou le
seul qu'il ne contredit pas ; sinon `null`, jamais un choix.

## 4. Critères

- **C0** : un patron chez `MQ` 2021 et 2022, deux en 2023 (Gardner 600 764, Khalaf 16 294 313) ; un chez `CACC`, `Z`, `TT`
  et `CTRN` 2025, `CEVA` 2023, `UA` 2025 (10 964 002 et 6 932 085), `XWEL` 2023, `TCRT` 2024. `LTC`, IREN, Rexford,
  Amylyx, Warby Parker, Atlassian, TheRealReal et `COCP` gardent leurs codirecteurs.
- **C1** : aucun montant servi ne disparaît ; seule une répétition sort.
- **C2** : chaque exercice modifié est relu dans la circulaire. Deux personnes réelles réunies, une seule fois, et la
  règle est refusée.
- **C3** : les exercices à montants égaux qui restent à deux sont relus eux aussi.
- Règle retouchée sur le développement seulement, jamais après le neuf.

## 5. Résultat (lecture du 2026-12-18)

| | développement (gel de D219) | neuf (circulaires de 2023 à 2025) |
|---|---|---|
| circulaires relues (en erreur) | 26 (0) | 26, de 23 sociétés (0) |
| exercices modifiés | 11, chez 9 sociétés | 19, chez 8 sociétés |
| dont sociétés absentes du développement | sans objet | **7** |
| personnes réelles réunies à tort | 0 | 0 |
| exercices à montants égaux qui restent à plusieurs | 32, chez 17 sociétés | 37, chez 16 sociétés |

- **C0 tenu**, par la vraie chaîne du service : `served`, dans le gel, est ce qu'elle rend. Marqeta 2023 nomme Gardner.
- **C1 et C2 tenus** : les 30 exercices modifiés sont relus. Dans le neuf, trois sociétés donnaient la paie d'une personne à une
  autre (Citi Trends 2021 : Makuen et Sachse ; BJ's Restaurants : Levin et Richmond ; FREYR : Jensen et Steen) ; les autres
  écrivaient deux fois le même patron (Emerson, « Karsanbahi » et « Karsanbhai » ; Celsius ; Provident ; Worksport ; RumbleOn).
- **La condition 3 sert** : Atlassian, circulaire de 2023, n'a qu'une case balisée (Cannon-Brookes) pour deux vrais codirecteurs.
  Sans le tableau de paie, la règle les aurait réunis. Elle ne protège que les trois exercices que ce tableau couvre.
- **Retouche après le neuf, sur le seul nom servi** : Citi Trends clôt en janvier, et son exercice clos en 2022 est daté de 2021 dans
  le tableau de paie. Le nom est donc cherché sur toutes les années de la personne. Aucune sortie des deux panels ne change.

## 6. Ce qui reste

- **C3, de vrais codirecteurs** : ils sont deux sur la ligne principale, ou deux au tableau de paie.
- **C3, des répétitions hors de la règle** : HighPeak 2023 (360 $ d'écart entre deux balises, seul cas encore servi aujourd'hui) ;
  dans le neuf seulement, Euronet et QuinStreet (ligne principale sans nom), Oragenics, Kinetik, Kopin (signe inversé), FREYR 2023
  et RumbleOn 2023 (neuf lignes pour trois patrons, encore six). Leurs circulaires suivantes n'ont plus ce cas.
- **Un exercice de trop, à la date de départ d'un patron** (vu chez Credit Acceptance) : Booth y est balisé 27 416 214 $ au
  2025-11-12, jour de son départ, et non au 31 décembre. `pay_vs_performance` sert donc une ligne « 2025-11-12 » sans rendement ni
  résultat, à côté de 2025. Au MCP le 2026-12-18, `CAT` sert de même une ligne « 2025-04-30 » pour Umpleby, déjà compté dans 2025
  avec Creed. 22 sociétés du gel de D219 ont un total de patron à une date sans moyenne des autres dirigeants, dont Verizon,
  Diamondback et Maplebear ; causes non triées. C'est D219-6.
