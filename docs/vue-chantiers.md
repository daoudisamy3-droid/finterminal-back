# La vue que Daoudi ouvre — comment la tenir

Page : **Chantiers FinTerminal**, <https://claude.ai/artifact/U4ME45vGdQZpJ8sia6Av3j>.
Il l'ouvre depuis son téléphone pour savoir si ça tourne et sur quoi. Elle est
faite depuis le type Dashboard : chaque chiffre y vient d'une source citée,
aucun n'est écrit dans la page.

Le dépôt est **privé**, donc aucune page web ne peut lire `docs/chantiers.md` en
direct. La page porte sa propre copie de l'état, et `docs/etat-chantiers.json`
en est la source. Les deux se tiennent ensemble, dans la même PR.

## Le fichier

`docs/etat-chantiers.json` porte quatre listes, et la page lit chacune comme une
source distincte du même fichier :

| liste | ce qu'elle porte |
|---|---|
| `routine` | une seule ligne : `statut`, `chantier`, `mis_a_jour`, `reveil_precedent`, `reveil_prochain`, `cadence` |
| `barre` | les compteurs : `feuilles_livrees`, `feuilles_total`, `lots_livres`, `lots_total`, `dettes_ouvertes`, `pr_ouvertes` |
| `chantiers` | une ligne par lot et par dette : `ref`, `type`, `titre`, `etat`, `pr`, `note` |
| `journal` | la plus récente en tête : `date`, `etape`, `resultat`, `suite` |

Les compteurs de `barre` dérivent de `chantiers` et de `docs/feuilles.json` (une
feuille de l'arbre, ses lignes de la file). Seul `pr_ouvertes` est un relevé :
`python -m scripts.format_etat_chantiers --pr-ouvertes N` l'écrit avec son heure.

`statut` vaut `EN COURS` ou `AU REPOS`, en capitales — la page ne fait battre son
point que sur `EN COURS`, comparé à cette valeur exacte.

**Et `etat` se compare à la chaîne EXACTE `LIVRÉ`, avec son accent.** La page le
teste en cinq endroits (`etat === "LIVRÉ"` et `etat !== "LIVRÉ"`) : une ligne
écrite **`LIVRE`** s'affiche donc comme NON livrée, elle sort du compteur de la
barre et elle reste dans la carte « Reste ». Mesuré le 2026-11-09 : quatre lots
livrés — 7b, 8b-3, 9a, 9b — étaient invisibles pour cette raison, écrits sans
accent par un script. Les trois autres valeurs ont le même piège : `PRÊT`,
`BLOQUÉ`. Un script qui écrit ce fichier doit donc écrire les accents, et la
vérification tient en une ligne :
`grep -c '"etat": "LIVRE"' docs/etat-chantiers.json` doit rendre **0**.

**`mis_a_jour` est le champ qui compte.** Un statut servi sans son heure ne
permet pas de distinguer « au repos » d'un réveil mort en cours de route. C'est
la même règle que `data_age_days` sur le short interest FINRA et que
`settlement_date` ailleurs : l'âge d'un signal se voit, jamais masqué.

## Deux écritures par réveil, et c'est le point

**Au début**, dès le chantier choisi et avant de travailler : `statut` à
`EN COURS`, `chantier` à sa référence et son titre court, `mis_a_jour` à
maintenant. Puis pousser (procédure ci-dessous).

**À la fin**, avant de rendre la main : `statut` à `AU REPOS`, `chantier` à
`—`, `reveil_precedent` à ce qui vient d'être fait, `reveil_prochain` au prochain
passage du cron, `mis_a_jour` à maintenant. Les compteurs de `barre`, les lignes
de `chantiers` et l'entrée de `journal` sont mis à jour dans la même passe.

Sans la première écriture, la page ne montre jamais rien en cours : un réveil
dure quelques minutes, et elle serait toujours consultée entre deux.

## Pousser le fichier dans la page

1. `Artifact` avec `url` de la page, `asset: true`, `file_path` =
   `docs/etat-chantiers.json`. La réponse donne une url `/_blob/<id>`.
2. `ArtifactData` `action: "get"`, collection `datasets`, doc `routine`, pour lire
   sa `version` ; pareil pour `barre`, `chantiers` et `journal`.
3. `ArtifactData` `action: "batch"` : **quatre** `update`, un par source, chacun
   avec son `if_version`, posant `source.url` à la nouvelle url — `kind` `"file"`,
   `name` `"etat-chantiers.json"`, `format` `"json"` inchangés — et `updated`
   ainsi que `edit` à maintenant.

Les quatre sources pointent le **même** fichier : oublier l'une des quatre laisse
une partie de la page sur l'ancienne version, ce qui est pire qu'une page vieille
en entier, parce que rien ne le dit.

**Si ces deux outils ne sont pas disponibles dans la session**, ne pas forcer :
l'écrire une fois dans `docs/doctrine-agent.md`, le dire dans le journal, et
s'arrêter là. Le fichier du dépôt reste la source, et une session locale remettra
la vue à jour.

## Le piège qui a coûté la première version de la page

`dash.loader` appelle sa fonction avec **un objet** — `fn({answer, call, args, read})`
— et non avec la réponse. Écrire `fn: (etat) => etat.barre` lit `.barre` sur
l'enveloppe, rend `undefined`, et toute la page s'affiche en `—` sans aucune
erreur visible. La forme juste est `fn: ({ answer }) => answer.barre`.

Le diagnostic se lit dans la page elle-même : `ArtifactData` `action: "get"`,
collection `data/users/me`, doc `runs`. Il nomme la source en échec, le message,
et **les clés de la réponse** telle que la page l'a reçue — c'est ce qui a permis
de voir que l'enveloppe n'était pas la réponse. Le lire avant de deviner.
