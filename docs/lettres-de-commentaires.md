# Lettres de commentaires de la SEC — des lignes datées, pas des échanges

Fichier : `app/services/comment_letters.py`. Mesures :
`docs/phase0/lettres-commentaires.md` (R39).

- Module pur, sur l'index déjà caché par `/filings` : aucun appel de plus.
- Chaque ligne (`UPLOAD`, `CORRESP`) est servie seule. Les regrouper par écart
  de dates ne tient pas (11 sur 19, et le compte change avec le seuil).
- Un `CORRESP` n'est pas toujours une réponse à la SEC : « courrier de
  l'émetteur », sans qualifier l'objet.
- L'index est une fenêtre : la fenêtre et `complete` sont servis à chaque
  réponse, « aucune ligne » veut dire « aucune dans cette fenêtre ».
- Le sujet d'une lettre est dans son texte : il n'est pas servi.
