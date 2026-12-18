# D203-22 : la gouvernance de FOCL prend 14 s, pour un tableau qui reste vide

Cause et critères écrits le 2026-12-18, **avant** le code et avant de relire le panel.
Rejouer : `python -m scripts.measure_passages_relus`.

## Constat

Circulaire de `FOCL` (EDAP TMS SA ; la file écrivait « Focal Universal » à tort), 4,6 Mo, 676 tableaux, chaîne de `main` (`7265ec9f`) : 14,7 s hors téléchargement, 0 ligne servie.

- **Le temps** : `_titled_grids` est appelée 476 fois et `_titled_sct_table` 6 fois. Chacune reparcourt tout le document
  et relit le texte de chaque passage pour y chercher les mêmes titres : environ les trois quarts du temps sous profil.
- **Le vide** : le tableau est trouvé et bien lu. Trois lignes sur six, celles de 2025, ne font pas le total imprimé
  (Rhodes : 1 740 657 pour 1 742 648 ; Mobeck : 1 006 746 pour 1 007 577 ; Annen : 698 719 pour 713 380) ; les trois de 2024
  tombent juste. La règle de D203-21 admet une ligne fausse sur trois, pas une sur deux. **Elle n'est pas touchée ici.**

## Règle

Les passages courts d'un document (au plus 150 caractères, hors la racine) sont relevés une fois, gardés tant que le
document vit, et servent à toutes les recherches de titre. Aucune règle de lecture ne change.

## Critères (fixés avant lecture)

- **C1** : sur 60 circulaires réelles au moins (les témoins de D203-21, ses trois plus lentes, puis une société sur deux de
  son panel dans l'ordre du fichier), les dirigeants, les administrateurs et le compte des lignes non lues sont
  **identiques** à ceux de `main`.
- **C2** : `FOCL` sous 9 s (le seuil C5 de D203-21).
- **C3** : aucune circulaire ne prend plus de 0,3 s de plus qu'avant.
- **C4** : la mémoire se vide quand le document est libéré.
- **Refus** : une seule valeur différente.

## Résultat (2026-12-18)

77 circulaires lues à la SEC, deux chaînes, un document neuf à chaque lecture (`passages-relus.json`).

| Critère | Résultat |
|---|---|
| C1 | tenu : dirigeants, administrateurs et lignes non lues identiques sur les 77 |
| C2 | tenu : `FOCL` 11,99 s → 2,97 s |
| C3 | **manqué au premier passage, sur une société** : `XAGE` +0,52 s, quatre lectures tournant ensemble. Relue seule, cinq fois par chaîne : 0,73 → 0,81 s en médiane. L'écart venait de la charge du poste |
| C4 | tenu par un test ; une racine qui serait elle-même un passage est exclue, sinon elle se gardait en vie |

Les 77 ensemble : 53,0 → 32,5 s. La plus lente est maintenant `SURG`, 3,2 s. Les petites circulaires perdent quelques
centièmes (`GPUS` 0,07 → 0,10 s). À part, trois lectures chacune, mêmes lignes : `EOG` 0,87 → 0,34 s, `CRWD` 0,71 → 0,30 s.

Temps mesurés sur le poste, hors téléchargement. Celui de la production n'est pas mesuré. Le contenu servi ne change pas,
donc la version du cache non plus (`v92`).
