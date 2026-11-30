# Panel Macroeconómico Argentina

Proyecto de portafolio de **Data Analyst / Analytics Engineer** que integra un flujo **ELT automatizado** para monitorear indicadores macroeconómicos clave de Argentina con datos reales, almacenamiento analítico en **DuckDB** y visualización interactiva en **Streamlit**.

## Arquitectura ELT Automatizada

**API Pública (ArgentinaDatos) → Python (ETL) → DuckDB → GitHub Actions → Streamlit**

1. **Extracción (Extract):** Python consume endpoints públicos de [ArgentinaDatos](https://argentinadatos.com/) mediante `requests` con manejo de timeout y errores HTTP.
2. **Transformación (Transform):** `pandas` normaliza fechas, valida tipos numéricos, elimina duplicados por clave natural y filtra el período desde `2024-01-01`.
3. **Carga (Load):** Los datos limpios se persisten de forma idempotente en `data/macro_argentina.duckdb` usando `CREATE OR REPLACE TABLE`.
4. **Automatización (CI/CD):** GitHub Actions ejecuta el pipeline diariamente a las **14:00 UTC (11:00 AM Argentina)** y publica automáticamente la base actualizada si hay cambios.
5. **Consumo analítico (BI):** Streamlit consulta DuckDB en modo solo lectura y presenta KPIs, gráficos interactivos y consultas SQL auditables.

## Fuentes de Datos

- **Cotizaciones de dólares:** `/v1/cotizaciones/dolares` (casas: `oficial`, `blue`, `bolsa`, `contadoconliqui`)
- **Inflación mensual:** `/v1/finanzas/indices/inflacion`
- **Riesgo País:** `/v1/finanzas/indices/riesgo-pais`

## Métricas Financieras Calculadas

- **Brecha Cambiaria (%):** `((venta_blue - venta_oficial) / venta_oficial) * 100`
- **Variación Diaria (%):** Cambio porcentual diario por tipo de dólar usando `LAG()`.
- **Volatilidad Móvil (30 días):** Desvío estándar muestral de la variación diaria en ventana móvil.
- **Media Móvil de Riesgo País (7 días):** Promedio móvil para suavizar la tendencia de corto plazo.
- **Inflación Acumulada Simple (%):** Suma acumulada de la inflación mensual en el período analizado.
- **Correlación Mensual:** Relación temporal entre promedios mensuales de brecha cambiaria y riesgo país.

## Simulador de Poder Adquisitivo

El dashboard incorpora una sección nueva que permite comparar un ahorro inicial en pesos argentinos contra cinco alternativas: mantener pesos, dólar oficial, dólar blue, dólar MEP (`bolsa`) y dólar CCL (`contadoconliqui`).

### Metodología

1. **Compra inicial:** para cada tipo de dólar se dividen los pesos iniciales por la cotización `venta` vigente en la fecha inicial.
2. **Venta final:** los dólares obtenidos se multiplican por la cotización `compra` vigente en la fecha final.
3. **Alternativa en pesos:** el monto nominal inicial se conserva sin conversiones.
4. **Ajuste por inflación:** se calcula el factor compuesto `∏(1 + inflación_mensual / 100)` y se divide cada valor nominal final por ese factor para obtener el valor real. No se suman los porcentajes mensuales.
5. **Rendimientos:** se informan el rendimiento nominal y el real respecto del monto inicial.

### Alineación de fechas

- Las cotizaciones se buscan **solo dentro del rango seleccionado** y se excluyen registros con valores nulos.
- Si existe cotización exacta para la fecha elegida, se usa esa observación.
- Si no existe, se usa la **última cotización disponible anterior** dentro del rango. No se interpolan ni se inventan valores.
- La tabla de resultados muestra las **fechas efectivas de compra y venta** e identifica cuándo una fecha fue ajustada.
- Cada registro de `fact_inflacion` representa un mes completo que finaliza en `fecha`. Se aplican solo observaciones posteriores a la fecha inicial y anteriores o iguales a la final; por eso los meses parciales en los extremos quedan excluidos.
- Si no hay observaciones mensuales completas en el período, el factor de inflación aplicado es `1,000000` y se informa en el detalle.

### Limitaciones

- Es una simulación histórica y no constituye asesoramiento financiero.
- No contempla comisiones, impuestos, spreads adicionales ni otros costos de operación.
- No proyecta escenarios futuros ni garantiza resultados.
- Los períodos inválidos y la falta de cotizaciones se informan con mensajes claros, sin completar datos ausentes.

## Estructura del Proyecto

```text
.
├── .github/
│   └── workflows/
│       └── update_pipeline.yml      # Automatización diaria del ETL
├── .opencode/
│   └── skills/                      # Estándares operativos del proyecto
├── .streamlit/
│   └── config.toml                  # Tema oscuro de Streamlit
├── data/
│   └── macro_argentina.duckdb       # Base analítica embebida
├── sql/
│   └── macro_queries.sql            # Consultas analíticas en DuckDB
├── src/
│   ├── etl_pipeline.py              # Pipeline ETL (API -> DuckDB)
│   └── purchasing_power.py          # Cálculos del simulador de poder adquisitivo
├── tests/
│   └── test_purchasing_power.py     # Pruebas unitarias de conversiones e inflación
├── app.py                           # Dashboard Streamlit
├── AGENTS.md                        # Contexto y estándares del proyecto
├── README.md                        # Documentación ejecutiva
└── requirements.txt                 # Dependencias del proyecto
```

## Requisitos

- Python 3.12+ (recomendado)
- Dependencias: `requests`, `pandas`, `duckdb`, `plotly`, `streamlit`

## Ejecución Local

### 1. Crear y activar entorno virtual (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> Si `python` no está en el PATH, usar el ejecutable instalado en el sistema, por ejemplo:
> `& "C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe" -m venv .venv`

### 2. Instalar dependencias

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Ejecutar el pipeline ETL (carga de datos reales)

```powershell
.\.venv\Scripts\python.exe src\etl_pipeline.py
```

### 4. Iniciar el dashboard

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### 5. Validar el simulador

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Las pruebas usan `unittest` de la biblioteca estándar y no requieren dependencias adicionales.

## Actualización Automática

El workflow `.github/workflows/update_pipeline.yml`:

- Se ejecuta todos los días a las **14:00 UTC**.
- Permite ejecución manual mediante `workflow_dispatch`.
- Configura Python 3.12, instala dependencias y ejecuta el ETL.
- Realiza `commit` y `push` automático solo si `data/macro_argentina.duckdb` cambió.

## Notas Técnicas

- La base `data/macro_argentina.duckdb` **se versiona en Git** para que Streamlit Cloud pueda leer datos actualizados sin infraestructura externa.
- El dashboard consulta la base en `read_only=True` y usa caché de datos (`ttl=3600`) para optimizar rendimiento.
- Todo el texto visible al usuario está en **español profesional**; el código mantiene nombres técnicos en **inglés snake_case**.
