# Deutsche Börse — « Final trading session on 30 December 2026 »

Lu le **2026-11-20 entre 09:30 et 09:40 UTC** depuis le poste de Daoudi (pilote
local), `curl_cffi` (`impersonate="chrome124"`), pour F11-0b-1 (Francfort,
`docs/phase0/seances-places.md` §6).

| pièce | URL | octets | SHA-256 | date que la pièce se donne |
|---|---|---|---|---|
| **annonce (PDF, déposée ici)** | https://www.cashmarket.deutsche-boerse.com/resource/blob/5673886/22764993c4b1617c5f465186066344e6/data/Final%20trading%20session%202026.pdf | 158 845 | `d3618ef9738a3cae92909d11d4eaf820ab7b71d1e723c1fa04a21062e9738115` | aucune dans le texte ; fichier créé le 2026-10-29 13:25 (+01:00, métadonnées du PDF) |
| circulaire 049/2026 (Deutsche Börse AG) | https://www.cashmarket.deutsche-boerse.com/cash-en/Stay-Informed/circulars-newsletters/deutsche-boerse-circulars/Final-trading-session-2026-5668166 | 115 953 | `391744538ca40dd490e6ab924d46a6a21e2bea90890aa3b94761c542926ede27` | « Oct 30, 2026 » |
| circulaire 050/2026 (FWB) | https://www.cashmarket.deutsche-boerse.com/cash-en/Stay-Informed/circulars-newsletters/deutsche-boerse-circulars/Final-trading-session-2026-5668164 | 116 090 | `b29b5d263e592ba782e04f97f176311d8c2eef373096f5d0e7ede275a59f7c05` | « Oct 30, 2026 » |
| page du calendrier (relue) | https://www.cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours | 129 899 | `8b3cbe175fce99f55123d41c252d109a310c028998d148703538aa479d128469` | aucune |

Les deux circulaires et la page (menus compris) ne sont pas déposées : leur
empreinte les identifie. `deutsche-boerse-cash-market.com/dbcm-en/newsroom/circulars`
redirige vers l'accueil de `cashmarket.deutsche-boerse.com`, qui liste les deux
circulaires. La page du calendrier (129 898 octets le 2026-11-18, 129 899 ce
jour) porte le lien « Announcement final trading session 2026 », vers le PDF.

## Passages utilisés

**Circulaires 049/26 et 050/26** (texte identique, seul l'émetteur de
l'annonce change) — « This year, the final trading session will take place on
Wednesday, 30 December 2026. » « Trading Participants should consider that
trading on this year's last trading day will close earlier than usual, as in
previous years. » « For details … please refer to the Official Announcement …
under this link: Trade > Trading Calendar ». **Aucune heure dans les
circulaires.**

**Annonce, page 1 (seule page)** — « The final trading session … will take
place on Wednesday, 30 December 2026. The following trading and service times
apply to this trading day. All times are stated in Central European Time
(CET). »

« 2. Market Deutsche Börse Xetra (electronic trading system T7 - MIC: XETR)
from 7.00 a.m. Start of pre-trading / from 8.00 a.m. Start of retail early /
from 8.55 a.m. Opening auction call / from 1.00 p.m. Intraday auction call /
from 2.00 p.m. Closing auction call / from 3.00 p.m. End of post-trading »

« Price determination in the closing auction will take place no earlier than
2.05 p.m. For DAX®, MDAX® and SDAX® instruments, the subsequent Trade-at-Close
period will end at 2.10 p.m. »

**Page du calendrier, relue** — « Trading on Xetra takes place from Mondays to
Fridays from 9 until 17:30 CET. » Liste des jours sans séance inchangée depuis
le 2026-11-18 pour 2026 et 2027.

## Lecture

La séance continue du 30/12/2026 s'arrête quand l'appel de l'enchère de
clôture commence : **14:00 CET**, au lieu de 17:30. C'est l'heure que sert le
calendrier `exchange_calendars` 4.13.2 (`session_close` du 2026-12-30 =
13:00 UTC = 14:00 Europe/Berlin). L'annonce ne dit pas l'heure de début de la
séance continue (l'appel d'ouverture part à 8:55 au lieu de 8:50) : l'ouverture
de 9:00 reste celle de la page, recoupée en F11-0 (C3). L'enchère de midi
(« Intraday auction call » à 13:00) existe aussi un jour ordinaire et le
calendrier ne la sert pas plus ce jour-là qu'un autre : F11-0 l'a jugée hors du
périmètre (« séance continue régulière ; enchères exclues »).
