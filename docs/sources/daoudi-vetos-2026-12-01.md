# Les vetos de l'équipe du fonds — texte donné par Daoudi

- **Origine** : commentaire de Daoudi (`[Daoudi via Telegram]`) sur le ticket
  `#761`, le 2026-12-01 à 08:24 UTC, en réponse à la question de 24-0
  (« vetos recopiés tels quels » : texte absent de la procédure `morning-note`,
  de `app/` et de `docs/`).
- **Où il vit** : page Équipe du fonds, section « Les règles qui rendent les
  rapports fiables », encadré « Qui peut bloquer quoi ».
- **Décision** : option 1 du ticket, le texte intégral recopié tel quel dans
  chaque gabarit de `docs/rapports/`. Le test `tests/test_report_templates.py`
  vérifie que chaque gabarit porte le bloc ci-dessous **à l'identique**.

## Le bloc recopié (entre les deux lignes `---`, à l'octet près)

---
Qui peut bloquer quoi
- Conformité : veto définitif. Personne ne le lève, ni le gérant ni l’équipe. Une donnée manquante (secteur inconnu, ISIN non rapproché) bloque aussi.
- Risque : veto ferme sur des limites chiffrées. Toi seul peux passer outre, par écrit ; c’est inscrit au registre comme « hors limites, décision client ».
- Trader : bloque un ordre dont les frais dépassent le seuil.
- Contrôleur des rapports : une proposition sans son tampon n’est pas présentée ; un rapport non vérifié part marqué « non vérifié ».
- Data officer : suspend la routine d’un poste dont la source est rouge.
- Gérant : peut ne pas présenter une idée, motif écrit. Il ne lève aucun veto.

Sur la même page, deux règles vont avec. Pour le reporting : « Ne fait jamais : ajouter un chiffre absent des dossiers ; adoucir un veto. » Pour le LLM : « Son influence s’arrête à l’avis : taille, limites et vetos sont des calculs. »
---

## La mise en garde qui l'accompagne (même commentaire)

> Attention : le lot 15 (porte PASS/REVIEW/BLOCK) n’est pas fait. Ces vetos ne
> sont donc vérifiés par aucun code aujourd’hui. Le gabarit recopie leur texte,
> il ne doit pas laisser croire qu’ils ont été appliqués.

D'où, dans chaque gabarit, la phrase fixe qui suit le bloc : « Ces règles sont
recopiées pour mémoire. Aucun code ne les applique encore (lot 15 non fait) :
ce rapport ne dit pas qu'elles ont été vérifiées. »
