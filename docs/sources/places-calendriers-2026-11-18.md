# Calendriers et horaires publiés par les opérateurs — lus le 2026-11-18

Pages téléchargées depuis le poste de Daoudi (pilote local), `curl_cffi`
(`impersonate="chrome124"`), entre 12:47 et 12:51 UTC, pour la Phase 0 de F11
(`docs/phase0/seances-places.md`). Les fichiers bruts ne sont pas déposés (pages
de 30 à 560 Ko, menus compris) : leur empreinte SHA-256 les identifie, et la
transcription des seuls passages utilisés est
`docs/phase0/seances-places-temoins.json`, recopiée ci-dessous en clair.

| clé | URL | octets | SHA-256 | date que la page se donne |
|---|---|---|---|---|
| nyse | https://www.nyse.com/markets/hours-calendars | 132 025 | `d7741bc3339e7d188ba219beef2799f4df8e44f8c4d7029b6c1709214726f2fd` | aucune |
| nasdaq | https://www.nasdaq.com/market-activity/stock-market-holiday-schedule | 174 876 | `08f606cf09bf57b9fb015ef3757d05e270e685ed46d3f829eaac391667c32014` | aucune |
| tsx | https://www.tsx.com/trading/calendars-and-trading-hours/calendar | 65 193 | `a5a7cf367156b07d876899aebaf0d75d7cee6103cdd32a3015075872c6b36e67` | aucune |
| tsxh | https://www.tsx.com/trading/calendars-and-trading-hours/trading-hours | 66 366 | `30f515aba921adb5737176158f4e97548489a1ee7f035d9861c4eabbb669b291` | aucune |
| lse | https://www.londonstockexchange.com/equities-trading/business-days | 182 460 | `65a70f036c9bec4fbb9f1f963eedc6ac14f509927e00f039f2f27206bfcfca2d` | aucune |
| lse-params.xlsx | https://www.londonstockexchange.com/content/dam/lse/en_us/documents/technical-library/millennium-exchange-and-tradecho-business-parameters.xlsx | 276 230 | `c6779adfc40993c0f4e882957612c860aa6a35d70e804852eb20c460474952d2` | aucune |
| euronext | https://www.euronext.com/en/trade/trading-hours-holidays | 562 175 | `88262373eecab7fc0f0c20c4a997a53742d7e24b497310a4cf46f4b92b1cf961` | aucune |
| xetra | https://www.cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours | 129 898 | `5feff9bc909a507ecafc47d71dc26733960377a0d69bd620eafc2b3e87880359` | aucune |
| jpx | https://www.jpx.co.jp/english/corporate/about-jpx/calendar/index.html | 33 290 | `320a558fa9aa34469e57ae419bd22f430d2560c73dd03d21d13589f4ecd56831` | « Update : Feb. 06, 2026 » |
| jpxh | https://www.jpx.co.jp/english/equities/trading/domestic/01.html | 28 806 | `3be14d97a68aae19b0c4dccce569278989ec47e2a26493adba33328422a5bc35` | aucune |
| hkex | https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours/Securities-Market?sc_lang=en | 244 248 | `9d0f43aae7308b1450436bb21c222428a84402f7e045c41d77167ea288cd7cd6` | aucune |
| krx | https://global.krx.co.kr/contents/GLB/05/0501/0501110000/GLB0501110000.jsp | 144 095 | `77fff1de0798090057b786c9df4128070ee8f3fc3e92d00f739cb645ad83632d` | aucune |
| asx | https://www.asx.com.au/markets/market-resources/trading-hours-calendar/cash-market-trading-hours/trading-calendar | 147 159 | `31d1e2daaad01cbce9fa74c10698e157f14e3328606f279c4ef089e1262b6832` | aucune |
| asxh | https://www.asx.com.au/markets/market-resources/trading-hours-calendar/cash-market-trading-hours | 146 128 | `79ddc2ffdaad33f7fae0ffdc13abb8dd51fd5515396b22bc2e8e2c7cadc49555` | aucune |

