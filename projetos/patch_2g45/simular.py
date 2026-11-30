"""Simula o sensor patch de 2,45 GHz e grava os resultados esperados em ./resultados.

Roda no openEMS Lab (o mesmo Python dos notebooks):

    python simular.py              # as duas etapas (12 simulações)
    python simular.py --etapa 1    # só a antena no ar (4 simulações)
    python simular.py --etapa 2    # só a antena sobre a amostra (8 simulações)

São 12 simulações, em duas etapas. Leva de 30 a 90 minutos, conforme o computador.
Cada execução também grava o Gerber e o desenho cotado da antena simulada.

Etapa 1, antena no ar: o projeto nominal e três variações de fabricação (er do
FR-4 de 4,2 e 4,6 e a fresa que come 0,1 mm por borda). Serve para validar a placa.

Etapa 2, antena sobre a amostra: o patch fica voltado para um revestimento de
10 mm de polímero (er = 4, tand = 0,01) sobre metal, com 3 mm de ar entre os dois,
como nos notebooks 03 a 05. A água no polímero vai de 0 a 10 % do volume. Duas
simulações extras mostram o efeito de um gap de 2 ou 4 mm.

Modelo:
- substrato FR-4 com perdas, do tamanho da placa;
- cobre de 35 µm com a condutividade do cobre, nas duas faces;
- porta concentrada de 50 ohm na borda da placa, entre a linha e o plano de terra.
  Ela faz o papel do SMA de borda; o plano de referência é a borda da placa;
- amostra: polímero e metal começam na borda do SMA e vão até o contorno;
- ar em volta e contorno absorvente (PML).
"""

import csv
import os
import sys
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from CSXCAD import ContinuousStructure
from CSXCAD.SmoothMeshLines import SmoothMeshLines
from openEMS import openEMS
from openEMS.physical_constants import C0, EPS0

from geometria import AQUI, NOME, Antena, desenhar, gravar_gerber

# Valores que mudam de um projeto para outro (frequência e gráficos)
F_PROJETO = Antena.f_projeto  # GHz, frequência em que se calcula a permissividade da amostra
F_MIN, F_MAX = 2.0, 3.0      # GHz, faixa dos resultados (igual à varredura sugerida no VNA)
F0, FC = 2.5e9, 1.0e9        # pulso gaussiano: 1,5 a 3,5 GHz
X_AR = (2.2, 2.7)            # GHz, eixo do gráfico da antena no ar
X_AMOSTRA = (2.35, 2.55)     # GHz, eixo do gráfico da antena sobre a amostra
FAIXA = (2.400, 2.4835, "Faixa ISM de 2,4 GHz")  # faixa de referência nos gráficos (ou None)

MARGEM_AR = 40.0             # mm de ar entre a placa e o contorno
RES_PLACA = 1.0              # mm, malha sobre a placa
RES_FINA = 0.35              # mm, malha na região da linha e do inset
RES_AR = C0 / (F0 + FC) / 1e-3 / 20  # mm, lambda/20 na maior frequência do pulso
PASTA_RESULTADOS = AQUI / "resultados"


def pasta_simulacao(nome):
    try:  # no openEMS Lab, as simulações ficam na mesma pasta dos notebooks
        from emslab import pasta_simulacao as pasta_lab
        return pasta_lab(nome)
    except ImportError:
        pasta = Path(os.environ.get("EMSLAB_SIMULACOES", Path.home() / "openEMS-simulacoes")) / nome
        pasta.mkdir(parents=True, exist_ok=True)
        return pasta


@dataclass
class Resultado:
    nome: str
    antena: Antena
    f: np.ndarray        # GHz
    s11: np.ndarray      # complexo, referência na borda da placa
    zin: np.ndarray      # ohm
    duracao: float = 0.0
    amostra: "Amostra" = None

    @property
    def s11_db(self):
        return 20 * np.log10(np.abs(self.s11))

    def ressonancia(self):
        """Frequência (GHz) e |S11| (dB) do mínimo, com interpolação por parábola."""
        y = self.s11_db
        i = int(np.argmin(y))
        if 0 < i < len(y) - 1:
            a, b, c = y[i - 1], y[i], y[i + 1]
            k = 0.5 * (a - c) / (a - 2 * b + c)
            return float(self.f[i] + k * (self.f[1] - self.f[0])), float(b - 0.25 * (a - c) * k)
        return float(self.f[i]), float(y[i])

    def banda(self, limite=-10.0):
        """Faixa (f1, f2) em GHz onde |S11| < limite, em volta do mínimo. None se não houver."""
        y = self.s11_db
        i = int(np.argmin(y))
        if y[i] >= limite:
            return None
        j1 = i
        while j1 > 0 and y[j1 - 1] < limite:
            j1 -= 1
        j2 = i
        while j2 < len(y) - 1 and y[j2 + 1] < limite:
            j2 += 1
        f1 = np.interp(limite, [y[j1], y[j1 - 1]], [self.f[j1], self.f[j1 - 1]]) if j1 > 0 else self.f[0]
        f2 = np.interp(limite, [y[j2], y[j2 + 1]], [self.f[j2], self.f[j2 + 1]]) if j2 < len(y) - 1 else self.f[-1]
        return float(f1), float(f2)


