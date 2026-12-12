# Courses aux procurations — le formulaire et ses déposants, aucun jugement

Fichier : `app/services/proxy_contests.py` (bloc `proxy_contests` de
`/ticker/{symbol}/governance`). Mesures :
`docs/phase0/circulaire-gouvernance.md` (R42).

**Décision** : on sert les formulaires de contestation qui visent l'émetteur,
tels que l'en-tête les écrit. Aucune issue, aucun mot « activiste ».

- Le job `proxy_contests` (jeudi 05:00 UTC, watchlist et positions ouvertes) lit
  la SEC ; la route n'ouvre aucun document (84 s pour les 122 en-têtes de DIS).
- **Trois états** : des dépôts ; un zéro **cité** (`total: 0` avec le jour de
  vérification et le début de la fenêtre) ; une absence (`null` et sa raison),
  qui n'est pas un zéro.
- 25 dépôts servis au plus ; le total et le compte par formulaire portent sur
  tous.
- Relu dans la base à chaque requête, hors du cache du reste de la gouvernance,
  et une base muette ne la fait pas tomber.
