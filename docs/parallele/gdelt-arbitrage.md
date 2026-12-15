# GDELT — la divergence tranchée (2026-12-15)

## Le désaccord

Le dépôt portait **deux conclusions opposées sur la même source**, et personne ne les avait
rapprochées :

| Date | Ce qui était écrit | Conséquence |
| --- | --- | --- |
| **11/12/2026** | GDELT **retenu**, avec un budget d'**une requête toutes les 5 secondes** | la source entrait |
| **13/12/2026** | **« 17 requêtes ratées sur 22 »** à 6 secondes d'écart — lot clos **sans code** | la source sortait |

Les deux ne peuvent pas être vraies. Et l'artefact affichait encore GDELT comme retenu à un
endroit, écarté à un autre.

## La mesure qui tranche

Mesure refaite **de zéro le 2026-12-15**, exactement au budget que le 11/12 déclarait tenable :
**22 requêtes, 5 secondes d'attente entre chacune**, sur l'API de documents de GDELT.

```
curl https://api.gdeltproject.org/api/v2/doc/doc?query=oil&mode=artlist&maxrecords=5&format=json
```

**Résultat : 4 requêtes sur 22 en `200`. 18 en échec** — `429` (quota dépassé) sur seize
d'entre elles, et deux connexions qui n'ont rien rendu du tout.

**Le budget du 11/12 ne tient pas.** La première requête passe, la deuxième est déjà refusée.

## La conclusion

**GDELT est écarté, et c'est le relevé du 13/12 qui avait raison.** Mon compte — 18 échecs sur
22 — tombe dans le même ordre de grandeur que le sien — 17 sur 22 — à deux jours et une seconde
d'intervalle de protocole près. **Deux mesures indépendantes, le même verdict.**

La porte fermée est la **porte A** : l'accès. Ce n'est ni la licence ni l'utilité — GDELT est
libre et son contenu serait utile. **C'est qu'on ne peut pas le lire au rythme où il faudrait le
lire.** Et un quota ne se contourne pas : ralentir jusqu'à passer sous son seuil reviendrait à
plusieurs heures pour une seule journée d'actualités.

## Ce que cette divergence apprend

**Le 11/12, la conclusion a précédé la mesure.** « Une requête toutes les 5 secondes » a été
écrit comme un budget *supposé suffisant*, sans qu'une série de requêtes ait été lancée pour le
vérifier. C'est le **troisième cas du même genre** relevé ce mois-ci, après « l'extraction des
vidéos a déjà eu lieu » et « la page compte vingt-et-un lots ».

**La règle qui en sort** : un budget de requêtes n'est pas une hypothèse qu'on écrit, c'est une
série qu'on lance. **Une seule requête réussie ne mesure pas un quota** — elle mesure la
première requête.
