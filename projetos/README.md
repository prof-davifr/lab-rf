# Projetos

Cada pasta é um projeto completo: a geometria, a simulação no openEMS, os arquivos para a
CNC, os resultados esperados e um roteiro de fabricação e medição.

| Projeto | O que é | Etapas |
|---|---|---|
| [patch_2g45](patch_2g45) | sensor patch de 2,45 GHz para umidade em revestimento de polímero | simular, fabricar, medir no ar e sobre a amostra |
| [patch_3g50](patch_3g50) | o mesmo sensor em 3,5 GHz, mais sensível à água | simular, fabricar, medir no ar e sobre a amostra |
| [patch_5g0](patch_5g0) | sensor patch de 5,0 GHz para umidade; projeto provisório, com convergência da malha ainda não confirmada | investigar a malha e validar antes de fabricar e medir |

O instalador do openEMS Lab copia esta pasta para `Documentos/openEMS-notebooks/projetos`.
Uma reinstalação só copia os projetos novos e nunca apaga o trabalho do aluno.

## Como montar um projeto novo

Copie a pasta `patch_2g45` e mude os arquivos. Em `simular.py`, os valores que mudam com a
frequência (faixa simulada, pulso, eixos dos gráficos e faixa de referência) ficam juntos no
começo do arquivo. Um projeto tem:

- `geometria.py`: as dimensões, numa fonte única, e a gravação do Gerber e do desenho
  cotado;
- `simular.py`: as simulações no openEMS e os resultados esperados em `resultados/`;
- `comparar.py`: a comparação da medição (Touchstone) com a simulação;
- `LEIA-ME.md`: o roteiro para o aluno.

Para a fabricação e a medição, o roteiro aponta para os guias gerais:
[guia da CNC](../fabricacao/GUIA_CNC.md) e [guia do VNA](../medicao/GUIA_VNA.md).
