-- ============================================================
-- Consultas analíticas macroeconómicas (DuckDB)
-- Proyecto: Portafolio Data Analyst / Analytics Engineer
-- Fuente: data/macro_argentina.duckdb
-- ============================================================

-- ------------------------------------------------------------
-- Consulta 1: Brecha cambiaria diaria (Blue vs. Oficial) y media móvil de 7 días
-- Pregunta de negocio: ¿Cómo evoluciona la brecha cambiaria entre el dólar blue y el oficial,
-- y cuál es su tendencia suavizada en el corto plazo?
-- ------------------------------------------------------------
WITH cotizaciones_diarias AS (
    SELECT
        fecha,
        MAX(CASE WHEN casa = 'oficial' THEN venta END) AS venta_oficial,
        MAX(CASE WHEN casa = 'blue' THEN venta END) AS venta_blue
    FROM fact_dolares
    WHERE casa IN ('oficial', 'blue')
    GROUP BY fecha
),
brecha_diaria AS (
    SELECT
        fecha,
        venta_oficial,
        venta_blue,
        ROUND(((venta_blue - venta_oficial) / NULLIF(venta_oficial, 0)) * 100, 2) AS brecha_cambiaria_pct
    FROM cotizaciones_diarias
    WHERE venta_oficial IS NOT NULL
      AND venta_blue IS NOT NULL
)
SELECT
    fecha,
    venta_oficial,
    venta_blue,
    brecha_cambiaria_pct,
    ROUND(
        AVG(brecha_cambiaria_pct) OVER (
            ORDER BY fecha
            ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS brecha_media_movil_7d_pct
FROM brecha_diaria
ORDER BY fecha;


-- ------------------------------------------------------------
-- Consulta 2: Variación diaria porcentual y volatilidad por tipo de dólar
-- Pregunta de negocio: ¿Qué tipo de dólar presenta mayor volatilidad diaria,
-- y cómo se comportan sus variaciones porcentuales en el tiempo?
-- ------------------------------------------------------------
WITH variacion_diaria AS (
    SELECT
        fecha,
        casa,
        venta,
        LAG(venta) OVER (PARTITION BY casa ORDER BY fecha) AS venta_previa,
        ROUND(
            ((venta - LAG(venta) OVER (PARTITION BY casa ORDER BY fecha))
            / NULLIF(LAG(venta) OVER (PARTITION BY casa ORDER BY fecha), 0)) * 100,
            4
        ) AS variacion_diaria_pct
    FROM fact_dolares
    WHERE casa IN ('oficial', 'blue', 'bolsa', 'contadoconliqui')
)
SELECT
    fecha,
    casa,
    venta,
    venta_previa,
    variacion_diaria_pct,
    ROUND(
        STDDEV_SAMP(variacion_diaria_pct) OVER (
            PARTITION BY casa
            ORDER BY fecha
            ROWS BETWEEN 29 PRECEDING AND CURRENT ROW
        ),
        4
    ) AS volatilidad_movil_30d_pct
FROM variacion_diaria
ORDER BY casa, fecha;


-- ------------------------------------------------------------
-- Consulta 3: Evolución mensual de inflación y variación intermensual
-- Pregunta de negocio: ¿Cómo evoluciona la inflación mensual y cómo cambia
-- respecto al mes anterior para detectar aceleraciones o desaceleraciones?
-- ------------------------------------------------------------
WITH inflacion_mensual AS (
    SELECT
        fecha,
        valor AS inflacion_mensual_pct,
        LAG(valor) OVER (ORDER BY fecha) AS inflacion_mes_anterior_pct
    FROM fact_inflacion
)
SELECT
    fecha,
    inflacion_mensual_pct,
    inflacion_mes_anterior_pct,
    ROUND(inflacion_mensual_pct - inflacion_mes_anterior_pct, 4) AS variacion_intermensual_pp,
    ROUND(
        SUM(inflacion_mensual_pct) OVER (
            ORDER BY fecha
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ),
        4
    ) AS inflacion_acumulada_simple_pct
FROM inflacion_mensual
ORDER BY fecha;


-- ------------------------------------------------------------
-- Consulta 4: Correlación temporal entre picos de Riesgo País y Brecha Cambiaria por mes
-- Pregunta de negocio: ¿Existe una relación temporal entre los picos mensuales del riesgo país
-- y los picos de la brecha cambiaria durante el mismo período?
-- ------------------------------------------------------------
WITH brecha_diaria AS (
    SELECT
        fecha,
        MAX(CASE WHEN casa = 'oficial' THEN venta END) AS venta_oficial,
        MAX(CASE WHEN casa = 'blue' THEN venta END) AS venta_blue
    FROM fact_dolares
    WHERE casa IN ('oficial', 'blue')
    GROUP BY fecha
),
brecha_calculada AS (
    SELECT
        fecha,
        ROUND(((venta_blue - venta_oficial) / NULLIF(venta_oficial, 0)) * 100, 2) AS brecha_cambiaria_pct
    FROM brecha_diaria
    WHERE venta_oficial IS NOT NULL
      AND venta_blue IS NOT NULL
),
brecha_mensual AS (
    SELECT
        DATE_TRUNC('month', fecha) AS mes,
        ROUND(AVG(brecha_cambiaria_pct), 2) AS brecha_promedio_mensual_pct,
        ROUND(MAX(brecha_cambiaria_pct), 2) AS brecha_maxima_mensual_pct
    FROM brecha_calculada
    GROUP BY 1
),
riesgo_mensual AS (
    SELECT
        DATE_TRUNC('month', fecha) AS mes,
        ROUND(AVG(valor), 2) AS riesgo_pais_promedio_mensual,
        ROUND(MAX(valor), 2) AS riesgo_pais_maximo_mensual
    FROM fact_riesgo_pais
    GROUP BY 1
),
serie_mensual AS (
    SELECT
        b.mes,
        b.brecha_promedio_mensual_pct,
        b.brecha_maxima_mensual_pct,
        r.riesgo_pais_promedio_mensual,
        r.riesgo_pais_maximo_mensual
    FROM brecha_mensual b
    INNER JOIN riesgo_mensual r ON b.mes = r.mes
)
SELECT
    mes,
    brecha_promedio_mensual_pct,
    brecha_maxima_mensual_pct,
    riesgo_pais_promedio_mensual,
    riesgo_pais_maximo_mensual,
    ROUND(
        CORR(brecha_promedio_mensual_pct, riesgo_pais_promedio_mensual) OVER (),
        4
    ) AS correlacion_promedios_mensuales
FROM serie_mensual
ORDER BY mes;
