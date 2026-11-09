# Mesure — initiés et détenteurs hors US (yfinance)

Lancé le 2026-11-09, `python -m scripts.measure_inities_hors_us`. Requêtes émises (comptées sur la session) : 61.

| strate | attribut | ok / n | couverture | âge médian (j) | statuts | verdict |
|---|---|---|---|---|---|---|
| hors_us | `major_holders` | 30/30 | 1.0 | — | {"ok": 30, "exception": 1} | servable |
| hors_us | `institutional_holders` | 27/30 | 0.9 | 40 | {"ok": 27, "exception": 1, "empty": 3} | servable |
| hors_us | `mutualfund_holders` | 27/30 | 0.9 | 40 | {"ok": 27, "exception": 1, "empty": 3} | servable |
| hors_us | `insider_roster_holders` | 12/30 | 0.4 | 47.0 | {"ok": 12, "empty": 18, "exception": 1} | partiel |
| hors_us | `insider_transactions` | 12/30 | 0.4 | 13.5 | {"ok": 12, "empty": 18, "exception": 1} | partiel |
| hors_us | `insider_purchases` | 0/30 | 0.0 | — | {"zeros": 30, "exception": 1} | refuse |
| adr | `major_holders` | 5/5 | 1.0 | — | {"ok": 5} | servable |
| adr | `institutional_holders` | 5/5 | 1.0 | 40 | {"ok": 5} | servable |
| adr | `mutualfund_holders` | 5/5 | 1.0 | 40 | {"ok": 5} | servable |
| adr | `insider_roster_holders` | 3/5 | 0.6 | 46 | {"empty": 2, "ok": 3} | servable |
| adr | `insider_transactions` | 3/5 | 0.6 | 46 | {"empty": 2, "ok": 3} | servable |
| adr | `insider_purchases` | 0/5 | 0.0 | — | {"zeros": 5} | refuse |
| us | `major_holders` | 7/7 | 1.0 | — | {"ok": 7} | servable |
| us | `institutional_holders` | 7/7 | 1.0 | 40 | {"ok": 7} | servable |
| us | `mutualfund_holders` | 7/7 | 1.0 | 40 | {"ok": 7} | servable |
| us | `insider_roster_holders` | 7/7 | 1.0 | 10 | {"ok": 7} | servable |
| us | `insider_transactions` | 7/7 | 1.0 | 7 | {"ok": 7} | servable |
| us | `insider_purchases` | 7/7 | 1.0 | — | {"ok": 7} | servable |

## Par symbole

- `RIO.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-02-05), insider_transactions=ok(2026-10-31), insider_purchases=zeros
- `SHEL.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-24), insider_transactions=ok(2026-10-30), insider_purchases=zeros
- `TSCO.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-23), insider_transactions=ok(2026-10-23), insider_purchases=zeros
- `BARC.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-22), insider_transactions=ok(2026-11-02), insider_purchases=zeros
- `GSK.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-31), insider_transactions=ok(2026-10-31), insider_purchases=zeros
- `DGE.L` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-31), insider_transactions=ok(2026-10-31), insider_purchases=zeros
- `AZN.L` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-14), insider_transactions=ok(2026-09-14), insider_purchases=zeros
- `AIXA.DE` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `SAP.DE` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `SIE.DE` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `VOXR.DE` : major_holders=exception, institutional_holders=exception, mutualfund_holders=exception, insider_roster_holders=exception, insider_transactions=exception, insider_purchases=exception
- `ASML.AS` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `MC.PA` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `TTE.PA` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-11-02), insider_transactions=ok(2026-11-02), insider_purchases=zeros
- `ENEL.MI` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `IBE.MC` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `NESN.SW` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `NOVO-B.CO` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `ERIC-B.ST` : major_holders=ok, institutional_holders=ok(2025-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `7203.T` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2022-02-28), insider_transactions=ok(2022-02-28), insider_purchases=zeros
- `6758.T` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `2330.TW` : major_holders=ok, institutional_holders=ok(2026-03-31), mutualfund_holders=ok(2026-03-31), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `005930.KS` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `RELIANCE.NS` : major_holders=ok, institutional_holders=empty, mutualfund_holders=empty, insider_roster_holders=ok(2026-05-20), insider_transactions=ok(2026-05-20), insider_purchases=zeros
- `BHP.AX` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-08-21), insider_transactions=ok(2026-08-21), insider_purchases=zeros
- `CBA.AX` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-29), insider_transactions=ok(2026-09-29), insider_purchases=zeros
- `1398.HK` : major_holders=ok, institutional_holders=ok(2022-03-31), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `PETR4.SA` : major_holders=ok, institutional_holders=empty, mutualfund_holders=empty, insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `VALE3.SA` : major_holders=ok, institutional_holders=empty, mutualfund_holders=empty, insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `SOL.JO` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `LUMI.TA` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `SAP` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `NVO` : major_holders=ok, institutional_holders=ok(2026-06-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=empty, insider_transactions=empty, insider_purchases=zeros
- `RIO` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-24), insider_transactions=ok(2026-09-24), insider_purchases=zeros
- `TM` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-03-25), insider_transactions=ok(2026-03-25), insider_purchases=zeros
- `SHEL` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-09-24), insider_transactions=ok(2026-09-24), insider_purchases=zeros
- `AAPL` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-02), insider_transactions=ok(2026-11-03), insider_purchases=ok
- `EOG` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-30), insider_transactions=ok(2026-10-30), insider_purchases=ok
- `MSFT` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-10-13), insider_transactions=ok(2026-10-13), insider_purchases=ok
- `KO` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-11-02), insider_transactions=ok(2026-11-02), insider_purchases=ok
- `INTC` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-11-02), insider_transactions=ok(2026-11-02), insider_purchases=ok
- `JPM` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-07-27), insider_transactions=ok(2026-09-10), insider_purchases=ok
- `WMT` : major_holders=ok, institutional_holders=ok(2026-09-30), mutualfund_holders=ok(2026-09-30), insider_roster_holders=ok(2026-11-02), insider_transactions=ok(2026-11-02), insider_purchases=ok
