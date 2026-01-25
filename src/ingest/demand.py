"""
SSEP Demand Ingestion Module
Ingests baseline electricity demand and scenario projections
"""

import logging
from pathlib import Path
from typing import Optional, Tuple, Dict
import numpy as np

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)
from .data_sources import (
    fetch_demand_data,
    fetch_ukpn_gsp_insights,
    fetch_ukpn_embedded_capacity
)


def create_synthetic_demand(
    zone_ids: list,
    config: Optional[dict] = None,
    seed: int = 42
) -> 'pd.DataFrame':
    """
    Create synthetic demand data when real data is unavailable.
    
    Parameters
    ----------
    zone_ids : list
        List of zone identifiers
    config : dict, optional
        Configuration dictionary
    seed : int
        Random seed for reproducibility
    
    Returns
    -------
    df : DataFrame
        Synthetic demand data by zone and year
    """
    if not HAS_PANDAS:
        raise ImportError("pandas required")
    
    if config is None:
        config = load_config()
    
    np.random.seed(seed)
    
    # Base demand parameters (GWh per zone per year)
    base_demand_mean = 1500  # GWh
    base_demand_std = 800
    
    # Generate base demand with some spatial variation
    n_zones = len(zone_ids)
    base_demands = np.maximum(
        100,  # Minimum demand
        np.random.normal(base_demand_mean, base_demand_std, n_zones)
    )
    
    # Get scenario multipliers from config
    scenarios = config.get('demand_scenarios', {})
    years = config['general']['milestone_years']
    
    records = []
    for i, zone_id in enumerate(zone_ids):
        for scenario_name, multipliers in scenarios.items():
            for year in years:
                multiplier = multipliers.get(year, 1.0)
                demand = base_demands[i] * multiplier
                
                records.append({
                    'zone_id': zone_id,
                    'scenario': scenario_name,
                    'year': year,
                    'demand_gwh': round(demand, 2),
                    'peak_demand_gw': round(demand / (8760 * 0.6), 3)  # Approximate peak
                })
        
        # Also add base year
        records.append({
            'zone_id': zone_id,
            'scenario': 'baseline',
            'year': config['general']['base_year'],
            'demand_gwh': round(base_demands[i], 2),
            'peak_demand_gw': round(base_demands[i] / (8760 * 0.6), 3)
        })
    
    df = pd.DataFrame(records)
    logger.info(f"Created synthetic demand for {n_zones} zones, {len(scenarios)} scenarios")
    
    return df