# ==================================================================== amostra

def agua_debye(f_ghz, temperatura=25.0):
    """Permissividade complexa da água pura (modelo de Debye), na convenção e' - j e''.

    Valores a 25 °C (Kaatze, 1989); a 2,45 GHz dá cerca de 77 - 9j.
    """
    es, einf, tau = 78.36, 5.16, 8.27e-12
    return einf + (es - einf) / (1 + 1j * 2 * np.pi * f_ghz * 1e9 * tau)


@dataclass(frozen=True)
class Amostra:
    """Revestimento de polímero sobre metal, na frente do patch (medidas em mm).

    A água entra como fração de volume (0,05 = 5 %), misturada ao polímero pelo
    modelo CRIM: raiz(e_mistura) = (1 - v) raiz(e_polímero) + v raiz(e_água).
    O CRIM supõe a água espalhada no polímero, sem bolsas.
    """

    espessura: float = 10.0  # polímero
    gap: float = 3.0         # ar entre o patch e o polímero
    er: float = 4.0          # polímero seco
    tand: float = 0.01
    agua: float = 0.0        # fração de volume de água

    def permissividade(self, f_ghz=F_PROJETO):
        """Permissividade complexa (e' - j e'') do polímero com a água."""
        ep = self.er * (1 - 1j * self.tand)
        raiz = (1 - self.agua) * np.sqrt(ep) + self.agua * np.sqrt(agua_debye(f_ghz))
        return complex(raiz ** 2)

    def __str__(self):
        e = self.permissividade()
        return (f"amostra: {self.espessura:g} mm de polímero (er = {self.er:g}, tand = {self.tand:g}) "
                f"com {100 * self.agua:g} % de água -> er = {e.real:.2f}, tand = {-e.imag / e.real:.3f}; "
                f"gap {self.gap:g} mm")


# ==================================================================== malha

def _linhas_borda(borda, metal_do_lado, r):
    """Regra dos terços na borda de um metal fino: 1/3 da célula dentro do metal, 2/3 fora."""
    s = 1 if metal_do_lado > 0 else -1
    return [borda + s * r / 3, borda - s * 2 * r / 3]


def _suavizar(linhas, res):
    """Preenche os vãos entre as linhas dadas com células de no máximo `res` mm."""
    return np.round(SmoothMeshLines(np.unique(np.round(linhas, 6)), res, 1.3), 6)


