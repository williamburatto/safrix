"""Parâmetros da usina, fatores de conversão e preços de referência.

Todos os valores padrão são de referência ou hipóteses de demonstração.
Cada usina real deve substituir os valores pelos seus dados.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

# ---------------------------------------------------------------------------
# Fatores de conversão (com origem declarada)
# ---------------------------------------------------------------------------
FATORES = {
    # Consecana-SP: kg de ATR necessários por unidade de produto
    "atr_por_kg_acucar": 1.0495,
    "atr_por_litro_anidro": 1.8169,
    "atr_por_litro_hidratado": 1.7409,
    # Energia por litro, para o cálculo de CBIO (massa específica x PCI).
    # Valores aproximados; usar os da RenovaCalc da usina.
    "mj_por_litro_anidro": 21.2,
    "mj_por_litro_hidratado": 20.1,
    # Metano: poder calorífico inferior ~35,8 MJ/Nm3 (~9,94 kWh/Nm3)
    "kwh_por_nm3_ch4": 9.94,
    # CGOB: 1 certificado por 100 m3 de biometano (Resolução ANP 996/2026)
    "nm3_por_cgob": 100.0,
    # Diesel: emissão de ciclo de vida aproximada (combustão + produção), g CO2e/L
    "g_co2e_por_litro_diesel": 3200.0,
    # Biometano: emissão de ciclo de vida aproximada por Nm3 usado na frota
    "g_co2e_por_nm3_biometano": 300.0,
    # Equivalência energética aproximada: 1 Nm3 de biometano ~ 1 L de diesel
    "litro_diesel_por_nm3_biometano": 1.0,
}

FONTES_FATORES = {
    "atr_*": "Consecana-SP, manual de instruções (fatores de conversão do ATR)",
    "mj_por_litro_*": "Aproximação (massa específica x PCI); substituir pelos valores da RenovaCalc",
    "nm3_por_cgob": "Resolução ANP nº 996/2026 (1 CGOB = 100 m3 de biometano)",
    "g_co2e_*": "Hipótese de demonstração; substituir pelos fatores da RenovaCalc",
}


@dataclass
class Usina:
    """Capacidades e características de uma usina (por semana)."""
    nome: str = "Usina de demonstração"
    uf: str = "SP"
    cana_t: float = 120_000.0           # cana moída por semana
    atr_kg_t: float = 140.0             # ATR por tonelada de cana
    cap_acucar_t: float = 9_000.0       # fábrica de açúcar, t por semana
    cap_destilaria_m3: float = 6_000.0  # etanol total, m3 por semana
    cap_anidro_m3: float = 3_000.0      # desidratação, m3 por semana
    acucar_min_t: float = 3_000.0       # açúcar já contratado / com hedge
    # Biogás de vinhaça e torta: Nm3 de CH4 por m3 de etanol produzido.
    # Hipótese: 10 L de vinhaça por L de etanol, DQO ~25 kg/m3, 70% de
    # remoção e 0,35 Nm3 CH4 por kg de DQO removida -> ~60 Nm3/m3.
    ch4_nm3_por_m3_etanol: float = 60.0
    cap_upgrading_nm3: float = 280_000.0  # purificação para biometano, Nm3/semana
    cap_motores_mw: float = 8.0           # geração elétrica com biogás
    eficiencia_motor: float = 0.40
    # Frota própria
    diesel_l_por_t_cana: float = 1.8
    frota_convertivel: float = 0.30       # fração do diesel que a frota a gás pode substituir
    # RenovaBio
    neea_anidro: float = 60.0             # g CO2e/MJ
    neea_hidratado: float = 60.0
    fracao_elegivel: float = 0.85
    # Rotas de biometano
    km_gasoduto: float = 8.0              # até o ponto de injeção mais próximo
    km_cliente_gnc: float = 120.0         # até o cliente industrial por caminhão
    cap_rota_nm3: dict = field(default_factory=lambda: {
        "injecao_transporte": 200_000.0,
        "distribuidora": 150_000.0,
        "gnc_caminhao": 80_000.0,
        "rede_local": 40_000.0,
    })

    @property
    def atr_total_t(self) -> float:
        return self.cana_t * self.atr_kg_t / 1000.0

    @property
    def cap_motores_nm3(self) -> float:
        mwh = self.cap_motores_mw * 168.0
        return mwh * 1000.0 / (FATORES["kwh_por_nm3_ch4"] * self.eficiencia_motor)

    @property
    def diesel_frota_l(self) -> float:
        return self.cana_t * self.diesel_l_por_t_cana

    def dict(self):
        return asdict(self)


@dataclass
class Precos:
    """Preços de referência (R$). Hipóteses de demonstração, nov./2026."""
    acucar_t: float = 1_750.0         # açúcar VHP, R$/t
    anidro_m3: float = 3_000.0        # R$/m3
    hidratado_m3: float = 2_680.0     # R$/m3 (Cepea, Ribeirão Preto, jul./2026 ~R$ 2,68/L)
    energia_mwh: float = 220.0        # R$/MWh
    biometano_injecao: float = 2.90   # R$/Nm3 no ponto de injeção
    biometano_distribuidora: float = 3.10
    biometano_gnc: float = 3.60       # entregue ao cliente industrial
    biometano_rede_local: float = 3.30
    diesel_l: float = 6.20            # custo evitado na frota
    cbio: float = 26.0                # R$/CBIO
    cgob: float = 60.0                # R$/CGOB (hipótese: mercado em formação)

    def dict(self):
        return asdict(self)


@dataclass
class Custos:
    """Custos variáveis por rota (R$/Nm3) — hipóteses de demonstração."""
    upgrading: float = 0.35           # purificação a biometano
    compressao_gnc: float = 0.25
    frete_nm3_km: float = 0.0035      # GNC por caminhão
    injecao: float = 0.08             # medição, odorização, tarifa de conexão
    distribuidora: float = 0.10
    rede_local: float = 0.15
    conversao_frota: float = 0.30     # manutenção extra e abastecimento
    motor_mwh: float = 45.0           # O&M da geração, R$/MWh

    def dict(self):
        return asdict(self)