def ingest_demand(
    zone_ids: list,
    zones_gdf: 'gpd.GeoDataFrame' = None,
    config: Optional[dict] = None,
    use_synthetic: bool = True,
    ukpn_api_key: Optional[str] = None
) -> Tuple['pd.DataFrame', DatasetInfo]:
    """
    Ingest electricity demand data.
    
    Parameters
    ----------
    zone_ids : list
        List of zone identifiers to create demand for
    zones_gdf : GeoDataFrame, optional
        GeoDataFrame of zones with geometries (for spatial mapping of UKPN data)
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        If True, create synthetic demand data
    ukpn_api_key : str, optional
        UK Power Networks API key for real demand data
    
    Returns
    -------
    df : DataFrame
        Demand data by zone, scenario, and year
    info : DatasetInfo
        Metadata about the ingested dataset
    """
    if not HAS_PANDAS:
        raise ImportError("pandas required")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'demand' / get_date_str())
    cache_dir = ensure_dir(project_root / 'data' / 'cache')
    
    # Try to fetch real UKPN demand data if API key provided
    ukpn_data = None
    ukpn_mapped = False
    
    if not use_synthetic and ukpn_api_key:
        logger.info("Fetching UKPN demand-related data...")
        gsp_insights = fetch_ukpn_gsp_insights(ukpn_api_key, cache_dir)
        embedded_capacity = fetch_ukpn_embedded_capacity(ukpn_api_key, cache_dir)
        
        if gsp_insights or embedded_capacity:
            ukpn_data = {
                'gsp_insights': gsp_insights,
                'embedded_capacity': embedded_capacity
            }
            logger.info("✓ UKPN demand data fetched")
            if gsp_insights:
                logger.info(f"  - GSP Insights: {len(gsp_insights)} GSPs")
            if embedded_capacity:
                logger.info(f"  - Embedded Capacity: {len(embedded_capacity)} records")
            
            # Try to map GSP data to zones
            if zones_gdf is not None and gsp_insights is not None:
                try:
                    import geopandas as gpd
                    logger.info("Mapping UKPN GSP demand to LAD zones...")
                    
                    # Load GSP boundaries (already fetched in network.py)
                    gsp_boundaries_path = cache_dir / 'ukpn_gsp_boundaries.geojson'
                    if gsp_boundaries_path.exists():
                        gsp_gdf = gpd.read_file(gsp_boundaries_path)
                        
                        # Ensure CRS match
                        if zones_gdf.crs.to_epsg() != gsp_gdf.crs.to_epsg():
                            gsp_gdf = gsp_gdf.to_crs(zones_gdf.crs)
                        
                        # Spatial join: which zones intersect which GSPs
                        zones_with_gsp = gpd.sjoin(
                            zones_gdf[['zone_id', 'zone_name', 'geometry']], 
                            gsp_gdf[['grid_supply_point', 'geometry']], 
                            how='left', 
                            predicate='intersects'
                        )
                        
                        # Count GSPs per zone (rough proxy for demand capacity)
                        zone_gsp_count = zones_with_gsp.groupby('zone_id').size().reset_index(name='gsp_count')
                        zone_names = zones_with_gsp.groupby('zone_id')['zone_name'].first().reset_index()
                        zone_demand = zone_gsp_count.merge(zone_names, on='zone_id')
                        
                        # Create demand projections from GSP baseline
                        years = config['general']['milestone_years']
                        scenarios = list(config['demand_scenarios'].keys())
                        
                        records = []
                        for _, row in zone_demand.iterrows():
                            # Estimate baseline demand from GSP count (each GSP ~100 MW peak)
                            estimated_peak_mw = row['gsp_count'] * 100 if row['gsp_count'] > 0 else 50
                            baseline_demand_gwh = estimated_peak_mw * 8760 / 1000  # Annual energy
                            
                            for year in years:
                                for scenario in scenarios:
                                    # Get multiplier from config for this scenario and year
                                    multiplier = config['demand_scenarios'][scenario].get(year, 1.0)
                                    
                                    # Apply multiplier to baseline demand
                                    demand_gwh = baseline_demand_gwh * multiplier
                                    peak_mw = estimated_peak_mw * multiplier
                                    
                                    records.append({
                                        'zone_id': row['zone_id'],
                                        'year': year,
                                        'scenario': scenario,
                                        'demand_GWh': round(demand_gwh, 2),
                                        'peak_demand_MW': round(peak_mw, 2)
                                    })
                        
                        # Fill in zones not covered by UKPN GSPs with estimates
                        ukpn_zones = set(zone_demand['zone_id'])
                        missing_zones = set(zone_ids) - ukpn_zones
                        
                        if missing_zones:
                            logger.info(f"  - {len(ukpn_zones)} zones mapped to UKPN GSPs")
                            logger.info(f"  - {len(missing_zones)} zones outside UKPN area (using UK average)")
                            
                            # UK average demand ~5000 GWh/year per LAD
                            uk_avg_demand = 5000
                            for zone_id in missing_zones:
                                for year in years:
                                    for scenario in scenarios:
                                        year_factor = (year - 2024) / (2050 - 2024)
                                        if scenario == 'net_zero':
                                            demand_gwh = uk_avg_demand * (1 + 1.5 * year_factor)
                                        elif scenario == 'slow_progress':
                                            demand_gwh = uk_avg_demand * (1 + 0.3 * year_factor)
                                        else:
                                            demand_gwh = uk_avg_demand * (1 + 0.8 * year_factor)
                                        
                                        records.append({
                                            'zone_id': zone_id,
                                            'year': year,
                                            'scenario': scenario,
                                            'demand_GWh': round(demand_gwh, 2),
                                            'peak_demand_MW': round(demand_gwh / 8760 * 1000 * 1.2, 2)
                                        })
                        
                        df = pd.DataFrame(records)
                        ukpn_mapped = True
                        source = "UKPN_GSP_Mapped"
                        notes = f"Real demand baseline from UKPN GSP data ({len(ukpn_zones)}/{len(zone_ids)} zones), with scenario projections"
                        logger.info(f"✓ Successfully mapped UKPN GSP demand to {len(ukpn_zones)} zones")
                    
                except Exception as e:
                    logger.error(f"Error mapping UKPN data to zones: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
    
    if not ukpn_mapped:
        if not use_synthetic and ukpn_data:
            logger.warning("⚠️  UKPN data fetched but zone mapping failed - using synthetic")
        elif not use_synthetic:
            logger.warning("⚠️  No UKPN data available - using synthetic demand")
            logger.info("Note: For real demand, UKPN GSP data + BEIS regional statistics needed")
        
        df = create_synthetic_demand(zone_ids, config)
        source = "synthetic_placeholder"
        notes = f"Synthetic demand for {len(zone_ids)} zones"
    
    if use_synthetic or (not ukpn_data and not ukpn_mapped):
        df = create_synthetic_demand(zone_ids, config)
        source = "synthetic_placeholder"
        notes = f"Synthetic demand for {len(zone_ids)} zones"
    
    # Save to raw directory
    output_path = raw_dir / 'demand.parquet'
    df.to_parquet(output_path, index=False)
    logger.info(f"Saved demand data to {output_path}")
    
    # Also save as CSV for inspection
    df.to_csv(raw_dir / 'demand.csv', index=False)
    
    info = DatasetInfo(
        name='demand',
        source=source,
        dtype='tabular',
        row_count=len(df),
        notes=notes
    )
    
    return df, info


def create_hydrogen_demand(
    zone_ids: list,
    config: Optional[dict] = None,
    seed: int = 42
) -> 'pd.DataFrame':
    """
    Create synthetic hydrogen demand data.
    
    Concentrates demand in industrial zones (simulated).
    """
    if not HAS_PANDAS:
        raise ImportError("pandas required")
    
    if config is None:
        config = load_config()
    
    np.random.seed(seed)
    
    n_zones = len(zone_ids)
    years = config['general']['milestone_years']
    
    # Identify "industrial" zones (random selection, ~20% of zones)
    industrial_mask = np.random.random(n_zones) < 0.2
    
    records = []
    for i, zone_id in enumerate(zone_ids):
        is_industrial = industrial_mask[i]
        
        for year in years:
            # H2 demand grows over time
            year_factor = (year - 2024) / (2050 - 2024)
            
            if is_industrial:
                # Industrial zones have significant H2 demand
                h2_demand = np.random.uniform(50, 200) * year_factor
            else:
                # Non-industrial zones have minimal H2 demand
                h2_demand = np.random.uniform(0, 20) * year_factor
            
            records.append({
                'zone_id': zone_id,
                'year': year,
                'h2_demand_kt': round(h2_demand, 2),
                'is_industrial': is_industrial
            })
    
    df = pd.DataFrame(records)
    logger.info(f"Created hydrogen demand for {n_zones} zones")
    
    return df


if __name__ == '__main__':
    # Test demand ingestion
    test_zones = [f"ZONE_{i:03d}" for i in range(10)]
    df, info = ingest_demand(test_zones, use_synthetic=True)
    print(info)
    print(df.head(20))
