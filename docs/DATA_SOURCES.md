# SSEP Data Sources

This document describes the real data sources available for the SSEP pipeline and how to enable them.

## Overview

The pipeline supports both **synthetic** (mock) data and **real** data fetching from UK open data sources. By default, it uses synthetic data. To enable real data fetching, use `use_synthetic=False` when running ingestion or modify the pipeline configuration.

## Implemented Real Data Sources

### 1. Zone Boundaries (LAD)

**Status**: ✅ Fully Implemented

- **Source**: Office for National Statistics (ONS) Geoportal
- **API**: ONS ArcGIS FeatureServer
- **URL**: `https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/`
- **Data**: Local Authority District boundaries (May 2023)
- **Format**: GeoJSON via ArcGIS REST API
- **License**: Open Government License
- **Usage**: Automatically downloads and caches LAD boundaries
- **Cache Duration**: 30 days

**How to Enable**:
```python
from src.ingest.zones import ingest_zones
gdf, info = ingest_zones(use_synthetic=False)
```

### 2. Protected Areas (SSSI, SAC, SPA)

**Status**: ✅ Fully Implemented

- **Source**: Natural England Open Data
- **API**: Natural England ArcGIS Open Data Portal
- **URL**: `https://naturalengland-defra.opendata.arcgis.com/`
- **Data Types**:
  - Sites of Special Scientific Interest (SSSI)
  - Special Areas of Conservation (SAC)
  - Special Protection Areas (SPA)
- **Format**: GeoJSON
- **License**: Open Government License
- **Usage**: Automatically downloads and combines all protection types
- **Cache Duration**: 30 days

**How to Enable**:
```python
from src.ingest.constraints import ingest_constraints
gdf, info = ingest_constraints(use_synthetic=False)
```

**Note**: Marine constraints and soft constraints still use synthetic data (no public API available).

### 3. Network Infrastructure

**Status**: ✅ UK Power Networks Available (FREE!)

- **Primary Source**: UK Power Networks Open Data Portal
- **URL**: https://ukpowernetworks.opendatasoft.com/
- **Data Types**:
  - Grid Supply Points (GSPs) - boundaries and capacity
  - Primary substations - locations and transformers
  - Grid transformers - operational data
  - Capacity registers - embedded generation
  - Constraints - real-time monitoring and breach history
  - Connection queue - project insights
  - Power flows - historic half-hourly data
- **Coverage**: London, South East, East of England (~30% of England)
- **License**: CC BY 4.0 (Open)
- **Usage**: Requires free registration + API key

**132+ Datasets Available Including**:
- `ukpn-grid-supply-points` - GSP area boundaries
- `ukpn-primary-transformers` - Primary substation locations
- `ukpn-gsp-insights` - Detailed GSP capacity metrics
- `ukpn-constraints-real-time-meter-readings` - Live constraint monitoring
- `ukpn-overall-queue-insights` - Connection queue status

**Other DNO Portals** (for rest of GB):
- Scottish Power Energy Networks
- National Grid Electricity Distribution
- SSE Networks
- Electricity North West
- Northern Powergrid

**Transmission Level**:
- National Grid ESO: https://data.nationalgrideso.com/
- Requires partnership for detailed data

### 4. Electricity Demand

**Status**: ⚠️ Partially Implemented (API stub)

- **Source**: National Grid ESO Data Portal
- **API**: National Grid ESO API
- **URL**: `https://data.nationalgrideso.com/`
- **Data Types**:
  - Historical demand by GSP/region
  - Future Energy Scenarios (FES)
- **Alternative**: BEIS Subnational Energy Consumption
- **License**: Open Government License (for some datasets)
- **Usage**: Requires API key and data processing

**Potential Sources**:
- National Grid ESO Data Portal: Historical demand
- Future Energy Scenarios: Projection scenarios
- BEIS Regional Statistics: https://www.gov.uk/government/collections/sub-national-electricity-consumption-data

### 5. Renewable Resources (Wind & Solar)

**Status**: ⚠️ Partially Implemented (API stub)

- **Primary Source**: renewables.ninja
- **API**: `https://www.renewables.ninja/`
- **Data Types**:
  - Wind speed at 100m hub height
  - Global Horizontal Irradiance (GHI)
  - Historical capacity factors
- **Format**: Raster (GeoTIFF) or timeseries
- **License**: Academic/commercial license required
- **Usage**: Requires API token

