"""Fundamental Front v2 (FUNDAMENTAL_FRONT_v2_APROVADO.md).

Isolado do v1.2: nada aqui escreve em arquivo, tabela ou ledger do v1.2. Do núcleo do v1.2 só se importa
`desk.config` (caminhos) e o cache de preços é lido em modo somente leitura.

Módulos:
- facts.py  : representação comum (fatos com data de divulgação), trimestres, TTM e métricas point-in-time.
- edgar.py  : SEC EDGAR (companyfacts) → fatos.
- cvm.py    : CVM Dados Abertos (DFP/ITR/FCA) → fatos.
- spike.py  : spike de dados do Portão 2 (cobertura e conferências de consistência).
"""
