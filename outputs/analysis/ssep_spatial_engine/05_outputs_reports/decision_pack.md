# SSEP Decision Pack

## Strategic Spatial Energy Planning - GB Prototype

**Generated:** 2026-01-25 00:39

---

## 1. Executive Summary

This document presents the results of a GB-wide strategic spatial energy planning analysis,
covering 12 technologies across 60 zones
for the period 2030-2050.

### Key Findings


**Cost Minimising Pathway:**
- Total capacity: 111.8 GW
- Active zones: 45
- 2030 capacity: 22.4 GW
- 2050 capacity: 35.0 GW

**Constraint Minimising Pathway:**
- Total capacity: 90.0 GW
- Active zones: 45
- 2030 capacity: 18.0 GW
- 2050 capacity: 28.2 GW

**Balanced Pathway:**
- Total capacity: 115.9 GW
- Active zones: 60
- 2030 capacity: 23.2 GW
- 2050 capacity: 36.3 GW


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
| Total Capacity Gw | 111.78 | 90.00 | 115.90 |
| N Zones With Build | 45.00 | 45.00 | 60.00 |
| Concentration Index | 0.03 | 0.03 | 0.02 |
| Capacity 2050 | 34.98 | 28.17 | 36.28 |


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
| Solar (Ground Mount) | 92.0 GW |
| Onshore Wind | 68.9 GW |
| Nuclear | 45.2 GW |
| Battery Energy Storage (Short Duration) | 36.8 GWh |
| Hydrogen Production (Electrolysis) | 22.8 GW |
| Gas with CCUS | 22.3 GW |
| Long Duration Energy Storage | 9.1 GWh |
| Hydrogen Storage | 9.1 kt |
| Flexible Demand / Data Centres | 4.6 GW |
| Interconnector Connection Zones | 3.8 GW |
| Offshore Wind (Fixed) | 2.0 GW |
| Offshore Wind (Floating) | 1.0 GW |


---

## 6. Top Zones Analysis

### Highest Suitability Zones (by Technology)


**Onshore Wind:**

| Zone | Suitability Score |
|------|-------------------|
| ZONE_009 | 91.7 |
| ZONE_046 | 90.4 |
| ZONE_010 | 89.7 |
| ZONE_028 | 89.5 |
| ZONE_018 | 88.9 |

**Solar (Ground Mount):**

| Zone | Suitability Score |
|------|-------------------|
| ZONE_008 | 84.1 |
| ZONE_035 | 82.9 |
| ZONE_015 | 79.7 |
| ZONE_041 | 79.6 |
| ZONE_017 | 79.4 |

**Battery Energy Storage (Short Duration):**

| Zone | Suitability Score |
|------|-------------------|
| ZONE_002 | 94.2 |
| ZONE_011 | 92.4 |
| ZONE_010 | 92.1 |
| ZONE_047 | 91.6 |
| ZONE_012 | 90.0 |

**Long Duration Energy Storage:**

| Zone | Suitability Score |
|------|-------------------|
| ZONE_019 | 92.5 |
| ZONE_028 | 85.6 |
| ZONE_046 | 82.2 |
| ZONE_006 | 80.9 |
| ZONE_047 | 78.6 |

**Nuclear:**

| Zone | Suitability Score |
|------|-------------------|
| ZONE_046 | 84.0 |
| ZONE_047 | 81.5 |
| ZONE_019 | 76.2 |
| ZONE_028 | 73.2 |
| ZONE_048 | 71.5 |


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
