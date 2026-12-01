# La sortie d'un rapport — la chaîne que le pilote lance (lot 24-3)

Le lancement planifié (matin, semaine, mois) appartient au code du pilote, hors
de ce dépôt ; l'envoi Telegram aussi, par le client qu'il a déjà
(`pilote/telegram.py`, `Telegram.envoyer`), avec son propre jeton. **Aucun
jeton Telegram dans Railway ni dans ce dépôt.** Ce dépôt fournit les trois
commandes ; tout ce qu'elles écrivent reste sur le poste, dans `mesures/`
(gitignoré) : un rapport porte le portefeuille.

Depuis `C:\Users\daoud\dev\finterminal-pilote\depot`, pour le rapport du matin
(`hebdo.md` / `weekly`, `mensuel.md` / `monthly` pour les deux autres) :

1. **Rédiger.** `claude -p` reçoit le gabarit comme consigne, avec les outils
   FinTerminal, et `--output-format json` : le texte du rapport est dans
   `result`, l'identifiant de session dans `session_id`. Le pilote écrit
   `result` dans `mesures/rapports/matin-<AAAA-MM-JJ>.md`.
2. **Figer le dossier** (24-1) depuis la transcription de cette session :
   `.venv/Scripts/python -m scripts.report_dossier "%USERPROFILE%\.claude\projects\C--Users-daoud-dev-finterminal-pilote-depot\<session_id>.jsonl" --type morning --template docs/rapports/matin.md`
   Sa sortie nomme le fichier `<id>.json`, écrit dans `mesures/dossiers/`.
   Code 3 : aucun appel FinTerminal, pas de dossier — l'étape 3 se lance
   quand même, sans `--dossier`.
3. **Contrôler et préparer l'envoi** (ce lot) :
   `.venv/Scripts/python -m scripts.report_output mesures/rapports/matin-<AAAA-MM-JJ>.md --dossier mesures/dossiers/<id>.json`
   Écrit à côté `matin-<AAAA-MM-JJ>.envoi.md` (le rapport final : la ligne
   « Statut : » est celle du contrôleur, son tampon en fin de texte),
   `.tampon.json` et `.telegram.json`.
4. **Envoyer** (code du pilote) : chaque chaîne de `.telegram.json`, dans
   l'ordre, par `Telegram.envoyer`. Chacune tient sous le plafond de
   `sendMessage` (4 096 unités) ; un long rapport est coupé aux paragraphes et
   numéroté « (1/3) ». Texte brut : pas de `parse_mode`, les tableaux Markdown
   arrivent tels quels.

Codes de sortie de l'étape 3 : **0** vérifié, sans écart ; **1** marqué « non
vérifié », au moins un écart (listé dans le tampon) ; **3** marqué « non
vérifié », contrôle impossible (dossier ou calculs absents ou illisibles, la
raison est dans la ligne de statut) ; **2** rapport illisible, rien d'écrit.
Avec 0, 1 ou 3 le rapport part : la règle du lot 25 est « un rapport non
vérifié part marqué « non vérifié » », pas « il ne part pas ». Avec 2, le
pilote prévient Daoudi que le rapport n'a pas été rédigé.

Un chiffre calculé par le rédacteur (somme, écart) se déclare dans un fichier
de calculs nommés passé par `--calculs` (forme : `scripts/verify_report_figures.py`).

Refusés en v1 (texte du lot 24) : le PDF (WeasyPrint demande Pango, Quarto
demande Deno et pandoc) et quantstats comme générateur de pages.