def montar(a: Antena, amostra: Amostra = None, max_passos=60000):
    """Monta a simulação. Com uma amostra, o patch fica voltado para ela.

    A amostra (polímero e metal) começa na borda do SMA e vai até o contorno nos
    outros lados: no laboratório, a placa de amostra não pode passar por baixo do SMA.
    """
    fdtd = openEMS(NrTS=max_passos, EndCriteria=1e-4)
    fdtd.SetGaussExcite(F0, FC)
    fdtd.SetBoundaryCond(["PML_8"] * 6)

    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    malha = csx.GetGrid()
    malha.SetDeltaUnit(1e-3)

    px, py = a.placa_x / 2, a.placa_y / 2
    xl, xr, xi = a.x_patch, a.x_patch + a.L, a.x_patch + a.inset
    ya, yb = a.linha_w / 2, a.linha_w / 2 + a.gap

    # ---- materiais
    kappa = 2 * np.pi * a.f_projeto * 1e9 * EPS0 * a.er * a.tand
    fr4 = csx.AddMaterial("FR4", epsilon=a.er, kappa=kappa)
    fr4.AddBox([-px, -py, 0], [px, py, a.h], priority=0)

    cobre = dict(conductivity=5.8e7, thickness=a.cobre_um * 1e-6)
    terra = csx.AddConductingSheet("plano_de_terra", **cobre)
    terra.AddBox([-px, -py, 0], [px, py, 0], priority=10)

    topo = csx.AddConductingSheet("patch_e_linha", **cobre)
    pts = np.array(a.poligono()).T
    topo.AddPolygon(pts, norm_dir="z", elevation=a.h, priority=10)

    porta = fdtd.AddLumpedPort(1, 50, [-px, -ya, 0], [-px, ya, a.h], "z", 1.0, priority=5)

    # As linhas partem das bordas do cobre, e não de uma grade fixa: assim a malha
    # acompanha L e o resultado não pula quando a geometria muda um décimo de mm.
    r = RES_PLACA
    # ---- malha em x
    esp_x = [-px, px] + _linhas_borda(xl, +1, r) + _linhas_borda(xr, -1, r)
    fina_x = _suavizar([xi - 0.6, xi, xi + 0.6], RES_FINA)
    linhas_x = _suavizar(esp_x + list(fina_x), r)
    # ---- malha em y
    fina_y = _suavizar([-yb - 0.6, -yb, -ya, 0, ya, yb, yb + 0.6], RES_FINA)
    esp_y = [-py, py] + _linhas_borda(a.W / 2, -1, r) + _linhas_borda(-a.W / 2, +1, r)
    linhas_y = _suavizar(esp_y + list(fina_y), r)
    # ---- malha em z: 4 células no substrato
    linhas_z = list(np.linspace(0, a.h, 5))
    m = MARGEM_AR + 8 * RES_AR  # o PML_8 ocupa 8 células dentro do domínio

    if amostra is not None:
        z_pol = a.h + amostra.gap
        z_met = z_pol + amostra.espessura
        e = amostra.permissividade(a.f_projeto)
        pol = csx.AddMaterial("polimero", epsilon=e.real,
                              kappa=2 * np.pi * a.f_projeto * 1e9 * EPS0 * (-e.imag))
        pol.AddBox([-px, -py - m, z_pol], [px + m, py + m, z_met], priority=1)
        metal = csx.AddMetal("metal_da_amostra")
        metal.AddBox([-px, -py - m, z_met], [px + m, py + m, z_met], priority=10)
        n = int(np.ceil(amostra.espessura / 1.0)) + 1  # células de até 1 mm no polímero
        linhas_z += list(np.linspace(z_pol, z_met, max(n, 4)))
        linhas_z = list(_suavizar(linhas_z, 0.6))

    malha.SetLines("x", np.concatenate([[-px - m], linhas_x, [px + m]]))
    malha.SetLines("y", np.concatenate([[-py - m], linhas_y, [py + m]]))
    malha.SetLines("z", np.concatenate([[-m], linhas_z, [linhas_z[-1] + m]]))
    malha.SmoothMeshLines("all", RES_AR, 1.3)
    # a suavização deixa erros de arredondamento (1.6000000000000014 em vez de 1.6);
    # uma folha de metal fora da linha da malha some da simulação
    for eixo in "xyz":
        malha.SetLines(eixo, np.unique(np.round(malha.GetLines(eixo), 6)))
    return fdtd, csx, porta


# ==================================================================== simulação

def simular(a: Antena, nome, amostra: Amostra = None, pontos=501):
    fdtd, csx, porta = montar(a, amostra)
    pasta = pasta_simulacao(nome)
    g = csx.GetGrid()
    n = g.GetQtyLines("x") * g.GetQtyLines("y") * g.GetQtyLines("z")
    print(f"\n=== {nome}: {a}\n    {amostra or 'antena no ar'}\n    {n / 1e3:.0f} mil células",
          flush=True)

    atual = os.getcwd()
    inicio = time.time()
    try:
        fdtd.Run(str(pasta), cleanup=True, verbose=0)
    finally:
        os.chdir(atual)
    duracao = time.time() - inicio

    f = np.linspace(F_MIN, F_MAX, pontos)
    porta.CalcPort(str(pasta), f * 1e9)
    s11 = porta.uf_ref / porta.uf_inc
    zin = porta.uf_tot / porta.if_tot
    res = Resultado(nome, a, f, s11, zin, duracao, amostra=amostra)
    s = res.ressonancia()
    print(f"    ressonância {s[0]:.4f} GHz, |S11| = {s[1]:.1f} dB, banda -10 dB {res.banda()}, "
          f"{duracao:.0f} s", flush=True)
    return res


# ==================================================================== saída

def gravar_touchstone(res, arquivo, descricao):
    # o Touchstone é ASCII: tira os acentos do comentário
    descricao = unicodedata.normalize("NFKD", descricao).encode("ascii", "ignore").decode()
    with open(arquivo, "w", encoding="ascii", newline="\n") as fh:
        fh.write(f"! S11 simulado (openEMS) da antena {NOME}: {descricao}\n")
        fh.write("! referencia: borda da placa (entrada do SMA)\n")
        fh.write("# Hz S RI R 50\n")
        for fi, s in zip(res.f, res.s11):
            fh.write(f"{fi * 1e9:.0f} {s.real:.6f} {s.imag:.6f}\n")


