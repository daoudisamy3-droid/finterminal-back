# StockCharts ChartSchool — définitions de cinq indicateurs techniques

Lu le **2026-11-17** (vers 07:00 UTC) par le lecteur web du pilote local, pour la
Phase 0 de R32 (`docs/phase0/indicateurs-techniques.md`). Pages HTML vivantes :
aucune date propre, aucune empreinte stable (le gabarit de la page change sans
que le texte change). Seuls les passages utilisés sont transcrits, mot pour mot.

## RSI — `.../technical-indicators/relative-strength-index-rsi`

URL : <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-strength-index-rsi>

- « First Average Gain = Sum of Gains over the past 14 periods / 14. »
- « Average Gain = [(previous Average Gain) x 13 + current Gain] / 14. »
- « Average Loss = [(previous Average Loss) x 13 + current Loss] / 14. »
- « If the Average Loss equals zero, a "divide by zero" situation occurs for RS,
  and RSI is set to 100 by definition. »

## Moyennes mobiles — `.../technical-overlays/moving-averages-simple-and-exponential`

URL : <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/moving-averages-simple-and-exponential>

- « Multiplier: (2 / (Time periods + 1) ) »
- « EMA: {Close - EMA(previous day)} x multiplier + EMA(previous day). »
- « a simple moving average is used as the previous period's EMA in the first
  calculation. »
- « Ideally, for a 100% accurate EMA, you should use every data point the stock
  has ever had in calculating the EMA. » ; le site calcule « back at least 250
  periods (typically much further) ».

## MACD — `.../technical-indicators/macd-moving-average-convergence-divergence-oscillator`

URL : <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/macd-moving-average-convergence-divergence-oscillator>

- « MACD Line: (12-day EMA - 26-day EMA) »
- « Signal Line: 9-day EMA of MACD Line »
- « MACD Histogram: MACD Line - Signal Line »
- « Closing prices are used for these moving averages. »

## Bandes de Bollinger — `.../technical-overlays/bollinger-bands`

URL : <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands>

- « Middle Band = 20-day simple moving average (SMA) »
- « Upper Band = 20-day SMA + (20-day standard deviation of price x 2) »
- « Lower Band = 20-day SMA - (20-day standard deviation of price x 2) »
- **Non dit par la page** : écart-type de population (÷ n) ou d'échantillon
  (÷ n − 1). Le front divise par n ; la Phase 0 le garde et le NOMME, elle ne
  tranche pas sur une source qui ne dit rien.

## ATR — `.../technical-indicators/average-true-range-atr-and-average-true-range-percent-atrp`

URL : <https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-true-range-atr-and-average-true-range-percent-atrp>

- True Range, « the greatest of the following » : « Current High less the
  current Low », « Current High less the previous Close (absolute value) »,
  « Current Low less the previous Close (absolute value) ».
- « the first 14-day ATR is the average of the daily TR values for the last 14
  days »
- « Current ATR = [(Prior ATR x 13) + Current TR] / 14 »
