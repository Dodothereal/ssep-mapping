"""
SSEP Assets Ingestion Module
Ingests existing and pipeline renewable energy assets (REPD-like data)
"""

import logging
from pathlib import Path
from typing import Optional, Tuple
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)

# GB bounding box
GB_BBOX = (-200000, -50000, 700000, 1300000)


def create_synthetic_assets(
    n_assets: int = 500,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic renewable energy assets (REPD-like data).
    
    Simulates existing and pipeline projects for calibration.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    # Technology types and their characteristics
    tech_configs = {
        'Onshore_Wind': {'prob': 0.25, 'capacity_range': (5, 100), 'offshore': False},
        'Solar': {'prob': 0.35, 'capacity_range': (5, 200), 'offshore': False},
        'Offshore_Wind': {'prob': 0.15, 'capacity_range': (100, 1500), 'offshore': True},
        'Battery': {'prob': 0.15, 'capacity_range': (10, 500), 'offshore': False},
        'Biomass': {'prob': 0.05, 'capacity_range': (10, 100), 'offshore': False},
        'Gas': {'prob': 0.05, 'capacity_range': (100, 2000), 'offshore': False}
    }
    
    statuses = ['Operational', 'Under_Construction', 'Consented', 'Planning_Application', 'Scoping']
    status_probs = [0.4, 0.15, 0.2, 0.15, 0.1]
    
    assets = []
    for i in range(n_assets):
        # Select technology
        techs = list(tech_configs.keys())
        probs = [tech_configs[t]['prob'] for t in techs]
        tech = np.random.choice(techs, p=probs)
        config = tech_configs[tech]
        
        # Location
        if config['offshore']:
            # Offshore: east of GB
            x = np.random.uniform(maxx, maxx + 150000)
            y = np.random.uniform(miny + 50000, maxy - 50000)
        else:
            # Onshore: within GB
            x = np.random.uniform(minx + 50000, maxx - 50000)
            y = np.random.uniform(miny + 50000, maxy - 50000)
        
        # Capacity
        cap_min, cap_max = config['capacity_range']
        capacity = np.random.uniform(cap_min, cap_max)
        
        # Status
        status = np.random.choice(statuses, p=status_probs)
        
        # Operational date
        if status == 'Operational':
            op_year = np.random.randint(2010, 2024)
        elif status in ['Under_Construction', 'Consented']:
            op_year = np.random.randint(2024, 2028)
        else:
            op_year = np.random.randint(2027, 2035)
        
        assets.append({
            'asset_id': f"ASSET_{i:05d}",
            'name': f"{tech.replace('_', ' ')} Project {i}",
            'technology': tech,
            'capacity_mw': round(capacity, 1),
            'status': status,
            'operational_year': op_year,
            'is_offshore': config['offshore'],
            'geometry': Point(x, y)
        })
    
    gdf = gpd.GeoDataFrame(assets, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic assets")
    
    return gdf


def ingest_assets(
    config: Optional[dict] = None,
    use_synthetic: bool = True
) -> Tuple['gpd.GeoDataFrame', DatasetInfo]:
    """
    Ingest existing and pipeline renewable energy assets.
    
    Returns
    -------
    gdf : GeoDataFrame
        Asset locations with attributes
    info : DatasetInfo
        Metadata
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'assets' / get_date_str())
    
    if use_synthetic:
        gdf = create_synthetic_assets(n_assets=500)
        source = "synthetic_placeholder"
        notes = "Synthetic REPD-like asset data"
    else:
        try:
            local_path = raw_dir / 'repd.gpkg'
            if local_path.exists():
                gdf = gpd.read_file(local_path)
                source = "BEIS_REPD"
                notes = "Loaded from local cache"
            else:
                logger.warning("REPD data not found, creating synthetic")
                gdf = create_synthetic_assets()
                source = "synthetic_placeholder"
                notes = "REPD unavailable, using synthetic"
        except Exception as e:
            logger.error(f"Error loading assets: {e}")
            gdf = create_synthetic_assets()
            source = "synthetic_placeholder"
            notes = f"Error: {e}, using synthetic"
    
    # Ensure CRS
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:27700")
    elif gdf.crs.to_epsg() != 27700:
        gdf = gdf.to_crs("EPSG:27700")
    
    # Save
    gdf.to_file(raw_dir / 'assets.gpkg', driver='GPKG')
    logger.info(f"Saved assets to {raw_dir / 'assets.gpkg'}")
    
    info = DatasetInfo(
        name='assets',
        source=source,
        dtype='vector',
        row_count=len(gdf),
        crs='EPSG:27700',
        notes=notes
    )
    
    return gdf, info


if __name__ == '__main__':
    gdf, info = ingest_assets(use_synthetic=True)
    print(info)
    print(f"\nAssets by technology:")
    print(gdf['technology'].value_counts())
    print(f"\nAssets by status:")
    print(gdf['status'].value_counts())
