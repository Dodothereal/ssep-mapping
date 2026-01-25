# SSEP Decision Pack

## Strategic Spatial Energy Planning - GB Prototype

**Generated:** 2026-01-25 05:24

---

## 1. Executive Summary

This document presents the results of a GB-wide strategic spatial energy planning analysis,
covering 12 technologies across 345 zones
for the period 2030-2050.

### Key Findings


**Cost Minimising Pathway:**
- Total capacity: 843.7 GW
- Active zones: 316
- 2030 capacity: 169.1 GW
- 2050 capacity: 263.5 GW

**Constraint Minimising Pathway:**
- Total capacity: 781.7 GW
- Active zones: 313
- 2030 capacity: 156.4 GW
- 2050 capacity: 244.7 GW

**Balanced Pathway:**
- Total capacity: 839.6 GW
- Active zones: 345
- 2030 capacity: 168.5 GW
- 2050 capacity: 261.9 GW


---

## 2. Data Sources

All analysis uses the data catalog located at:
`outputs/analysis/ssep_spatial_engine/01_catalog/data_catalog.csv`

### Key Data Sources

| Category | Source | Notes |
|----------|--------|-------|
| Zones | UK Local Authority Districts | Synthetic placeholder |
| Wind Resource | Global Wind Atlas | Synthetic placeholder |
| Solar Resource | PVGIS | Synthetic placeholder |
| Constraints | Natural England | Synthetic placeholder |
| Network | National Grid ESO | Synthetic placeholder |
| Demand | BEIS | Synthetic placeholder |

**Note:** All datasets use synthetic placeholder data for this prototype. Production deployment
requires integration of real data sources as documented in the catalog.

---

## 3. Methodology

### 3.1 Suitability Scoring

Multi-Criteria Analysis (MCA) with weighted scoring:
- Each technology has defined criteria weights
- Features normalized to 0-100 scale
- Weighted sum produces final suitability score

### 3.2 Build Capacity

Capacity limits calculated as:
```
max_build = available_area × density × utilization_factor
```

Where:
- Available area excludes protected zones
- Density is technology-specific (MW/km² or MWh/km²)
- Utilization factor accounts for spacing and access

### 3.3 Pathway Optimization

Three pathway options generated:
1. **Cost Minimising:** Minimize total system cost
2. **Constraint Minimising:** Minimize environmental impact
3. **Balanced:** Weighted compromise

---

## 4. Pathway Comparison

| Metric | Cost Minimising | Constraint Minimising | Balanced |
|--------|-----------------|----------------------|----------|
| Total Capacity Gw | 843.75 | 781.69 | 839.58 |
| N Zones With Build | 316.00 | 313.00 | 345.00 |
| Concentration Index | 0.01 | 0.01 | 0.01 |
| Capacity 2050 | 263.53 | 244.65 | 261.90 |


### Interpretation

- **Cost Minimising:** Concentrates build in highest-value zones, potentially increasing
  local impacts but minimizing system cost.
- **Constraint Minimising:** Spreads development more widely to avoid sensitive areas,
  at higher overall cost.
- **Balanced:** Provides middle-ground between cost efficiency and constraint avoidance.

---

## 5. Technology Highlights

### Total Capacity by Technology (All Pathways)

| Technology | Total Capacity |
|------------|----------------|
| Solar (Ground Mount) | 692.0 GW |
| Onshore Wind | 528.5 GW |
| Nuclear | 359.4 GW |
| Battery Energy Storage (Short Duration) | 286.7 GWh |
| Gas with CCUS | 189.9 GW |
| Hydrogen Production (Electrolysis) | 170.3 GW |
| Interconnector Connection Zones | 70.6 GW |
| Long Duration Energy Storage | 66.9 GWh |
| Hydrogen Storage | 62.9 kt |
| Flexible Demand / Data Centres | 34.6 GW |
| Offshore Wind (Fixed) | 2.2 GW |
| Offshore Wind (Floating) | 1.1 GW |


---

## 6. Top Zones Analysis

### Highest Suitability Zones (by Technology)


**Onshore Wind:**

| Zone | Suitability Score |
|------|-------------------|
| E09000022 | 100.0 |
| E06000039 | 99.3 |
| E07000090 | 94.4 |
| E07000116 | 94.3 |
| E09000014 | 94.2 |

**Solar (Ground Mount):**