Adresses essayées sans succès : `deutsche-boerse-cash-market.com/dbcm-en/...` et
`xetra.com/xetra-en/...` (renvoient vers l'accueil), deux adresses de calendrier
HKEX (404), `asx.com.au/markets/market-resources/asx-trading-calendar` (404),
`euronext.com/en/trade/trading-hours-holidays/euronext-cash-markets` (404). Les
horaires d'Euronext ne sont servis que sur `connect2.euronext.com`, derrière une
connexion client.

## Passages utilisés

**NYSE** — « All NYSE markets observe U.S. holidays as listed below for 2026,
2027, and 2028. » Tableau 2026 / 2027 : New Year's Day jeu. 1 jan. / ven. 1 jan. ;
Martin Luther King, Jr. Day lun. 19 jan. / lun. 18 jan. ; Washington's Birthday
lun. 16 fév. / lun. 15 fév. ; Good Friday ven. 3 avr. / ven. 26 mars ; Memorial
Day lun. 25 mai / lun. 31 mai ; Juneteenth ven. 19 juin / ven. 18 juin
(observed) ; Independence Day ven. 3 juil. (observed) / lun. 5 juil. (observed) ;
Labor Day lun. 7 sept. / lun. 6 sept. ; Thanksgiving jeu. 26 nov. / jeu. 25 nov. ;
Christmas ven. 25 déc. / ven. 24 déc. (observed). « Each market will close early
at 1:00 p.m. … on Friday, November 27, 2026, Friday, November 26, 2027 … » et
« … on Thursday, December 24, 2026. » « Core Trading Session: 9:30 a.m. to
4:00 p.m. ET ».

**Nasdaq** — « 2026 U.S. Stock Market Holiday Schedule » : mêmes dix fermetures
que NYSE pour 2026 ; « Early Close November 27, 2026 1:00 p.m. », « Early Close
December 24, 2026 1:00 p.m. ». « The Nasdaq Stock Market Opens: 9:30 am …
Closes: 4:00 pm ». Aucune année 2027 sur la page.

**TSX** — « 2026 Stock Market Holidays - Stock Markets Closed » : 1 jan., Family
Day 16 fév., Good Friday 3 avr., Victoria Day 18 mai, Canada Day 1er juil., Civic
Holiday 3 août, Labour Day 7 sept., Thanksgiving 12 oct., Christmas Day 25 déc.,
In Lieu of Boxing Day 28 déc. ; « Christmas Eve - Thursday, December 24, 2026* »
avec « * Closing at 1:00 PM (TSX/TSXV) ». 2027 : 1 jan., 15 fév., 26 mars,
24 mai, 1er juil., 2 août, 6 sept., 11 oct., 24 déc.* , 27 et 28 déc. Les « U.S.
Holidays** » sont des jours de « Special Settlement », pas de fermeture.
Horaires (`tsxh`) : « 9:30 AM - 4:00 PM » pour la séance continue.

**London Stock Exchange** — la page ne porte plus les jours passés : elle
commence au « Monday 31 August 2026 Summer Bank Holiday NON-trading day ».
Puis 25 et 28 déc. 2026, 1er jan., 26 et 29 mars, 3 mai, 31 mai, 30 août, 27 et
28 déc. 2027 (« NON-trading day ») ; demi-journées 24 et 31 déc. 2026 et 2027 :
« Markets closing process commences from 12:30 London time ». Horaires
(`lse-params.xlsx`, feuille « Trading Cycles », carnet SETS-L1) : « Regular
Trading *08:00:00 – 16:30 », jour de clôture anticipée « *08:00:00 – 12:30 ».

**Euronext** — « Calendar of business days 2026 », colonne Paris : « Closed »
1er jan., 3 avr., 6 avr., 1er mai, 25 déc. ; « **Half Trading Day » 24 et
31 déc. 2026. « 2027 Holiday Calendar », colonne Paris : « Closed » 1er jan.,
26 mars, 29 mars ; « *Half Trading Day » 24 et 31 déc. 2027. L'heure des
demi-journées n'est pas donnée pour 2026 et 2027 : « End-of-year trading hours …
will be announced in an end-of-year appendix to the Euronext Instructions ». Le
« 14:05 CET » de Paris ne figure que pour 2021.

**Deutsche Börse (Xetra)** — « Non-trading days at Frankfurter Wertpapierbörse
… (Xetra and Börse Frankfurt) » : 2026 jeu. 1 jan., ven. 3 avr., lun. 6 avr.,
ven. 1er mai, jeu. 24 déc.**, ven. 25 déc., jeu. 31 déc.** ; 2027 ven. 1 jan.,
ven. 26 mars, lun. 29 mars, ven. 24 déc.**, ven. 31 déc.** (« ** No trading but
settlement is open »). « Trading on Xetra takes place from Mondays to Fridays
from 9 until 17:30 CET. » « On December 30, 2026, deviating trading hours may
apply. In this case, a circular with the relevant data … will be published. »

**JPX** (« Update : Feb. 06, 2026 ») — « JPX markets are closed on Saturdays,
Sundays, national holidays, and on the dates indicated below. » 2026 : 1, 2,
12 jan. ; 11, 23 fév. ; 20 mars ; 29 avr. ; 4, 5, 6 mai ; 20 juil. ; 11 août ;
21, 22, 23 sept. ; 12 oct. ; 3, 23 nov. ; 31 déc. 2027 : 1, 11 jan. ; 11, 23 fév. ;
22 mars ; 29 avr. ; 3, 4, 5 mai ; 19 juil. ; 11 août ; 20, 23 sept. ; 11 oct. ;
3, 23 nov. ; 31 déc. (jours de semaine seulement). Horaires (`jpxh`) :
« Morning session is from 9:00 am to 11:30 am, while afternoon session is from
12:30 pm to 3:30 pm. »

**HKEX** — la page des horaires porte « 9:30 a.m. - 12:00 noon » et « 1:00 p.m.
- 4:00 p.m. » (et la demi-journée), pas la liste des jours fériés.

**KRX** — la page « Market Closing(Holiday) » rend son cadre et le libellé
« 2026 », mais le tableau se charge en JavaScript : aucune date dans le HTML.

**ASX** — « Trading calendar for ASX cash market products » 2026 : « CLOSED »
1er jan., 26 jan., 3 avr., 6 avr., 8 juin, 25 déc., 28 déc. (ANZAC Day tombe un
samedi) ; « CLOSE EARLY » 24 et 31 déc. : « Normal trading ceases at 14:10
(Sydney time) ». 2027 : « CLOSED » 1er jan., 26 jan., 26 mars, 29 mars, 14 juin,
27 et 28 déc. ; ANZAC Day lun. 26 avril « OPEN » ; « CLOSE EARLY » 24 et 31 déc.
Horaires (`asxh`) : « 09:59:45* - 16:00:00 Open/Normal Trading », « * randomised
15 seconds ».
