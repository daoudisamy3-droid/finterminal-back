# Achats et ventes d'initiés (Form 4 de la SEC)

Fichier : `app/services/edgar_smart_money.py`. Les plans de vente programmée
10b5-1 ont leur fiche : `docs/smart-money-10b5-1.md`.

Ce qui est décidé :

- seuls les achats et ventes **au marché** comptent ; attributions, exercices
  d'options, dons et retenues fiscales sont exclus ;
- un prix manquant donne une valeur `null`, jamais zéro ;
- **asymétrie** : un achat informe, une vente est le plus souvent du bruit.
  Accumulation à partir de deux acheteurs distincts ; distribution réservée aux
  ventes anormales (taille rapportée à la capitalisation, ou grappe de
  vendeurs) ; les ventes ordinaires restent neutres ;
- une même transaction déclarée deux fois compte une fois, le doublon est compté
  à part (`docs/phase0/ventes-doublees.md`, `docs/phase0/achats-sans-prix.md`) ;
- une ligne à quantité déclarée nulle est écartée et comptée
  (`docs/phase0/ventes-vides.md`) ;
- un achat fait par un plan de salariés ou un réinvestissement de dividende
  n'est pas un achat décidé (`docs/phase0/achats-plan.md`) ;
- les ventes programmées sont **montrées** à côté du verdict sans le changer.

Les seuils et leur calibrage sont écrits dans le module.
