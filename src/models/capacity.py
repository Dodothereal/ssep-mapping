"""
SSEP Build Capacity Module
Calculates maximum build capacity per zone per technology
"""

import logging
from pathlib import Path
from typing import Optional, Dict, Tuple
import numpy as np

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger
)


def calculate_available_area(
    feature_store: 'pd.DataFrame',
    tech: str,
    config: Optional[dict] = None
) -> np.ndarray:
    """
    Calculate available area for development in each zone.
    
    Parameters
    ----------
    feature_store : DataFrame
        Zone-level features
    tech : str
        Technology identifier
    config : dict
        Configuration
    
    Returns
    -------
    available_area : array
        Available area in km² for each zone
    """
    if config is None:
        config = load_config()
    
    tech_config = config['technologies'].get(tech, {})
    density_config = config['capacity_density'].get(tech, {})
    
    base_area = feature_store['area_km2'].values.copy()
    
    # Apply geography filter
    geography = tech_config.get('geography', 'onshore')
    is_offshore = feature_store['is_offshore'].values
    
    if geography == 'offshore':
        base_area = np.where(is_offshore, base_area, 0)
    elif geography == 'onshore':
        base_area = np.where(~is_offshore, base_area, 0)
    elif geography == 'coastal':
        # Simplified: use a fraction of offshore and edge onshore zones
        coastal_mask = is_offshore | (feature_store['centroid_x'].values > 500000)
        base_area = np.where(coastal_mask, base_area * 0.3, 0)
    
    # Apply constraint reduction
    pct_constrained = feature_store['pct_constrained'].values / 100
    pct_hard_exclusion = feature_store['pct_hard_exclusion'].values / 100
    
    # Remove hard exclusion areas entirely
    base_area *= (1 - pct_hard_exclusion)
    
    # Soft constraints reduce by 50%
    soft_constraint_pct = np.maximum(0, pct_constrained - pct_hard_exclusion)
    base_area *= (1 - 0.5 * soft_constraint_pct)
    
    # Apply utilization factor
    utilization = density_config.get('utilization_factor', 0.1)
    available_area = base_area * utilization
    
    return available_area


def calculate_build_cap(
    feature_store: 'pd.DataFrame',
    tech: str,
    config: Optional[dict] = None
) -> 'pd.DataFrame':
    """
    Calculate maximum build capacity for a technology in each zone.
    
    Parameters
    ----------
    feature_store : DataFrame
        Zone-level features
    tech : str
        Technology identifier
    config : dict
        Configuration
    
    Returns
    -------
    caps : DataFrame
        Build caps by zone
    """
    if not HAS_PANDAS:
        raise ImportError("pandas required")
    
    if config is None:
        config = load_config()
    
    tech_config = config['technologies'].get(tech, {})
    density_config = config['capacity_density'].get(tech, {})
    
    zone_ids = feature_store['zone_id'].values
    n_zones = len(zone_ids)
    
    # Get available area
    available_area = calculate_available_area(feature_store, tech, config)
    
    # Get density (MW or MWh per km²)
    units = tech_config.get('units', 'GW')
    
    if units == 'GW':
        density = density_config.get('mw_per_km2', 10)
        capacity_mw = available_area * density
        capacity = capacity_mw / 1000  # Convert to GW
    elif units == 'GWh':
        density = density_config.get('mwh_per_km2', 100)
        capacity_mwh = available_area * density
        capacity = capacity_mwh / 1000  # Convert to GWh
    elif units == 'kt':
        # Hydrogen storage - use site-based approach
        kt_per_site = density_config.get('kt_per_site', 50)
        max_sites = density_config.get('max_sites_per_zone', 2)
        # Get min area per site from config
        opt_config = config.get('optimisation', {})
        min_area_per_site = opt_config.get('min_area_per_site_km2', 50)
        # Only zones with suitable geology get storage
        suitable_mask = available_area > (min_area_per_site / 5)  # At least 1/5 of site area
        n_sites = np.where(suitable_mask, np.minimum(max_sites, np.floor(available_area / min_area_per_site)), 0)
        capacity = n_sites * kt_per_site
    else:
        capacity = available_area * 10 / 1000  # Default
    
    # Apply per-zone maximums if specified
    max_per_zone = density_config.get('max_per_zone_gw', None)
    if max_per_zone is not None:
        capacity = np.minimum(capacity, max_per_zone)
    
    # Special handling for point-based infrastructure
    if tech == 'interconnectors':
        mw_per_landing = density_config.get('mw_per_landing', 2000)
        max_landings = density_config.get('max_landings_per_zone', 2)
        # Only coastal zones
        is_coastal = feature_store['is_offshore'].values | (feature_store['centroid_x'].values > 500000)
        n_landings = np.where(is_coastal, max_landings, 0)
        capacity = n_landings * mw_per_landing / 1000  # GW
    
    # Ensure non-negative
    capacity = np.maximum(0, capacity)
    
    caps_df = pd.DataFrame({
        'zone_id': zone_ids,
        'technology': tech,
        'max_build_capacity': np.round(capacity, 3),
        'units': units,
        'available_area_km2': np.round(available_area, 2)
    })
    
    return caps_df


