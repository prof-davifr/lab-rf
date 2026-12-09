# Sensor patch de 5,0 GHz para umidade

Este projeto é um ponto de partida para uma antena patch em FR-4, alimentada por linha de microfita com inset e conector SMA de borda. O patch pode ser voltado para um revestimento de polímero sobre metal: a presença de água altera sua permissividade e pode deslocar a ressonância e mudar o S11.

## Dimensionamento

Para a frequência de projeto de 5,0 GHz, FR-4 com permissividade relativa 4,4 e espessura 1,6 mm, as equações clássicas de Balanis para o modo fundamental no ar dão:

| Parâmetro | Valor inicial |
|---|---:|
| Largura W do patch | 18,24 mm |
| Comprimento L do patch | 13,75 mm |
| Permissividade efetiva | 3,887 |
| Linha de aproximadamente 50 Ω | 3,06 mm |
| Profundidade do inset | 4,22 mm |
| Folga de cada lado do inset | 1,00 mm |
| Placa | 26 × 28 mm |

O cálculo usa W = c/(2f) √(2/(εr + 1)), εef = (εr + 1)/2 + (εr − 1)/(2√(1 + 12h/W)), ΔL/h = 0,412 (εef + 0,3)(W/h + 0,264)/[(εef − 0,258)(W/h + 0,8)] e L = c/(2f√εef) − 2ΔL. A linha usa a aproximação de Hammerstad e o inset uma estimativa empírica de Ramesh e Yip; não são calculados pelas equações de comprimento e largura de Balanis. O plano de terra é a face inferior inteira.

Essas dimensões são estimativas iniciais no ar. O plano de terra finito, o SMA, as tolerâncias do FR-4 e a amostra podem deslocar a ressonância e alterar o casamento. Simule e ajuste L e o inset antes de fabricar a versão final. O modelo de água de Debye usado no código dá aproximadamente ε = 74 − j18 a 5,0 GHz e 25 °C; o modelo de mistura CRIM é uma aproximação que deve ser calibrada para o polímero real.

## Ajuste por simulação

A geometria provisória usa L = 13,60 mm, W = 18,25 mm, inset = 5,10 mm, folga = 0,60 mm e linha de 3,00 mm. Os resultados disponíveis com a malha padrão estão em [resultados/README.md](resultados/README.md): o mínimo no ar é 5,081 GHz (S11 de −27,8 dB) e, sobre a amostra seca, 5,008 GHz (−11,1 dB). Com 10% de água, o mínimo é 4,723 GHz (−14,6 dB), um deslocamento de −285 MHz em relação à amostra seca.

**Atenção: a convergência em frequência ainda não foi confirmada.** Em uma comparação com as resoluções da malha da placa e do inset reduzidas de 1,0/0,35 mm para 0,7/0,22 mm, os mínimos mudaram para 4,882 GHz no ar e 4,835 GHz sobre a amostra seca. Os arquivos dessa comparação não estão disponíveis no repositório. Não use este ajuste como projeto final de fabricação antes de investigar a malha e confirmar a convergência com mais resoluções. A folga reduzida e o efeito do desbaste também exigem verificação de fabricação.

## Arquivos e geração

- `geometria.py`: dimensões, cálculo inicial, Gerbers e desenho cotado.
- `simular.py`: simulações no ar e sobre a amostra, gráficos e curvas de calibração.
- `comparar.py`: comparação de arquivos Touchstone medidos com os resultados simulados.
- `gerber/patch_5g0-F_Cu.gbr` e `gerber/patch_5g0-Edge_Cuts.gbr`: cobre superior e contorno, gerados pelos scripts.
- `resultados/`: desenho, curvas, tabelas e arquivos Touchstone gerados localmente.

Execute no ambiente openEMS Lab, nesta pasta:

```bash
python geometria.py
python simular.py              # ambas as etapas
python simular.py --etapa 1    # antena no ar
python simular.py --etapa 2    # antena sobre a amostra
```

O Gerber é visto de cima, em milímetros, com origem no canto inferior esquerdo. As quatro marcas externas auxiliam a remoção do cobre e saem no recorte; a face inferior não deve ser fresada. Consulte o [guia da CNC](https://github.com/prof-davifr/lab-rf/blob/main/fabricacao/GUIA_CNC.md) e confira as dimensões e as folgas antes de fabricar.

## Medição e comparação

Use um VNA, cabo e conector adequados até pelo menos 6 GHz. Para a primeira medição, varra de 4,0 a 6,0 GHz com pelo menos 401 pontos e calibre aberto, curto e carga de 50 Ω na ponta do cabo. Meça a antena afastada de objetos e depois repita sobre a amostra, mantendo posição e espaçamento. Refine a varredura em torno do mínimo observado.

A amostra padrão na simulação tem 10 mm de polímero seco (εr = 4, tangente de perdas = 0,01) sobre metal e um espaçamento de ar de 3 mm. A rotina também simula diferentes frações de água e espaçamentos. Gere os resultados para esta geometria antes de compará-los com medições:

```bash
python comparar.py ar.s1p
python comparar.py --amostra seca.s1p
python comparar.py --umidade seca.s1p umida.s1p
```

Na estimativa de umidade, a referência é a medição da amostra seca e a curva é a calculada em `resultados/calibracao_umidade.csv`. Confirme a calibração com amostras de teor de água conhecido; o espaçamento e a distribuição da água influenciam a resposta. Os resultados simulados são provisórios e devem ser confirmados por convergência de malha e medição.