def gravar_csv(res, arquivo):
    with open(arquivo, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["f_GHz", "S11_dB", "S11_re", "S11_im", "Zin_re_ohm", "Zin_im_ohm"])
        for fi, db, s, z in zip(res.f, res.s11_db, res.s11, res.zin):
            w.writerow([f"{fi:.4f}", f"{db:.3f}", f"{s.real:.5f}", f"{s.imag:.5f}",
                        f"{z.real:.2f}", f"{z.imag:.2f}"])


def gravar_curvas_csv(resultados, arquivo):
    with open(arquivo, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["f_GHz"] + [f"S11_dB_{r.nome}" for r in resultados])
        for i, fi in enumerate(resultados[0].f):
            w.writerow([f"{fi:.4f}"] + [f"{r.s11_db[i]:.3f}" for r in resultados])


# ==================================================================== gráficos

CM = 1 / 2.54                                    # polegadas por cm (figsize)
CORES = ["#0072B2", "#D55E00", "#009E73"]        # Okabe-Ito: legíveis com daltonismo
COR_GRADE = "0.80"
VALORES_SMITH = [0.2, 0.5, 1, 2, 5]              # círculos de r e arcos de x da carta


def _pyplot():
    """O pyplot com o estilo dos gráficos: fonte serifada, marcas para dentro, 300 dpi."""
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["STIXGeneral", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 9,
        "axes.labelsize": 9,
        "legend.fontsize": 8,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "axes.linewidth": 0.6,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "xtick.minor.visible": True,
        "ytick.minor.visible": True,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.minor.width": 0.4,
        "ytick.minor.width": 0.4,
        "legend.frameon": False,
        "legend.handlelength": 2.6,
        "savefig.dpi": 300,
        "pdf.fonttype": 42,  # fontes embutidas no PDF, como pedem as revistas
    })
    return plt


def _br(valor, formato):
    """Número com vírgula decimal e sinal de menos tipográfico."""
    return format(valor, formato).replace(".", ",").replace("-", "−")


def _virgula(ax):
    """Números dos eixos com vírgula decimal."""
    from matplotlib.ticker import ScalarFormatter

    class Virgula(ScalarFormatter):
        def __call__(self, x, pos=None):
            return super().__call__(x, pos).replace(".", ",")

    ax.xaxis.set_major_formatter(Virgula())
    ax.yaxis.set_major_formatter(Virgula())


def _salvar(fig, arquivo):
    """Grava o PNG (300 dpi) e, ao lado, o PDF vetorial para publicação."""
    import matplotlib.pyplot as plt
    arquivo = Path(arquivo)
    opcoes = dict(bbox_inches="tight", pad_inches=0.03)
    fig.savefig(arquivo, metadata={"Software": None}, **opcoes)
    fig.savefig(arquivo.with_suffix(".pdf"), metadata={"CreationDate": None}, **opcoes)
    plt.close(fig)


def _eixos_s11(ax, ymin, xlim):
    if FAIXA:
        ax.axvspan(FAIXA[0], FAIXA[1], color="0.90", lw=0, zorder=0, label=FAIXA[2])
    ax.axhline(-10, color="0.35", lw=0.6, ls=(0, (4, 3)), zorder=1)
    ax.set_xlabel("Frequência (GHz)")
    ax.set_ylabel(r"$|S_{11}|$ (dB)")
    ax.set_xlim(*xlim)
    ax.set_ylim(5 * np.floor((ymin - 1) / 5), 0)
    ax.grid(color="0.92", lw=0.4)
    ax.set_axisbelow(True)
    _virgula(ax)


def grafico_ar(nominal, variacoes, arquivo):
    plt = _pyplot()
    fig, ax = plt.subplots(figsize=(14 * CM, 7 * CM))
    todas = np.array([r.s11_db for r in [nominal] + variacoes])
    ax.plot(nominal.f, nominal.s11_db, "k", lw=1.6, zorder=4,
            label=rf"Nominal ($\varepsilon_r$ = {_br(nominal.antena.er, 'g')})")
    for r, cor, ls in zip(variacoes, CORES, ["--", "-.", (0, (1, 1.2))]):
        ax.plot(r.f, r.s11_db, color=cor, lw=1.1, ls=ls, zorder=3,
                label=ROTULOS_GRAFICO.get(r.nome, r.nome))
    ax.fill_between(nominal.f, todas.min(0), todas.max(0), color=CORES[0], alpha=0.10, lw=0,
                    zorder=2, label="Envoltória das variações")
    _eixos_s11(ax, todas.min(), X_AR)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, columnspacing=1.2)
    _salvar(fig, arquivo)


