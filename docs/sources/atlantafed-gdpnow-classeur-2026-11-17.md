# Atlanta Fed — le classeur du modèle GDPNow, lu le 2026-11-17

Transcription des passages dont R24 (l'estimation du PIB en temps réel) a
besoin : **que vise le modèle, et que vaut-il contre la publication qu'il
vise ?** Les chiffres eux-mêmes sont figés dans `docs/phase0/gdpnow-brut.json`
par `scripts.measure_gdpnow --fetch` ; ici, seulement ce que le document dit
de lui-même. Le reste n'est pas transcrit.

| | |
|---|---|
| document | « GDPTrackingModelDataAndForecasts.xlsx » (classeur Excel, 61 onglets) |
| URL | `https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/gdpnow/GDPTrackingModelDataAndForecasts.xlsx` |
| lien depuis | `https://www.atlantafed.org/cqer/research/gdpnow` |
| téléchargé le | 2026-11-17 à 00:09 UTC, depuis le poste de Daoudi (pilote local) |
| SHA-256 | `891ed121f1d101d54727a023708b6fa01b64dbcae471c5c0e05611fe4ccc8990` (10 987 247 octets) |
| date que le document se donne | dernière estimation datée du 2026-11-09 (onglet `CurrentQtrEvolution`) ; aucune date d'édition imprimée |

**Le classeur n'est pas déposé** : 11 Mo, et il change à chaque estimation
(six à huit fois par mois). Son empreinte ne vaut que pour la lecture du
2026-11-17.

## 1. Ce que porte chaque onglet utilisé (onglet `ReadMe`)

> TrackRecord — Out of sample forecast errors of model's final nowcasts
> before advance GDP release since 2011q3

> CurrentQtrEvolution — Entire history of GDP nowcast for quarter being
> forecasted.

> TrackingArchives — Archives of TrackingHistory tab

> TrackingDeepArchives — Historical archives of GDPNow model forecasts for
> 2011q4 through 2014q1. These real-time forecasts were all made before the
> model went "live" on the Atlanta Fed website.

**Ce qu'on en tire** : le palmarès juge l'estimation **finale**, celle de la
veille de l'estimation avancée du BEA, et pas une estimation du milieu du
trimestre ; les estimations de 2011T3 à 2014T1 ont été produites avant la mise
en ligne du modèle. C'est pourquoi la Phase 0 mesure aussi l'erreur selon le
délai (`docs/phase0/gdpnow.md` §5.4), sur `TrackingArchives` seul (2014T2 et
après).

## 2. Les en-têtes du palmarès (onglet `TrackRecord`, ligne 1)

> Quarter being forecasted · Model Forecast Right Before BEA's Advance
> Estimate · BEA's Advance Estimate · Release Date · Error · Absolute Error ·
> Squared Error

et sous les données :

> Average absolute error 0.7622564909224433 · Root-mean squared error
> 1.1454327707270595

**Ce qu'on en tire** : la cible est l'**estimation avancée** du BEA, pas le
millésime révisé ; l'erreur s'écrit BEA moins modèle. La Phase 0 retrouve les
deux moyennes imprimées (0,762 et 1,145 sur 61 trimestres), ce qui recoupe le
calcul. Deux dates de la colonne « Release Date » sont fausses (2026T3 et
2024T3 datés du dernier jour du trimestre ; les archives portent 2026-10-29 et
2024-10-30).

## 3. La note de FRED sur la même série

Fiche `https://fred.stlouisfed.org/series/GDPNOW`, lue le même jour :

> The final forecasted value (before the BEA's release of the advance
> estimate of GDP) is the static, historical value for that quarter.

**Ce qu'on en tire** : vrai pour 59 trimestres sur 61 ; pour 2025T4 et 2017T3,
FRED garde une estimation antérieure (`docs/phase0/gdpnow.md` §5.3).
