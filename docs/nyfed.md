# La Fed de New York : positions des grandes banques et portefeuille de la Fed

Fichiers : `app/services/nyfed.py` (lecture), `app/services/primary_dealers.py`
et `app/services/soma.py` (calcul, sans réseau). Mesures :
`docs/phase0/primary-dealers.md`, `docs/phase0/soma.md`.

API publique sans clé, avec son propre budget d'appels ; chaque lecture est
cachée 6 h, et une panne rend `null`, jamais `0`.

**Positions des primary dealers**

- Depuis la rupture `SBN2024` seule : la NY Fed coupe ses séries à chaque
  révision du formulaire, on ne raboute pas. Le percentile est servi avec sa
  fenêtre.
- Le total Trésor se dit **« y compris TIPS »**, contre le libellé de la
  source : c'est ce que la somme des tranches montre. L'identité est revérifiée
  sur la semaine servie ; si elle casse, l'écart est nommé.

**Portefeuille de la Fed (SOMA)**

- Fenêtre depuis le 2014-05-21, choisie **après** la mesure et dite comme telle
  (arbitrage `#375`).
- La compensation d'inflation des TIPS est servie à part, jamais additionnée au
  total.
- Le profil d'échéances n'est servi que si le détail se rapproche du résumé le
  même jour. Il ne couvre que le Trésor.