def grafico_umidade(umidade, gaps, arquivo):
    plt = _pyplot()
    fig, ax = plt.subplots(figsize=(14 * CM, 7.5 * CM))
    azuis = plt.cm.Blues(np.linspace(0.40, 0.95, len(umidade) - 1))
    for r, cor in zip(umidade, ["k"] + list(azuis)):
        pct = _br(100 * r.amostra.agua, "g")
        ax.plot(r.f, r.s11_db, color=cor, lw=1.4 if r.amostra.agua == 0 else 1.1, zorder=4,
                label=f"{pct} % (seca)" if r.amostra.agua == 0 else f"{pct} %")
    linhas_agua = ax.get_legend_handles_labels()
    for r, cor, ls in zip(gaps, CORES[1:], ["--", "-."]):
        ax.plot(r.f, r.s11_db, color=cor, lw=1.0, ls=ls, zorder=3,
                label=f"Seca, gap de {_br(r.amostra.gap, 'g')} mm")
    ymin = min(r.s11_db.min() for r in umidade + gaps)
    _eixos_s11(ax, ymin, X_AMOSTRA)
    from matplotlib.ticker import MultipleLocator
    ax.xaxis.set_major_locator(MultipleLocator(0.05))
    ax.xaxis.set_minor_locator(MultipleLocator(0.01))
    h, l = ax.get_legend_handles_labels()
    n = len(linhas_agua[0])
    gap = _br(umidade[0].amostra.gap, "g")
    leg = ax.legend(h[:n], l[:n], title=f"Água no polímero\n(gap de {gap} mm)", loc="upper left",
                    bbox_to_anchor=(1.01, 1.0), alignment="left")
    ax.add_artist(leg)
    ax.legend(h[n:], l[n:], title="Outros casos", loc="lower left", bbox_to_anchor=(1.01, 0.0),
              alignment="left")
    _salvar(fig, arquivo)


def grafico_calibracao(umidade, arquivo):
    plt = _pyplot()
    agua = np.array([100 * r.amostra.agua for r in umidade])
    f0 = np.array([r.ressonancia()[0] for r in umidade])
    smin = np.array([r.ressonancia()[1] for r in umidade])
    df = 1e3 * (f0 - f0[0])
    k, b = np.polyfit(agua, df, 1)
    r2 = 1 - np.sum((df - (k * agua + b)) ** 2) / np.sum((df - df.mean()) ** 2)

    # eixo de cima: er da mistura (CRIM), para ler a sensibilidade em permissividade
    seca = umidade[0].amostra
    v = np.linspace(-2, 2 * agua[-1] + 2, 400)
    e1 = np.array([replace(seca, agua=x / 100).permissividade().real for x in v])

    def para_er(x):
        return np.interp(x, v, e1)

    def para_agua(e):
        return np.interp(e, e1, v)

    fig, ax = plt.subplots(1, 2, figsize=(16 * CM, 6.5 * CM), layout="constrained")
    xs = np.array([agua[0], agua[-1]])
    ax[0].plot(xs, k * xs + b, color="0.45", lw=0.8, ls="--", zorder=2)
    ax[0].plot(agua, df, "o", color=CORES[0], ms=4.5, mec="white", mew=0.6, zorder=3)
    ax[0].text(0.96, 0.94, f"{_br(k, '.2f')} MHz por % de água\n$R^2$ = {_br(r2, '.4f')}",
               transform=ax[0].transAxes, ha="right", va="top", fontsize=8)
    ax[0].set_ylabel(r"$\Delta f_0$ (MHz)")
    ax[1].plot(agua, smin, "o-", color=CORES[1], lw=1.0, ms=4.5, mec="white", mew=0.6)
    ax[1].set_ylabel(r"$|S_{11}|$ na ressonância (dB)")
    for a, letra in zip(ax, "ab"):
        a.set_xlabel("Água no polímero (% vol.)")
        a.set_title(f"({letra})", loc="left", fontsize=9)
        a.tick_params(which="both", top=False)
        a.grid(color="0.92", lw=0.4)
        a.set_axisbelow(True)
        _virgula(a)
        topo = a.secondary_xaxis("top", functions=(para_er, para_agua))
        topo.set_xlabel(r"$\varepsilon_r$ do polímero úmido", fontsize=8)
        _virgula(topo)
    _salvar(fig, arquivo)


