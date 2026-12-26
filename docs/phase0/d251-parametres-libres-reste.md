# D251 (reste) — cinq paramètres libres, et ce qu'ils écrivent dans Redis

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

## Ce qui reste de D251

L'audit sécurité du 2026-12-19 (claude-security, commit `70fc5bd`) a relevé
dix constats sous cette dette. Cinq sont livrés (F15, F21, F29, F46, F57).
**Il en reste cinq, et ils ne disent PAS la même chose** — les confondre serait
appliquer le même correctif à quatre problèmes différents :

| constat | ce que l'audit affirme | la famille du défaut |
|---|---|---|
| **F38** | `limit` libre sur `/macro/eu/series` | **cardinalité** du cache |
| **F45** | dates libres sur les séries FRED | **cardinalité** du cache |
| **F59** | `none` écrit dans la recherche de dépôts empoisonne la clé 24 h | **collision** de clé |
| **F66** | companyfacts brut caché 7 jours, ~12 Go sur l'univers | **volume** d'une entrée |
| **F67** | relevé Yahoo vide gardé 7 jours comme « pas de comptes » | **durée** d'une entrée fausse |

Cardinalité, collision, volume, durée : quatre défauts du même objet, et un
correctif qui en viserait un seul laisserait les trois autres.

## Les critères, décidés AVANT la première lecture

### C1 — la collision (F59) : EXISTE-T-ELLE ?

L'affirmation est vérifiable sans réseau. **Critère : trouver au moins un
couple de requêtes, toutes deux légales par la route servie, dont
l'identifiant de cache est octet pour octet identique.** Si aucun couple
n'existe, F59 est RÉFUTÉ et le lot le dira.

Le soupçon porte sur deux mécanismes qui se composent : une interpolation
`f"{valeur}"` rend `None` quand la valeur est absente, et `Cache.build_key`
**met les parts en majuscules**. Un appelant qui cherche le mot `none` et un
appelant qui ne cherche rien tomberaient alors sur la même entrée.

### C2 — la durée d'un vide (F67) : COMBIEN DE TEMPS ?

**Critère : mesurer le TTL réellement appliqué à un relevé vide.** Sous une
heure, F67 est réfuté ; à 24 heures ou plus, il tient.

Et une question que l'audit ne pose pas, à mesurer aussi : **un relevé vide et
un relevé ILLISIBLE produisent-ils le même payload ?** S'ils se confondent,
une panne passagère de la source se cache sous la même entrée qu'une absence
réelle de comptes, et pour la même durée.

### C3 — le volume contre l'économie (F66) : QUE PAIE-T-ON ?

Retirer le cache du brut n'est pas gratuit : trois payloads parsés le lisent
(`fundamentals_long`, `quarters_10q`, la résolution de CIK), chacun sous son
propre cache au MÊME TTL de sept jours. Son unique bénéfice est donc le cas
« un deuxième payload parsé devient froid dans la semaine » : **une lecture SEC
économisée par symbole, contre le brut gardé une semaine.**

**Critère, décidé d'avance et dans les deux sens :**

- si le brut pèse **moins de trois fois** la somme des parsés, le cache se
  garde — l'économie d'appel vaut sa place ;
- s'il pèse **plus de dix fois**, il saute ;
- entre les deux, on garde et on le dit.

Mesuré sur un panel de huit émetteurs, par le chemin du dépôt
(`EDGARService`, `SEC_LIMITER`), **un seul processus**.

### C4 — la cardinalité (F38, F45) : COMBIEN D'ENTRÉES ?

**Critère : compter les identifiants de cache DISTINCTS qu'un appelant peut
produire sur UNE seule série, en ne faisant varier que les paramètres que la
route accepte.** Au-delà de mille, l'écriture doit être bornée ; en deçà, le
constat est réfuté.

Le compte se fait sur les bornes réelles des routes, pas sur une hypothèse :
les énumérations sont fermées, mais les dates et `limit` ne le sont pas.

## La contrainte qui ne se négocie pas

**Un correctif de cache ne doit JAMAIS changer ce qui est SERVI.** Refuser
d'écrire une entrée est permis ; refuser de répondre ne l'est pas. Un plafond
de taille qui renverrait une erreur, ou une normalisation qui changerait les
bornes demandées, transformerait un défaut de mémoire en défaut de donnée.

Corollaire : tout correctif qui change la forme d'un payload caché bumpe sa
version de clé, et la liste des bumps est au procès-verbal.
