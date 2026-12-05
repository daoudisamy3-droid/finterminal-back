# D104-0 — le calendrier des introductions servi vide

Mesuré le 2026-12-05. Rejouable : `python -m scripts.measure_introductions_vides`
(gel `introductions-vides.json`, `--fetch` pour relire la SEC). Protocole commité
avant la lecture du témoin.

## Constat

`markets_ipo_calendar` sert `source: "finnhub"`, `data: []` : lectures gelées des
27 et 28/11 (`journal-mcp-gel.json`, 44 à 45 octets) et du 05/12 à 20:11 UTC.
`health?deep=true` au même instant : Finnhub `ok`.

## M1 — le témoin SEC (`form.idx`, T4 2026)

Introduction témoin : `424B4` déposé du 30/11 au 04/12 **et** `8-A12B` du même
émetteur au plus 30 jours avant.

| contrôle | valeur |
|---|---|
| C0 : `8-K` sur la semaine (≥ 500) | 993, passe |
| `424B4` de la semaine | 7 |
| introductions témoins | 2 |
| **C1 (≥ 3)** | **tombe** |

Les deux : Research Alliance Corp V (`424B4` 02/12) et Guerrilla RF (`424B4`
04/12, `8-A12B` du 17/11 ; l'index ne dit pas s'il s'agit d'un changement de
place). Par la règle écrite d'avance, **la liste vide n'est pas établie comme
fausse**. Elle n'est pas établie comme vraie non plus.

## M2 — la vraie route, hors réseau

| réponse de Finnhub | servi avant D104 | mis en cache |
|---|---|---|
| `{"ipoCalendar": []}` | `finnhub`, `[]` | oui |
| `{}` | `finnhub`, `[]` | oui |
| `{"ipoCalendar": null}` | `finnhub`, `null` | oui |
| `{"error": "…"}` en 200 | `finnhub`, `[]` | oui |
| `[]` | `finnhub`, `[]` | oui |

Les quatre dernières ne sont pas un calendrier vide.

## Décision

- Sans liste sous `ipoCalendar` : `source: "none"`, `unavailable_reason:
  "unexpected_shape"`, `received_keys` (les clés, jamais les valeurs), rien dans
  le cache de la route. La réponse brute reste 1 h dans le cache du client
  Finnhub : le quota est protégé, la reprise attend au plus une heure.
- Les autres `source: "none"` disent leur raison (`client_missing`,
  `source_unavailable`).
- Une liste vide bien formée est servie comme avant ; l'outil MCP dit qu'elle ne
  prouve pas l'absence d'introductions. L'écran, lui, écrit « Aucune introduction
  en bourse annoncée » : ligne **F77**.

## Non mesuré

Laquelle des cinq formes Finnhub renvoie : aucune clé sur le poste. Le payload du
MCP après déploiement tranchera (au plus une heure après, à cause du cache) :
`source: "finnhub"` = liste vide bien formée ; `unexpected_shape` = les clés
reçues le diront.
