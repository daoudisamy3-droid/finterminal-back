Réponses RÉELLES de l'API Statistics d'Eurostat, capturées le 2026-12-28
(User-Agent générique, aucune clé). Réduites par les filtres de l'appel
lui-même (zones et `sinceTimePeriod`), jamais éditées à la main.

- `prc_hicp_minr.json` : `coicop18=TOTAL&unit=RCH_A&geo=FR,DE,IT,EA20,EA21,US&sinceTimePeriod=2025-09`
- `une_rt_m.json` : `s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT&geo=FR,DE,ES,IT,EA21&sinceTimePeriod=2025-09`
- `namq_10_gdp.json` : `unit=CLV_PCH_SM&s_adj=SCA&na_item=B1GQ&geo=FR,ES,EA20,EA21&sinceTimePeriod=2025-Q1`
- `sts_inpr_m.json` : `indic_bt=PRD&nace_r2=B-D&s_adj=SCA&unit=I21&geo=FR,DE,IT,EA20,EA21&sinceTimePeriod=2025-09`
- `nrg_stk_gasm.json` (R170, capturée le 2027-01-02) : `stk_flow=STKCL_NAT&unit=MIO_M3&geo=FR,DE,IT,CY,SI,EU27_2020&sinceTimePeriod=2022-10` — 251 valeurs (CY à 0 publié, SI à 0 jusqu'à 2022-12 puis absent, DE et EU27_2020 arrêtés à 2026-10).
- `une_rt_m_geo_absent.json` : `une_rt_m` filtré sur `geo=EA20`, zone absente du jeu : 200, `value: {}`.
