# L'UE a mis sa liste de sanctions derrière EU Login, et son propre catalogue l'ignore

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la mesure. Mesuré le 2026-12-21. **Rien n'a été corrigé, et la suite demande
un « go » de Daoudi.**

## Comment la panne s'est signalée

Pas par une alerte : par le relevé de santé de la production. Le job
`exclusions` a échoué le 2026-12-19 (`exit_code 1`,
`scripts.refresh_exclusions`), et le jeu servi est **périmé de 43 jours pour un
seuil de 10**. C'est la liste d'exclusion éthique — celle qui porte le
filtrage halal. **Deux sources sur huit sont injoignables, et leurs causes sont
de nature OPPOSÉE.**

## `ohchr` : un blocage d'accès, et on n'y touche pas

403 Forbidden depuis le 2026-11-14 sur notre réseau de sortie. Le dépôt l'avait
déjà établi : **ni URL morte** (le PDF du 25/09/2026 a été récupéré entier,
550 Ko, depuis un autre réseau le 2026-11-15) **ni en-tête manquant** (il est
envoyé depuis l'origine). C'est donc un blocage visant notre adresse.

**Contourner une détection ou un blocage est interdit par la règle, sans
exception et quel que soit l'usage annoncé.** Cette source reste donc en
panne, la dernière liste continue d'être servie avec sa date, et **aucune
tentative n'a été faite**. Ce paragraphe existe pour qu'elle ne soit pas
« réparée » par une session future.

## `eu_fsf` : ce n'est PAS la révocation du jeton qui était prévue

La note du dépôt annonçait le bon risque mais la mauvaise forme : *« Le jeton
de l'URL n'est pas un secret (il décode `token-2017`) mais il peut être
révoqué. »* Mesuré, ce n'est pas une révocation.

| sonde | résultat |
|---|---|
| `HEAD` sur l'URL servie | **204**, aucun en-tête utile — l'hôte ne gère pas `HEAD` |
| `GET` en flux, redirections suivies | **200, `text/html`**, et le corps est **la page EU Login** |
| `GET` sur le RSS officiel `/fsd/fsf/public/rss` | **200, 22 738 o, page EU Login aussi — 0 lien de fichier** |

**Tout le chemin `/fsd/fsf/public/` exige une authentification, malgré son nom.**
Notre code voyait un 401 parce qu'il ne suit pas les redirections ; en les
suivant, on atterrit sur le portail d'authentification. Le dépôt lisait donc
« jeton révoqué » là où il fallait lire « mur d'authentification ».

La date concorde : des guides sectoriels situent le passage derrière EU Login au
**2026-11-23**, et notre dernier téléchargement réussi est daté du 2026-12-12.

### Et le catalogue officiel de l'UE annonce encore l'ancienne adresse

C'est le point le plus instructif, et il interdit la réparation évidente. Le
portail open data de la Commission — `data.europa.eu`, l'adresse officielle du
jeu — expose **10 distributions**, et sa distribution XML est :

```
https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw
```

**Exactement l'URL que le dépôt utilise déjà**, c'est-à-dire celle qui exige
maintenant EU Login. Le catalogue porte `modified: 2024-10-22` : il n'a pas été
mis à jour depuis le changement d'accès.

**Il n'existe donc AUCUNE adresse publique de remplacement à trouver**, et
c'est une mesure, pas un renoncement : la source la plus autorisée qui soit —
le publieur lui-même, sur son portail de données ouvertes — ne connaît que
l'adresse fermée.

## Ce qui N'A PAS été fait, et pourquoi

- **Aucune tentative d'authentification**, aucun compte EU Login créé. Créer un
  compte au nom de Daoudi et poser une connexion authentifiée dans un job de
  production relèvent **tous les deux** de ses sept cas réservés.
- **Aucun jeton fabriqué ni deviné.** `token-2017` est lisible, donc la
  tentation d'en essayer d'autres existe : elle est écartée, c'est du
  contournement.
- **Aucune source de substitution adoptée.** `sanctionsmap.eu` expose une API
  publique, mais elle sert des **régimes** de sanctions et non la liste
  nominative FSF : la substituer changerait la donnée servie sous un nom
  inchangé, ce que le dépôt proscrit (cf. l'arbitrage `ECB_MAIN_RATE`).
  Adopter une source est une décision, pas un dépannage.

## L'arbitrage à rendre, et il est à Daoudi

Trois issues, et aucune n'est neutre :

1. **Compte EU Login + connexion authentifiée dans le job.** Rend la source,
   au prix d'un identifiant à détenir, à renouveler et à ne jamais journaliser.
   **Demande son « go » à deux titres.**
2. **Retirer `eu_fsf` du socle**, en consignant que l'UE a fermé l'accès
   public. Le coût mesuré est faible : le dépôt avait relevé **25,9 Mo pour 5
   noms rapprochés exactement**, la plus mauvaise source du lot au rapport
   volume/apport.
3. **Garder la source en panne**, servir la dernière liste avec sa date, et
   l'accepter. C'est l'état actuel — mais il faut alors **que le seuil d'âge
   cesse de crier**, sinon un job rouge permanent finit par ne plus être lu.

**La troisième est l'état de fait et la pire des trois** : un contrôle qui
alerte en continu sur une cause connue et non corrigée devient un contrôle
qu'on n'ouvre plus. C'est le défaut que le pilote a déjà rencontré avec la vue
Chantiers figée en silence.

## Ce que la mesure apprend au-delà de cette source

**Un fichier annoncé « public » par son publieur peut cesser de l'être sans que
son catalogue le dise.** Les huit sources du socle portent toutes une URL en
dur ; sept d'entre elles pourraient suivre le même chemin, et le symptôme
serait identique — un 401, ou pire un **200 qui sert une page de connexion**.
Un socle qui ne vérifie que le code HTTP lirait ce dernier cas comme un
succès.

**Le garde-fou qui manque est nommé ici et non posé** : vérifier que le corps
reçu est bien du format attendu (`<?xml`, en-tête CSV, `%PDF`) et pas du HTML.
Le poser toucherait les huit sources d'un coup, et ce n'est pas la dette du
jour.