def calculate_all_build_caps(
    feature_store: 'pd.DataFrame',
    config: Optional[dict] = None
) -> 'pd.DataFrame':
    """
    Calculate build caps for all technologies.
    
    Returns
    -------
    all_caps : DataFrame
        Build caps for all zones and technologies
    """
    if config is None:
        config = load_config()
    
    technologies = config['technologies']
    
    all_caps = []
    
    for tech, tech_config in technologies.items():
        if tech_config.get('enabled', True):
            logger.info(f"Calculating build caps for {tech}")
            caps = calculate_build_cap(feature_store, tech, config)
            all_caps.append(caps)
    
    caps_df = pd.concat(all_caps, ignore_index=True)
    
    # Summary statistics
    summary = caps_df.groupby('technology').agg({
        'max_build_capacity': ['sum', 'mean', 'max'],
        'available_area_km2': 'sum'
    }).round(2)
    
    logger.info(f"\nBuild cap summary by technology:")
    logger.info(f"\n{summary}")
    
    return caps_df


def create_assumptions_doc(config: Optional[dict] = None) -> str:
    """
    Create markdown documentation of all assumptions.
    """
    if config is None:
        config = load_config()
    
    doc = """# SSEP Suitability and Capacity Assumptions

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

"""
    
    # Add weights for each technology
    for tech, weights in config['scoring_weights'].items():
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        doc += f"\n### {tech_name}\n\n"
        doc += "| Criterion | Weight |\n|-----------|--------|\n"
        for criterion, weight in weights.items():
            doc += f"| {criterion.replace('_', ' ').title()} | {weight:.2f} |\n"
    
    doc += """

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

"""
    
    # Add density assumptions
    doc += "| Technology | Density | Utilization Factor | Max per Zone |\n"
    doc += "|------------|---------|-------------------|---------------|\n"
    
    for tech, density in config['capacity_density'].items():
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        units = config['technologies'].get(tech, {}).get('units', 'GW')
        
        if 'mw_per_km2' in density:
            dens_str = f"{density['mw_per_km2']} MW/km²"
        elif 'mwh_per_km2' in density:
            dens_str = f"{density['mwh_per_km2']} MWh/km²"
        elif 'kt_per_site' in density:
            dens_str = f"{density['kt_per_site']} kt/site"
        elif 'mw_per_landing' in density:
            dens_str = f"{density['mw_per_landing']} MW/landing"
        else:
            dens_str = "N/A"
        
        util = density.get('utilization_factor', 'N/A')
        max_zone = density.get('max_per_zone_gw', 'N/A')
        
        doc += f"| {tech_name} | {dens_str} | {util} | {max_zone} {units if max_zone != 'N/A' else ''} |\n"
    
    doc += """

## Hard Exclusion Zones

The following designation types result in **zero build capacity**:

"""
    
    for exclusion in config['exclusions']['hard']:
        doc += f"- {exclusion.replace('_', ' ')}\n"
    
    doc += """

## Soft Constraint Zones

The following designation types result in **50% capacity reduction**:

"""
    
    for exclusion in config['exclusions']['soft']:
        doc += f"- {exclusion.replace('_', ' ')}\n"
    
    doc += """

## Cost Assumptions

### Capital Costs (CAPEX)

| Technology | CAPEX (£m/unit) |
|------------|-----------------|
"""
    
    for tech, cost in config['cost_coefficients']['capex'].items():
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        units = config['technologies'].get(tech, {}).get('units', 'GW')
        doc += f"| {tech_name} | £{cost}m/{units} |\n"
    
    doc += """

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
"""
    
    return doc


def save_suitability_caps(
    scores: 'pd.DataFrame',
    caps: 'pd.DataFrame',
    reasons: 'pd.DataFrame',
    config: Optional[dict] = None
) -> None:
    """Save suitability scores, build caps, and documentation."""
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    output_dir = ensure_dir(project_root / config['paths']['suitability_caps'])
    
    # Save data
    scores.to_parquet(output_dir / 'suitability_scores.parquet', index=False)
    caps.to_parquet(output_dir / 'build_caps.parquet', index=False)
    reasons.to_parquet(output_dir / 'suitability_reasons.parquet', index=False)
    
    # Also save as CSV for inspection
    scores.to_csv(output_dir / 'suitability_scores.csv', index=False)
    caps.to_csv(output_dir / 'build_caps.csv', index=False)
    
    # Create assumptions document
    assumptions_doc = create_assumptions_doc(config)
    with open(output_dir / 'assumptions.md', 'w') as f:
        f.write(assumptions_doc)
    
    logger.info(f"Suitability and caps saved to {output_dir}")


if __name__ == '__main__':
    from ..features.feature_store import build_feature_store
    from .suitability import calculate_all_suitability_scores
    
    feature_store = build_feature_store()
    scores, reasons = calculate_all_suitability_scores(feature_store)
    caps = calculate_all_build_caps(feature_store)
    
    save_suitability_caps(scores, caps, reasons)
    
    print("\nScores sample:")
    print(scores.head())
    print("\nCaps sample:")
    print(caps.head())
