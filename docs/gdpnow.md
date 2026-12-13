# GDPNow — la valeur de FRED, et le classeur d'Atlanta en complément

Fichier : `app/services/atlantafed.py` (le client du classeur Excel public
d'Atlanta, sans clé, derrière `/macro/us/gdpnow` et l'outil MCP
`macro_us_gdpnow`). Mesures : `docs/phase0/gdpnow.md` (R24),
`docs/phase0/gdpnow-blocs.md` (D125).

**Décision** : le classeur apporte le palmarès, l'évolution dans le trimestre et
l'erreur passée à la même position ; il ne remplace pas la valeur FRED.

- **Le client ne lève jamais** : panne, statut différent de 200 ou forme
  inattendue → `None` avec un avertissement, et la route sert la valeur FRED
  sans les blocs du classeur.
- **On ne cache pas le classeur** (11 Mo), seulement son résumé, six heures. Un
  verrou évite deux téléchargements simultanés ; téléchargement et lecture
  passent dans un fil.
- La clé de cache porte la version du client et la forme servie : changer
  l'une invalide les entrées écrites.
