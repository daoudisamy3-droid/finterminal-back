# D43-0 — les mêmes ventes d'initiés comptées deux fois, sous deux noms

## 1. Le symptôme (MCP `ticker_insiders('TTAN')`, relu le 2026-11-27 à 11:20 UTC)

Six ventes des 22 et 23/06/2026 sortent à l'identique (date, quantité, prix)
sous `William J.G. Griffith` et sous `ICONIQ Strategic Partners V, L.P. / … /
ICONIQ Strategic Partners V TT GP, Ltd.` : 85, 115, 39 739, 53 295, 590 et 791
titres, soit **94 615 titres et 6,0 M$** de chaque côté, sur 52,0 M$ servis.
`n_sellers` = 7. Verdict `DISTRIBUTION` (69,1 bps pour un seuil de 10).

Hypothèse **non vérifiée** à l'écriture : un administrateur et le fonds qu'il
représente déclarent chacun les mêmes titres.

## 2. Critères, écrits et poussés AVANT toute lecture d'un Form 4

**C1 — la nature, paire par paire.** Une « paire candidate » est deux lignes
servies pour un même titre avec la même date, le même sens (P ou S), la même
quantité et le même prix, sous deux déclarants différents. Pour chaque paire, le
XML des deux Form 4 est lu à la SEC (numéro d'accès, déclarants
`reportingOwner`, case `directOrIndirectOwnership`, `natureOfOwnership`, notes).
Chaque paire est rangée dans UNE classe :

- `meme_depot` : les deux lignes viennent du même numéro d'accès (le service
  lit deux fois un dépôt) ;
- `memes_titres` : deux dépôts, la ligne est en détention **indirecte** (`I`)
  d'au moins un côté, et ce que les dépôts déclarent (nature de la détention,
  notes) désigne **le même porteur** des titres ;
- `titres_distincts` : ce qui est déclaré désigne des porteurs différents
  (par exemple deux détentions directes `D` de deux personnes) ;
- `indetermine` : ce qui est déclaré ne permet pas de trancher.

**C2 — la décision, fixée d'avance par la classe.**

- `meme_depot` : un dépôt se lit une fois ; corriger la lecture.
- `memes_titres` : une transaction n'a eu lieu qu'une fois. Elle compte **une
  fois** dans les titres, les montants et le nombre de cessions ou d'achats ; le
  doublon est **écarté et compté** à part (jamais retiré en silence). Le nombre
  de vendeurs (ou d'acheteurs) distincts compte le porteur une fois.
- `titres_distincts` : rien ne change, ce sont deux transactions.
- `indetermine` : rien n'est écarté (une égalité de chiffres n'est pas une
  preuve) ; la paire est comptée et nommée dans la mesure.

**C3 — une règle lisible dans le dépôt, éprouvée sur un panel.** Égalité de
date, de prix et de quantité ne suffit pas : la règle retenue pour D43-1 doit
s'écrire avec des champs du Form 4. On compte, sur le panel, les paires
candidates par classe : la clé « chiffres égaux » seule se trompe sur toute
paire `titres_distincts`, et c'est ce compte qui dit si une règle plus fine est
nécessaire. Panel choisi par une règle, le même que D42-0 : portefeuille et
watchlist du 2026-11-27, plus le premier pair (`ticker_peers`) de chacun ;
mêmes bornes que le service (180 jours, 50 dépôts au plus par titre).

**C4 — les achats.** Le même doublon côté achats fabriquerait un second
acheteur, donc un `ACCUMULATION` (seuil : deux acheteurs distincts). Compté sur
le même panel : paires candidates côté P, et titres dont le verdict changerait
sans les doublons `memes_titres`. Sur le jeu trimestriel des achats groupés
(`aggregate_insider_buys`), compter les achats d'un même émetteur déclarés à
l'identique (date, quantité, prix) sous deux déclarants, et les émetteurs qui
passeraient sous deux acheteurs sans eux.

## 3. Mesure

À remplir par `scripts/measure_ventes_doublees.py` (gel
`ventes-doublees-mesure.json`).
