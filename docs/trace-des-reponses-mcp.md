# La trace des réponses MCP : le journal et l'empreinte canonique

Deux modules, deux empreintes, deux usages. Les mesures sont dans
`docs/phase0/journal-mcp.md`, `docs/phase0/dossier-rapports.md` et
`docs/phase0/dossier-transport.md` ; rien n'est recopié ici.

## `app/services/mcp_call_log.py` : chaque réponse servie à un outil est gardée

`relay_get` appelle `record` après chaque réponse de l'API (lots 23-0 / 23-1).

- **L'empreinte `sha256` porte sur les octets servis**, avant toute
  désérialisation : un JSON réencodé dépendrait de l'encodeur.
- **Le corps se garde en `text`, pas en `jsonb`** : `jsonb` réarrange les clés,
  et l'empreinte ne se recalculerait plus depuis la ligne. Corps `NULL` quand la
  réponse dépasse le plafond ou n'est pas un texte que Postgres accepte ; taille
  et empreinte restent.
- **Ajout seul, hors de la chaîne `audit_chain`** : la chaîne recopierait le
  corps entier et sérialiserait les appels. Les deux triggers se passent à la
  main (`python -m scripts.audit_trail_ddl`). Aucune purge.
- **Le journal n'est pas une porte** : une écriture qui échoue va au journal
  applicatif et la réponse part inchangée. Sans `DATABASE_URL`, pas de journal.

## `app/services/canonical_json.py` : l'empreinte que le destinataire peut recalculer

Le connecteur claude.ai réécrit chaque réponse (`2200.0` devient `2200`) :
l'empreinte des octets servis n'est donc pas retrouvable côté lecteur
(131 sur 267 au panel de 24-0, contre 267 sur 267 en forme canonique).

- **RFC 8785 (JCS)** : nombres écrits comme ECMAScript, clés triées par unités
  UTF-16. Aucune dépendance ajoutée.
- Le dossier d'un rapport cite **`body_canonical_sha256`**, jamais l'empreinte
  des octets.
- **Aucune colonne canonique dans le journal** (24-1b) : elle se recalcule à la
  relecture depuis le corps exact (`python -m scripts.find_dossier_calls`,
  lecture seule). Une colonne ajoutée au modèle avant son `ALTER TABLE` ferait
  échouer chaque insertion sans que le client le voie.

## Limites

- Un entier au-delà de 2⁵³ est écrit comme le double le plus proche.
- La réécriture du connecteur est reproduite sur un témoin, son code n'est pas
  lisible : un changement de son côté se verrait au prochain `--freeze`.