def _grade_smith(ax):
    """Carta de impedância normalizada: círculos de r, arcos de x e seus valores."""
    from matplotlib.patches import Circle
    borda = Circle((0, 0), 1, fill=False, lw=0.8, color="k", zorder=3)
    ax.add_patch(borda)
    fino = dict(fill=False, lw=0.45, color=COR_GRADE, zorder=1)
    for r in VALORES_SMITH:
        ax.add_patch(Circle((r / (1 + r), 0), 1 / (1 + r), **fino))
        g = (r - 1) / (r + 1)
        ax.text(g - 0.012, 0.012, _br(r, "g"), fontsize=6, color="0.4", ha="right", va="bottom",
                rotation=90, zorder=2)
    for x in VALORES_SMITH:
        for s in (1, -1):
            arco = ax.add_patch(Circle((1, s / x), 1 / x, **fino))
            arco.set_clip_path(borda)
            g = (1j * s * x - 1) / (1j * s * x + 1)
            p = 1.045 * g
            ha = "left" if g.real > 0.05 else "right" if g.real < -0.05 else "center"
            va = "bottom" if g.imag > 0.05 else "top"
            ax.text(p.real, p.imag, ("+" if s > 0 else "−") + "j" + _br(x, "g"),
                    fontsize=6, color="0.4", ha=ha, va=va)
    ax.plot([-1, 1], [0, 0], color=COR_GRADE, lw=0.45, zorder=1)
    ax.text(-1.03, 0, "0", fontsize=6, color="0.4", ha="right", va="center")
    ax.text(1.03, 0, r"$\infty$", fontsize=7, color="0.4", ha="left", va="center")


def grafico_smith(res, arquivo, titulo=None):
    """S11 na carta de Smith (Z0 = 50 ohm), com o círculo de -10 dB e a ressonância.

    `titulo` fica só como argumento: a figura de publicação leva a legenda no texto.
    """
    from matplotlib.lines import Line2D
    from matplotlib.patches import Circle
    plt = _pyplot()
    fig, ax = plt.subplots(figsize=(8.8 * CM, 8.8 * CM))
    _grade_smith(ax)
    raio_10db = 10 ** (-10 / 20)
    ax.add_patch(Circle((0, 0), raio_10db, fill=False, lw=0.8, color=CORES[2],
                        ls=(0, (4, 2)), zorder=2))

    s = res.s11
    ax.plot(s.real, s.imag, color=CORES[0], lw=1.4, zorder=4, solid_capstyle="round")

    fr, smin = res.ressonancia()
    perto = np.abs(res.f - fr) <= 0.1
    centro = s[perto].mean()  # centro do laço da ressonância

    # Cada rótulo procura, em volta do ponto, o lugar mais longe da curva, da borda da carta
    # e dos rótulos já postos. Tamanhos aproximados em unidades de Gamma (fonte de 6,5 pt).
    ocupado = [s, np.exp(2j * np.pi * np.linspace(0, 1, 361))]

    def rotulo(i, texto):
        w, h = 0.033 * len(texto), 0.075
        saida = (s[i] - centro) / abs(s[i] - centro)
        melhor = None
        for d in np.exp(1j * np.radians(np.arange(0, 360, 15))):
            ha = "left" if d.real > 0.38 else "right" if d.real < -0.38 else "center"
            va = "bottom" if d.imag > 0.38 else "top" if d.imag < -0.38 else "center"
            p = s[i] + 0.045 * d
            c = complex(p.real + {"left": w / 2, "right": -w / 2, "center": 0}[ha],
                        p.imag + {"bottom": h / 2, "top": -h / 2, "center": 0}[va])
            pts = np.concatenate(ocupado)
            folga = np.min(np.maximum(np.abs(pts.real - c.real) / (w / 2 + 0.02),
                                      np.abs(pts.imag - c.imag) / (h / 2 + 0.02)))
            nota = min(folga, 1.5) + 0.05 * (d * saida.conjugate()).real
            if melhor is None or nota > melhor[0]:
                melhor = (nota, p, ha, va, c)
        _, p, ha, va, c = melhor
        ax.text(p.real, p.imag, texto, fontsize=6.5, ha=ha, va=va, zorder=6)
        caixa = np.mgrid[-1:1:5j, -1:1:3j]
        ocupado.append((c.real + caixa[0] * w / 2 + 1j * (c.imag + caixa[1] * h / 2)).ravel())

    # marcas a cada 50 MHz em volta da ressonância
    for fm in np.round(np.arange(res.f[0], res.f[-1], 0.05), 2):
        if not 0.015 <= abs(fm - fr) <= 0.1:
            continue
        i = int(np.argmin(np.abs(res.f - fm)))
        ax.plot(s[i].real, s[i].imag, "o", color=CORES[0], ms=3.5, mec="white", mew=0.5, zorder=5)
        rotulo(i, _br(fm, ".2f"))
    # início e fim da varredura
    for i in (0, len(s) - 1):
        ax.plot(s[i].real, s[i].imag, "o", color="white", mec=CORES[0], ms=4, mew=1, zorder=5)
        rotulo(i, f"{_br(res.f[i], '.1f')} GHz")
    i0 = int(np.argmin(np.abs(res.f - fr)))
    ax.plot(s[i0].real, s[i0].imag, "D", color=CORES[1], ms=5, mec="white", mew=0.6, zorder=6)

    z = res.zin[i0]
    legenda = [
        Line2D([], [], color=CORES[0], lw=1.4,
               label=rf"$S_{{11}}$ de {_br(res.f[0], 'g')} a {_br(res.f[-1], 'g')} GHz"
                     " (marcas a cada 50 MHz)"),
        Line2D([], [], color=CORES[1], marker="D", ls="none", ms=5, mec="white",
               label=rf"$f_0$ = {_br(fr, '.3f')} GHz: $Z_\mathrm{{in}}$ = {_br(z.real, '.1f')} "
                     rf"{'+' if z.imag >= 0 else '−'} j{_br(abs(z.imag), '.1f')} $\Omega$, "
                     rf"$|S_{{11}}|$ = {_br(smin, '.1f')} dB"),
        Line2D([], [], color=CORES[2], lw=0.8, ls=(0, (4, 2)),
               label=r"$|S_{11}|$ = $-$10 dB (ROE = 1,92)"),
    ]
    ax.legend(handles=legenda, loc="upper center", bbox_to_anchor=(0.5, 0.0), fontsize=7,
              handlelength=2.2, borderaxespad=0.2)
    ax.set_aspect("equal")
    ax.set_xlim(-1.13, 1.13)
    ax.set_ylim(-1.13, 1.13)
    ax.axis("off")
    _salvar(fig, arquivo)


