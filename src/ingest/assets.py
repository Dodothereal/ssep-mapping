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
from .data_sources import fetch_repd_renewable_assets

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
    use_synthetic: bool = True,
    cache_dir: Path = None
) -> Tuple['gpd.GeoDataFrame', DatasetInfo]:
    """
    Ingest existing and pipeline renewable energy assets.
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool, default=True
        If True, create synthetic data. If False, fetch from REPD.
    cache_dir : Path, optional
        Directory for caching downloaded data
    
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
    
    if not cache_dir:
        cache_dir = project_root / 'data' / 'cache'
    
    gdf = None
    repd_available = False
    
    if not use_synthetic:
        logger.info("Attempting to fetch real renewable assets from REPD...")
        repd_data = fetch_repd_renewable_assets(cache_dir=cache_dir)
        
        if repd_data is not None and len(repd_data) > 0:
            repd_available = True
            logger.info(f"✓ Fetched {len(repd_data)} renewable assets from REPD")
            
            # Convert to GeoDataFrame
            gdf = gpd.GeoDataFrame(
                repd_data,
                geometry=gpd.points_from_xy(repd_data['lon'], repd_data['lat']),
                crs="EPSG:4326"
            ).to_crs("EPSG:27700")
            
            # Standardize technology names
            tech_mapping = {
                'Wind Onshore': 'Onshore_Wind',
                'Wind Offshore': 'Offshore_Wind',
                'Solar Photovoltaics': 'Solar',
                'Biomass': 'Biomass',
                'Anaerobic Digestion': 'Biomass',
                'EfW': 'Waste_to_Energy',
                'Landfill Gas': 'Waste_to_Energy',
                'Sewage Sludge Digestion': 'Biomass',
                'Hydro': 'Hydro',
                'Wave': 'Wave',
                'Tidal': 'Tidal',
                'Geothermal': 'Geothermal'
            }
            
            gdf['technology'] = gdf['technology_type'].replace(tech_mapping, regex=True)
            
            # Standardize status names
            gdf['status'] = gdf['status_short']
            
            # Add year_online from operational_date
            if 'operational_date' in gdf.columns:
                gdf['year_online'] = pd.to_datetime(gdf['operational_date'], errors='coerce').dt.year
            else:
                gdf['year_online'] = None
            
            # Keep relevant columns
            cols_to_keep = ['ref_id', 'site_name', 'technology', 'capacity_mw', 'status', 
                          'year_online', 'operator', 'county', 'region', 'geometry']
            cols_to_keep = [c for c in cols_to_keep if c in gdf.columns]
            gdf = gdf[cols_to_keep].copy()
            
            # Rename capacity column
            if 'capacity_mw' in gdf.columns:
                gdf = gdf.rename(columns={'capacity_mw': 'capacity_MW'})
            
            source = "REPD_Renewable_Assets"
            notes = f"Real renewable assets from REPD: {(gdf['status'] == 'Operational').sum()} operational, {(gdf['status'] != 'Operational').sum()} pipeline"
            
            logger.info(f"  - Technology breakdown:")
            for tech, count in gdf['technology'].value_counts().head(5).items():
                logger.info(f"    • {tech}: {count} projects")
    
    if gdf is None or len(gdf) == 0:
        logger.info("Creating synthetic renewable assets...")
        gdf = create_synthetic_assets(n_assets=500)
        source = "synthetic_placeholder"
        notes = "Synthetic REPD-like asset data"
    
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
