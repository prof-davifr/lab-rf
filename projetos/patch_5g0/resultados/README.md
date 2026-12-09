# Resultados simulados: patch_5g0

Antena: Patch 5.0 GHz: L = 13.6 mm, W = 18.25 mm, inset = 5.1 mm, folga = 0.6 mm, linha = 3.0 mm; placa 26 x 28 mm, FR-4 1.6 mm (er = 4.4)

Referência: borda da placa, na entrada do SMA. Faixa simulada: 4 a 6 GHz.

Estes resultados usam a malha padrão e são provisórios: a convergência em frequência ainda não foi confirmada. Investigue a malha antes de usar a geometria como projeto final de fabricação; veja o [README do projeto](../README.md).

## Etapa 1: antena no ar

| Caso | Ressonância (GHz) | S11 mínimo (dB) | Faixa com S11 < -10 dB (GHz) | Largura (MHz) |
|---|---|---|---|---|
| nominal | 5.081 | -27.8 | 4.968 a 5.193 | 225 |
| FR-4 com er = 4,2 | 5.190 | -26.2 | 5.076 a 5.303 | 227 |
| FR-4 com er = 4,6 | 4.979 | -30.2 | 4.867 a 5.089 | 222 |
| fresa come 0,1 mm por borda | 5.095 | -9.7 | não chega a -10 dB | - |

## Etapa 2: antena sobre o revestimento

Amostra seca: amostra: 10 mm de polímero (er = 4, tand = 0.01) com 0 % de água -> er = 4.00, tand = 0.010; gap 3 mm.

| Água no polímero | er / tand do polímero | Ressonância (GHz) | Deslocamento (MHz) | S11 mínimo (dB) | Faixa com S11 < -10 dB (GHz) | Largura (MHz) |
|---|---|---|---|---|---|---|
| 0 % | 4.00 / 0.010 | 5.008 | +0 | -11.1 | 4.975 a 5.042 | 67 |
| 2 % | 4.55 / 0.029 | 4.965 | -43 | -12.9 | 4.914 a 5.017 | 103 |
| 4 % | 5.13 / 0.045 | 4.915 | -94 | -16.6 | 4.848 a 4.985 | 137 |
| 6 % | 5.75 / 0.059 | 4.857 | -151 | -26.7 | 4.779 a 4.942 | 163 |
| 8 % | 6.40 / 0.072 | 4.793 | -216 | -23.1 | 4.709 a 4.885 | 176 |
| 10 % | 7.09 / 0.084 | 4.723 | -285 | -14.6 | 4.646 a 4.807 | 160 |

Efeito do gap (amostra seca):

| Gap | Ressonância (GHz) | Deslocamento (MHz) | S11 mínimo (dB) | Faixa com S11 < -10 dB (GHz) | Largura (MHz) |
|---|---|---|---|---|---|
| 2 mm | 5.004 | -4 | -10.2 | 4.989 a 5.020 | 31 |
| 4 mm | 5.006 | -3 | -11.5 | 4.966 a 5.046 | 80 |
