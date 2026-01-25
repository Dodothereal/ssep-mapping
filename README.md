# SSEP Spatial Engine

GB-wide Strategic Spatial Energy Planning (SSEP) prototype that co-optimises all major energy technologies.

## Overview

This project builds a reproducible pipeline for strategic spatial energy planning that:

1. **Ingests** open datasets (vector, raster, tabular) into a clean data lake
2. **Creates** a zonal feature store (one row per zone, plus tech-specific features)
3. **Produces** per-technology suitability scores and per-zone build caps
4. **Runs** a multi-period portfolio optimiser for 2030/2035/2040/2050 pathways
5. **Exports** maps, tables, and a decision-ready summary

## Technologies Covered

- Offshore Wind (Fixed & Floating)
- Onshore Wind
- Solar (Ground Mount)
- Battery Storage (BESS)
- Long-Duration Energy Storage (LDES)
- Nuclear
- Gas with CCUS
- Hydrogen Production & Storage
- Interconnectors
- Flexible Demand / Data Centres

## Quick Start

### Prerequisites

```bash
pip install -r requirements.txt
```

### Run the Pipeline

```bash
python run_pipeline.py
```

Or run specific phases:

```bash
python run_pipeline.py --phase 1  # Data ingestion only
python run_pipeline.py --phase 4  # Suitability scoring only
```

### Real vs Synthetic Data

By default, the pipeline uses **synthetic (mock) data** for quick prototyping. To fetch **real data** from UK open sources:

```bash
# Test real data sources
python test_data_sources.py

# Modify ingestion in run_pipeline.py
# Change use_synthetic=True to use_synthetic=False
```

**Real data sources implemented**:
- ✅ ONS Local Authority District boundaries (fully automated)
- ✅ Natural England protected areas (SSSI, SAC, SPA)
- ⚠️ Network, demand, and resource data (requires API keys)

See [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) for details on enabling real data.

### Output Locations

After running, outputs are in `outputs/analysis/ssep_spatial_engine/`:

| Directory | Contents |
|-----------|----------|
| `01_catalog/` | Data catalog and manifest |
| `02_feature_store/` | Zone features and dictionary |
| `03_suitability_caps/` | Suitability scores, build caps, assumptions |
| `04_optimisation/` | Pathway results and summary metrics |
| `05_outputs_reports/` | Decision pack, maps, and tables |

## Project Structure

```
ssep-mapping/
├── configs/
│   └── config.yaml          # All parameters and weights
├── data/
│   ├── raw/                  # Original datasets by source
│   ├── interim/              # Cleaned/transformed data
│   └── processed/            # Feature store and final data
├── src/
│   ├── ingest/               # Data ingestion modules
│   ├── transform/            # Cleaning and standardisation
│   ├── features/             # Feature engineering
│   ├── models/               # Suitability scoring and caps
│   ├── optimise/             # Pathway optimization
│   └── viz/                  # Visualization and reports
├── outputs/
│   └── analysis/
│       └── ssep_spatial_engine/
├── run_pipeline.py           # Main pipeline runner
└── requirements.txt
```

## Configuration

All scoring weights, cost coefficients, and parameters are in `configs/config.yaml`:

- **Scoring Weights**: MCA weights for each technology's suitability criteria
- **Capacity Density**: MW/km² assumptions for each technology
- **Cost Coefficients**: CAPEX and network penalty values
- **Demand Scenarios**: Multipliers for future demand growth
- **Exclusions**: Hard and soft constraint definitions

## Pipeline Phases

| Phase | Description |
|-------|-------------|
| 0 | Project structure verification |
| 1 | Data ingestion (zones, demand, resources, constraints, network, hydrogen) |
| 2 | Standardisation and CRS harmonisation |
| 3 | Feature store creation |
| 4 | Suitability scoring and build cap calculation |
| 5 | Multi-period pathway optimization |
| 6 | Output generation (maps, tables, decision pack) |

## Key Outputs

### Feature Store (`feature_store.parquet`)
- Zone-level features including wind/solar resource, constraints, network access, demand

### Suitability Scores (`suitability_scores.parquet`)
- Technology-specific suitability (0-100) for each zone

### Build Caps (`build_caps.parquet`)
- Maximum deployable capacity per technology per zone

### Pathways (`pathways.parquet`)
- Optimal build decisions by zone, technology, and year
- Three pathway options: Cost Minimising, Constraint Minimising, Balanced

### Decision Pack (`decision_pack.md`)
- Executive summary and methodology
- Pathway comparison and recommendations
- Assumptions and limitations

## Data Notes

**This prototype uses synthetic placeholder data.** All datasets are programmatically generated to demonstrate the pipeline functionality. For production use, replace with real data sources as documented in `data_catalog.csv`.

## CRS

- Onshore: EPSG:27700 (British National Grid)
- Offshore: EPSG:27700 (kept consistent)

## License

See LICENSE file for details.

## Contributing

Contributions welcome. Please read the assumptions documentation before proposing changes to scoring weights or methodology.