| Zone | Suitability Score |
|------|-------------------|
| E09000022 | 84.5 |
| E06000039 | 84.3 |
| E06000018 | 81.3 |
| E08000022 | 80.8 |
| E06000014 | 79.9 |

**Battery Energy Storage (Short Duration):**

| Zone | Suitability Score |
|------|-------------------|
| E07000213 | 100.0 |
| E09000001 | 100.0 |
| E09000003 | 100.0 |
| E07000202 | 100.0 |
| E09000004 | 100.0 |

**Long Duration Energy Storage:**

| Zone | Suitability Score |
|------|-------------------|
| S12000017 | 69.9 |
| E07000146 | 62.0 |
| E07000143 | 61.9 |
| E06000060 | 61.6 |
| E07000245 | 61.4 |

**Nuclear:**

| Zone | Suitability Score |
|------|-------------------|
| E07000146 | 75.0 |
| E07000143 | 74.9 |
| E07000245 | 74.7 |
| E07000012 | 74.6 |
| E07000203 | 74.5 |


---

## 7. Key Assumptions

Full assumptions documented in:
`outputs/analysis/ssep_spatial_engine/03_suitability_caps/assumptions.md`

### Summary of Critical Assumptions

1. **Capacity Density:** Technology-specific MW/km² based on UK experience
2. **Exclusion Zones:** Hard exclusions for designated sites (SSSI, SAC, SPA, etc.)
3. **Network Access:** Distance-based penalties for grid connection
4. **Cost Coefficients:** Proxy values based on BEIS/DESNZ estimates

---

## 8. Limitations

### Data Limitations

1. **Synthetic Data:** All data is synthetic placeholder - real data required for production
2. **Simplified Constraints:** Binary hard/soft classification
3. **No Temporal Variation:** Annual average resource data only
4. **Simplified Grid Model:** No transmission capacity constraints

### Methodological Limitations

1. **Linear Optimization:** May not capture all system dynamics
2. **No Dispatch Modeling:** Simplified capacity adequacy assessment
3. **Independent Technology Assessment:** No cross-technology interactions
4. **Static Costs:** No learning curves or cost trajectories

### Improvements with Better Data

| Data Gap | Impact | Priority |
|----------|--------|----------|
| Real LAD boundaries | More accurate zone definitions | High |
| Actual wind/solar resource | Better suitability scores | High |
| Detailed constraint layers | More precise exclusions | Medium |
| Grid capacity data | Network-aware optimization | Medium |
| Project pipeline (REPD) | Calibration and validation | Medium |

---

## 9. How to Reproduce

### Prerequisites

```bash
pip install pandas geopandas shapely pyproj numpy pyyaml pyarrow matplotlib
```

### Run Pipeline

```bash
python run_pipeline.py
```

Or run individual phases:

```python
from src.ingest import zones, demand, resources, constraints, network, hydrogen
from src.transform import clean
from src.features import feature_store
from src.models import suitability, capacity
from src.optimise import pathway
from src.viz import maps
```

### Configuration

All parameters in `configs/config.yaml`:
- Scoring weights
- Capacity densities
- Cost coefficients
- Optimization parameters

---

## 10. Output Files

### Data Outputs

| File | Location | Description |
|------|----------|-------------|
| feature_store.parquet | data/processed/ | Zone-level features |
| suitability_scores.parquet | 03_suitability_caps/ | Technology scores |
| build_caps.parquet | 03_suitability_caps/ | Capacity limits |
| pathways.parquet | 04_optimisation/ | Pathway results |
| summary_metrics.parquet | 04_optimisation/ | Pathway summaries |

### Documentation

| File | Location | Description |
|------|----------|-------------|
| data_catalog.csv | 01_catalog/ | Data source registry |
| feature_dictionary.md | 02_feature_store/ | Feature definitions |
| assumptions.md | 03_suitability_caps/ | Methodology documentation |
| decision_pack.md | 05_outputs_reports/ | This document |

---

## 11. Next Steps

1. **Data Integration:** Replace synthetic data with real sources
2. **Validation:** Compare against REPD pipeline and actual deployment
3. **Stakeholder Review:** Present pathways for feedback
4. **Refinement:** Update weights and assumptions based on feedback
5. **Scenario Analysis:** Run additional demand/policy scenarios

---

*This report was generated by the SSEP Spatial Engine prototype.*