def gravar_calibracao_csv(umidade, arquivo):
    f_seca = umidade[0].ressonancia()[0]
    with open(arquivo, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["agua_pct_volume", "er_polimero", "tand_polimero", "f0_GHz", "delta_f0_MHz",
                    "S11_min_dB", "banda_10dB_MHz"])
        for r in umidade:
            e = r.amostra.permissividade()
            fr, smin = r.ressonancia()
            b = r.banda()
            w.writerow([f"{100 * r.amostra.agua:g}", f"{e.real:.3f}", f"{-e.imag / e.real:.4f}",
                        f"{fr:.4f}", f"{1e3 * (fr - f_seca):.1f}", f"{smin:.2f}",
                        f"{1e3 * (b[1] - b[0]):.0f}" if b else ""])


ROTULOS = {
    "er_4.2": "FR-4 com er = 4,2",
    "er_4.6": "FR-4 com er = 4,6",
    "desbaste_0.1": "fresa come 0,1 mm por borda",
}

ROTULOS_GRAFICO = {
    "er_4.2": r"$\varepsilon_r$ = 4,2",
    "er_4.6": r"$\varepsilon_r$ = 4,6",
    "desbaste_0.1": "Desbaste de 0,1 mm por borda",
}

AGUA = [0.0, 0.02, 0.04, 0.06, 0.08, 0.10]  # fração de volume de água no polímero
GAPS = [2.0, 4.0]                            # mm, para ver o efeito de um espaçador errado


def variacoes(nominal: Antena):
    return [
        ("er_4.2", replace(nominal, er=4.2)),
        ("er_4.6", replace(nominal, er=4.6)),
        ("desbaste_0.1", nominal.com_desbaste(0.1)),
    ]


def _linha_tabela(rotulo, r, ref=None):
    fr, smin = r.ressonancia()
    b = r.banda()
    faixa = f"{b[0]:.3f} a {b[1]:.3f}" if b else "não chega a -10 dB"
    largura = f"{(b[1] - b[0]) * 1e3:.0f}" if b else "-"
    desloc = f" | {1e3 * (fr - ref):+.0f}" if ref is not None else ""
    return f"| {rotulo} | {fr:.3f}{desloc} | {smin:.1f} | {faixa} | {largura} |"


def _secao_ar(ar, var_ar):
    linhas = ["## Etapa 1: antena no ar", "",
              "| Caso | Ressonância (GHz) | S11 mínimo (dB) | Faixa com S11 < -10 dB (GHz) | Largura (MHz) |",
              "|---|---|---|---|---|",
              _linha_tabela("nominal", ar)]
    linhas += [_linha_tabela(ROTULOS[r.nome], r) for r in var_ar]
    return linhas