**Alternative Sources**:
- Met Office DataPoint API: UK-specific weather data
- Copernicus ERA5: Global reanalysis (`https://cds.climate.copernicus.eu/`)
- PVGIS: Solar irradiance for Europe
- EMODnet: Offshore wind resources

**How to Enable**:
1. Sign up for API access at renewables.ninja
2. Set environment variable: `export RENEWABLES_NINJA_TOKEN=your_token`
3. Run with `use_synthetic=False`

### 6. Bathymetry (for Offshore Wind)

**Status**: ⚠️ Not Implemented (uses synthetic)

**Potential Sources**:
- GEBCO: General Bathymetric Chart of the Oceans (`https://www.gebco.net/`)
- EMODnet Bathymetry: `https://www.emodnet-bathymetry.eu/`
- UK Hydrographic Office

## Configuration

### Cache Directory

Downloaded data is cached in: `data/cache/`

Cache is validated based on file age. Default cache durations:
- LAD boundaries: 30 days
- Protected areas: 30 days
- Network data: 90 days
- Resource data: 180 days

### Force Refresh

To force re-download of cached data:

```python
from src.ingest.data_sources import fetch_ons_lad_boundaries

gdf = fetch_ons_lad_boundaries(cache_dir, force_refresh=True)
```

### Pipeline Configuration

To enable real data fetching for the full pipeline, modify `run_pipeline.py`:

```python
# In Phase 1: Data Ingestion
zones_gdf, zones_info = ingest_zones(config, use_synthetic=False)
constraints_gdf, constraints_info = ingest_constraints(config, use_synthetic=False)
# etc.
```

## API Keys and Credentials

For data sources requiring authentication, set environment variables:

```bash
# Renewables.ninja
export RENEWABLES_NINJA_TOKEN=your_token_here

# National Grid ESO (if available)
export NGESO_API_KEY=your_key_here

# Copernicus Climate Data Store
export CDSAPI_KEY=your_key_here
export CDSAPI_URL=https://cds.climate.copernicus.eu/api/v2
```

## Data Source Status Summary

| Dataset | Status | Public API | License Required | Implementation |
|---------|--------|-----------|------------------|----------------|
| LAD Boundaries | ✅ Ready | Yes | No | Complete |
| SSSI/SAC/SPA | ✅ Ready | Yes | No | Complete |
| Marine Constraints | ❌ Not Available | No | N/A | Synthetic only |
| Substations | ⚠️ Stub | No | Yes | Needs partnership |
| Demand Data | ⚠️ Stub | Partial | No | Needs processing |
| Wind Resources | ⚠️ Stub | Yes | Yes | Needs API key |
| Solar Resources | ⚠️ Stub | Yes | Yes | Needs API key |
| Bathymetry | ❌ Not Available | Partial | No | Synthetic only |

## Testing Real Data Fetching

To test individual data fetching functions:

```python
from pathlib import Path
from src.ingest.data_sources import (
    fetch_ons_lad_boundaries,
    fetch_protected_areas,
    get_data_source_info
)

cache_dir = Path('data/cache')

# Test LAD boundaries
lad_gdf = fetch_ons_lad_boundaries(cache_dir)
if lad_gdf is not None:
    print(f"Fetched {len(lad_gdf)} LAD boundaries")

# Test protected areas
protected_gdf = fetch_protected_areas(cache_dir)
if protected_gdf is not None:
    print(f"Fetched {len(protected_gdf)} protected areas")

# Get info about all sources
info = get_data_source_info()
for key, details in info.items():
    print(f"{key}: Implemented={details['implemented']}")
```

## Future Enhancements

To fully implement real data fetching:

1. **Network Data**: Establish data partnership with National Grid ESO
2. **Demand Projections**: Process FES scenarios into zonal projections
3. **Resource Rasters**: Integrate renewables.ninja or ERA5 API
4. **Marine Data**: Access Marine Management Organisation datasets
5. **Bathymetry**: Download GEBCO or EMODnet bathymetry tiles
6. **Existing Assets**: Scrape REPD (Renewable Energy Planning Database)

## Contact for Data Access

- **National Grid ESO**: https://data.nationalgrideso.com/
- **Natural England**: opendata@naturalengland.org.uk
- **renewables.ninja**: info@renewables.ninja
- **BEIS Energy Data**: energystats@beis.gov.uk

## License Compliance

When using real data, ensure compliance with data licenses:
- Most UK government data uses Open Government License v3.0
- Attribute sources appropriately in outputs
- Some commercial datasets require separate licensing
- Check terms before redistribution
