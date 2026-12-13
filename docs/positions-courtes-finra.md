# Positions courtes déclarées à FINRA (short interest)

Fichiers : `app/services/finra.py` (client), `app/services/short_interest.py`
(logique pure). Mesures : `docs/phase0/phase0_finra_short.md` ; le compte rendu
de livraison est `docs/phase0/rapport_finra_short.md`. Le volume court quotidien
est une autre famille (`docs/regsho-daily.md`).

Ce qui est décidé :

- **à la demande, par titre, sans ingestion** : une requête suffit et FINRA
  révise des cycles passés, une table se périmerait sans le dire ;
- la clé d'API est optionnelle : la source répond sans, sa documentation
  l'exige pourtant ;
- un budget de débit propre, jamais celui de la SEC ;
- le client ne lève jamais ; une réponse vide (204) est un fait (aucune position
  déclarée), pas une panne ;
- `days_to_cover` est recalculé (FINRA borne le sien), la valeur d'origine est
  servie à côté ;
- la variation sort `null` avec sa raison quand elle ne veut rien dire
  (cycle précédent absent, division d'actions) et les ruptures de série sont
  signalées ;
- un cycle absent reste un trou : ni zéro, ni interpolation ;
- **pas de verdict**.