def _secao_amostra(umidade, gaps):
    seca = umidade[0]
    f_seca = seca.ressonancia()[0]
    linhas = ["## Etapa 2: antena sobre o revestimento", "",
              f"Amostra seca: {seca.amostra}.", "",
              "| Água no polímero | er / tand do polímero | Ressonância (GHz) | Deslocamento (MHz) "
              "| S11 mínimo (dB) | Faixa com S11 < -10 dB (GHz) | Largura (MHz) |",
              "|---|---|---|---|---|---|---|"]
    for r in umidade:
        e = r.amostra.permissividade()
        rot = f"{100 * r.amostra.agua:g} % | {e.real:.2f} / {-e.imag / e.real:.3f}"
        linhas.append(_linha_tabela(rot, r, f_seca))
    linhas += ["", "Efeito do gap (amostra seca):", "",
               "| Gap | Ressonância (GHz) | Deslocamento (MHz) | S11 mínimo (dB) "
               "| Faixa com S11 < -10 dB (GHz) | Largura (MHz) |", "|---|---|---|---|---|---|"]
    for r in gaps:
        linhas.append(_linha_tabela(f"{r.amostra.gap:g} mm", r, f_seca))
    return linhas


def resumo(ar, var_ar, umidade, gaps, arquivo):
    """Grava o resumo das etapas que rodaram (`ar` ou `umidade` é None na etapa que não rodou)."""
    antena = (ar or umidade[0]).antena
    linhas = [f"# Resultados simulados: {NOME}", "",
              f"Antena: {antena}", "",
              "Referência: borda da placa, na entrada do SMA. Faixa simulada: "
              f"{F_MIN:g} a {F_MAX:g} GHz.", ""]
    if ar is not None:
        linhas += _secao_ar(ar, var_ar)
    if umidade is not None:
        if ar is not None:
            linhas.append("")
        linhas += _secao_amostra(umidade, gaps)
    Path(arquivo).write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("\n".join(linhas))


def etapa_ar(a, R):
    """Etapa 1: antena no ar, o projeto nominal e três variações de fabricação."""
    ar = simular(a, f"{NOME}_ar")
    ar.nome = "ar"
    var_ar = []
    for n, v in variacoes(a):
        var_ar.append(simular(v, f"{NOME}_ar_{n}"))
        var_ar[-1].nome = n
    gravar_touchstone(ar, R / "s11_ar.s1p", "antena no ar")
    gravar_csv(ar, R / "s11_ar.csv")
    gravar_curvas_csv([ar] + var_ar, R / "s11_ar_variacoes.csv")
    grafico_ar(ar, var_ar, R / "s11_ar.png")
    grafico_smith(ar, R / "smith_ar.png", "Antena no ar")
    return ar, var_ar


def etapa_amostra(a, R):
    """Etapa 2: antena sobre o revestimento, com vários teores de água e dois gaps."""
    seca = Amostra()
    umidade = []
    for v in AGUA:
        umidade.append(simular(a, f"{NOME}_agua_{100 * v:g}pct", amostra=replace(seca, agua=v)))
        umidade[-1].nome = f"agua_{100 * v:g}pct"
    gaps = []
    for g in GAPS:
        gaps.append(simular(a, f"{NOME}_seca_gap_{g:g}mm", amostra=replace(seca, gap=g)))
        gaps[-1].nome = f"seca_gap_{g:g}mm"
    gravar_touchstone(umidade[0], R / "s11_amostra_seca.s1p", str(seca))
    gravar_curvas_csv(umidade + gaps, R / "s11_amostra.csv")
    gravar_calibracao_csv(umidade, R / "calibracao_umidade.csv")
    grafico_smith(umidade[0], R / "smith_amostra_seca.png", "Antena sobre a amostra seca")
    grafico_umidade(umidade, gaps, R / "s11_amostra.png")
    grafico_calibracao(umidade, R / "calibracao_umidade.png")
    return umidade, gaps


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description=f"Simula o {NOME} e grava os resultados em ./resultados.")
    p.add_argument("--etapa", choices=["1", "2"],
                   help="1: só a antena no ar; 2: só a antena sobre a amostra (padrão: as duas)")
    etapa = p.parse_args(argv).etapa

    R = PASTA_RESULTADOS
    R.mkdir(exist_ok=True)
    a = Antena()
    gravar_gerber(a)
    desenhar(a, R / "desenho_cotado.png")
    ar = var_ar = umidade = gaps = None
    if etapa in (None, "1"):
        ar, var_ar = etapa_ar(a, R)
    if etapa in (None, "2"):
        umidade, gaps = etapa_amostra(a, R)
    # uma etapa sozinha não sobrescreve o resumo.md das duas etapas
    resumo(ar, var_ar, umidade, gaps, R / (f"resumo_etapa{etapa}.md" if etapa else "resumo.md"))


if __name__ == "__main__":
    sys.exit(main())
