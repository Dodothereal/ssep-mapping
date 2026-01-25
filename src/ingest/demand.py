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
    config: Optional[dict] = None,
    use_synthetic: bool = True
) -> Tuple['pd.DataFrame', DatasetInfo]:
    """
    Ingest electricity demand data.
    
    Parameters
    ----------
    zone_ids : list
        List of zone identifiers to create demand for
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        If True, create synthetic demand data
    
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
    
    if use_synthetic:
        df = create_synthetic_demand(zone_ids, config)
        source = "synthetic_placeholder"
        notes = f"Synthetic demand for {len(zone_ids)} zones with scenario multipliers"
    else:
        # Attempt to load real BEIS subnational data
        try:
            local_path = raw_dir / 'subnational_electricity.csv'
            if local_path.exists():
                df = pd.read_csv(local_path)
                source = "BEIS"
                notes = "Loaded from local cache"
            else:
                logger.warning("BEIS demand data not found, creating synthetic")
                df = create_synthetic_demand(zone_ids, config)
                source = "synthetic_placeholder"
                notes = "BEIS data unavailable, using synthetic"
        except Exception as e:
            logger.error(f"Error loading demand data: {e}")
            df = create_synthetic_demand(zone_ids, config)
            source = "synthetic_placeholder"
            notes = f"Error loading BEIS: {e}, using synthetic"
    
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
