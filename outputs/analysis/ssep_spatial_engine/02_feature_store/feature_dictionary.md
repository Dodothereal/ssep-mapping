# SSEP Feature Store Dictionary

## Overview

This document describes all features in the zone-level feature store.

## Feature Families

### General Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| zone_id | str | - | Unique zone identifier |
| zone_name | str | - | Human-readable zone name |
| area_km2 | float | km² | Zone area |
| is_offshore | bool | - | True if offshore zone |
| centroid_x | float | m | Zone centroid X coordinate (EPSG:27700) |
| centroid_y | float | m | Zone centroid Y coordinate (EPSG:27700) |

### Resource Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| wind_mean_ms | float | m/s | Mean wind speed at 100m hub height |
| wind_p90_ms | float | m/s | 90th percentile wind speed |
| wind_std_ms | float | m/s | Standard deviation of wind speed |
| solar_mean_kwh_m2 | float | kWh/m²/year | Mean global horizontal irradiance |
| solar_p90_kwh_m2 | float | kWh/m²/year | 90th percentile GHI |

### Constraint Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| pct_constrained | float | % | Percentage of zone area under any constraint |
| pct_hard_exclusion | float | % | Percentage under hard exclusion (no build) |

### Network Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| dist_to_nearest_substation_km | float | km | Distance to nearest transmission substation |
| nearest_substation_capacity_mva | float | MVA | Capacity of nearest substation |
| substations_within_10km | int | - | Count of substations within 10km |
| substations_within_25km | int | - | Count of substations within 25km |
| substations_within_50km | int | - | Count of substations within 50km |
| grid_access_index | float | - | Capacity-weighted grid accessibility score |

### Demand Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| demand_gwh_2024 | float | GWh | Baseline electricity demand |
| demand_gwh_2030 | float | GWh | Projected demand 2030 |
| demand_gwh_2035 | float | GWh | Projected demand 2035 |
| demand_gwh_2040 | float | GWh | Projected demand 2040 |
| demand_gwh_2050 | float | GWh | Projected demand 2050 |

## Data Sources

Features are derived from the following sources:
- Zones: UK Local Authority Districts (synthetic placeholder)
- Wind: Global Wind Atlas (synthetic placeholder)
- Solar: PVGIS (synthetic placeholder)
- Constraints: Natural England protected areas (synthetic placeholder)
- Network: National Grid ESO substations (synthetic placeholder)
- Demand: BEIS subnational statistics (synthetic placeholder)

## Notes

- All spatial data uses EPSG:27700 (British National Grid)
- Placeholder data is used where real data is unavailable
- See data_catalog.csv for full provenance information
