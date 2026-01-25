# SSEP Suitability and Capacity Assumptions

## Overview

This document describes all assumptions used in suitability scoring and build capacity calculations.

## Suitability Scoring Method

The suitability score for each zone-technology combination is calculated using **Multi-Criteria Analysis (MCA)** 
with weighted scoring. Each technology has a set of relevant criteria with associated weights that sum to 1.0.

### Score Calculation

```
suitability_score(zone, tech) = Σ (weight_i × normalized_score_i)
```

Where:
- `normalized_score_i` is the feature value normalized to 0-100 scale
- `weight_i` is the importance weight for that criterion

### Normalization

- **Higher is better**: `score = (value - min) / (max - min) × 100`
- **Lower is better**: `score = 100 - (value - min) / (max - min) × 100`

## Technology Scoring Weights


### Offshore Wind (Fixed)

| Criterion | Weight |
|-----------|--------|
| Wind Resource | 0.40 |
| Water Depth Suitability | 0.20 |
| Distance To Grid | 0.20 |
| Constraint Absence | 0.20 |

### Offshore Wind (Floating)

| Criterion | Weight |
|-----------|--------|
| Wind Resource | 0.45 |
| Water Depth Suitability | 0.15 |
| Distance To Grid | 0.20 |
| Constraint Absence | 0.20 |

### Onshore Wind

| Criterion | Weight |
|-----------|--------|
| Wind Resource | 0.35 |
| Distance To Grid | 0.25 |
| Constraint Absence | 0.25 |
| Settlement Buffer | 0.15 |

### Solar (Ground Mount)

| Criterion | Weight |
|-----------|--------|
| Solar Resource | 0.35 |
| Land Availability | 0.25 |
| Distance To Grid | 0.20 |
| Constraint Absence | 0.20 |

### Battery Energy Storage (Short Duration)

| Criterion | Weight |
|-----------|--------|
| Distance To Grid | 0.50 |
| Land Availability | 0.30 |
| Constraint Absence | 0.20 |

### Long Duration Energy Storage

| Criterion | Weight |
|-----------|--------|
| Geological Suitability | 0.40 |
| Distance To Grid | 0.30 |
| Constraint Absence | 0.30 |

### Nuclear

| Criterion | Weight |
|-----------|--------|
| Cooling Water Access | 0.30 |
| Distance To Grid | 0.25 |
| Constraint Absence | 0.25 |
| Seismic Stability | 0.20 |

### Gas with CCUS

| Criterion | Weight |
|-----------|--------|
| Co2 Storage Proximity | 0.35 |
| Distance To Grid | 0.30 |
| Constraint Absence | 0.20 |
| Industrial Cluster | 0.15 |

### Hydrogen Production (Electrolysis)

| Criterion | Weight |
|-----------|--------|
| Renewable Resource | 0.30 |
| Distance To Grid | 0.25 |
| Water Availability | 0.20 |
| H2 Demand Proximity | 0.25 |

### Hydrogen Storage

| Criterion | Weight |
|-----------|--------|
| Geological Suitability | 0.50 |
| H2 Demand Proximity | 0.30 |
| Constraint Absence | 0.20 |

### Interconnector Connection Zones

| Criterion | Weight |
|-----------|--------|
| Coastal Access | 0.35 |
| Distance To Grid | 0.35 |
| Seabed Suitability | 0.30 |

### Flexible Demand / Data Centres

| Criterion | Weight |
|-----------|--------|
| Grid Strength | 0.40 |
| Connectivity Index | 0.30 |
| Constraint Absence | 0.30 |


## Build Capacity Method

Build capacity per zone is calculated as:

```
max_build(zone, tech) = available_area × density × utilization_factor
```

### Available Area Calculation

1. **Start with zone area** (km²)
2. **Apply geography filter**: Offshore technologies get 0 for onshore zones and vice versa
3. **Remove hard exclusions**: Area under SSSI, SAC, SPA, National Parks, AONBs, Ramsar sites
4. **Reduce for soft constraints**: 50% reduction for Green Belt, Grade 1 Agricultural Land, Heritage Sites
5. **Apply utilization factor**: Technology-specific factor accounting for spacing, access, etc.

## Capacity Density Assumptions

| Technology | Density | Utilization Factor | Max per Zone |
|------------|---------|-------------------|---------------|
| Offshore Wind (Fixed) | 5.0 MW/km² | 0.7 | N/A  |
| Offshore Wind (Floating) | 4.0 MW/km² | 0.6 | N/A  |
| Onshore Wind | 8.0 MW/km² | 0.3 | N/A  |
| Solar (Ground Mount) | 40.0 MW/km² | 0.2 | N/A  |
| Battery Energy Storage (Short Duration) | 500.0 MWh/km² | 0.05 | N/A  |
| Long Duration Energy Storage | 100.0 MWh/km² | 0.01 | N/A  |
| Nuclear | 1000.0 MW/km² | 0.001 | 3.2 GW |
| Gas with CCUS | 200.0 MW/km² | 0.01 | 2.0 GW |
| Hydrogen Production (Electrolysis) | 50.0 MW/km² | 0.05 | N/A  |
| Hydrogen Storage | 50.0 kt/site | N/A | N/A  |
| Interconnector Connection Zones | 2000.0 MW/landing | N/A | N/A  |
| Flexible Demand / Data Centres | 100.0 MW/km² | 0.02 | N/A  |


## Hard Exclusion Zones

The following designation types result in **zero build capacity**:

- SSSI
- SAC
- SPA
- National Park
- AONB
- Ramsar


## Soft Constraint Zones

The following designation types result in **50% capacity reduction**:

- Green Belt
- Grade 1 Agricultural
- Heritage Site


## Cost Assumptions

### Capital Costs (CAPEX)

| Technology | CAPEX (£m/unit) |
|------------|-----------------|
| Offshore Wind (Fixed) | £2800m/GW |
| Offshore Wind (Floating) | £3500m/GW |
| Onshore Wind | £1200m/GW |
| Solar (Ground Mount) | £450m/GW |
| Battery Energy Storage (Short Duration) | £150m/GWh |
| Long Duration Energy Storage | £400m/GWh |
| Nuclear | £8000m/GW |
| Gas with CCUS | £1500m/GW |
| Hydrogen Production (Electrolysis) | £600m/GW |
| Hydrogen Storage | £50m/kt |
| Interconnector Connection Zones | £1000m/GW |
| Flexible Demand / Data Centres | £100m/GW |


## Limitations and Proxies

### Data Proxies Used

The following features use proxy data due to unavailability of real datasets:

1. **Geological suitability**: Proxied by zone area (larger zones assumed to have higher probability of suitable geology)
2. **Cooling water access**: Proxied by coastal proximity (offshore zones or high x-coordinate)
3. **CO2 storage proximity**: Proxied by offshore/coastal location
4. **Industrial cluster proximity**: Proxied by electricity demand
5. **H2 demand proximity**: Proxied by electricity demand

### Synthetic Data

All datasets in this prototype use synthetic placeholder data. Real data sources are documented in 
`data_catalog.csv` but would need to be ingested for production use.

### Key Limitations

1. **No detailed bathymetry**: Offshore wind fixed/floating split not fully implemented
2. **Simplified grid model**: No transmission capacity constraints
3. **No temporal variation**: Resource data uses annual averages only
4. **Simplified exclusions**: Binary hard/soft classification without nuance
5. **No cumulative impact assessment**: Each technology assessed independently

## References

- Weights based on typical MCDA approaches in energy planning literature
- Capacity densities based on UK renewable energy deployment experience
- Cost assumptions based on BEIS/DESNZ published estimates (proxied)
