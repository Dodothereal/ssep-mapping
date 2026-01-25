"""
SSEP Zone Ingestion Module
Ingests and processes UK Local Authority District boundaries as the zoning backbone
"""

import logging
from pathlib import Path
from typing import Optional, Tuple
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import box, Polygon, MultiPolygon
    from shapely.validation import make_valid
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root, 
    DatasetInfo, logger, get_date_str
)

# GB bounding box in EPSG:27700 (approximate)
GB_BBOX = (-200000, -50000, 700000, 1300000)  # minx, miny, maxx, maxy


def create_synthetic_zones(n_zones: int = 50, seed: int = 42) -> 'gpd.GeoDataFrame':
    """
    Create synthetic zone geometries when real LAD data is unavailable.
    
    Creates a grid of zones covering GB extent as a placeholder.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required for zone creation")
    
    np.random.seed(seed)
    
    # Create a grid covering GB
    minx, miny, maxx, maxy = GB_BBOX
    
    # Calculate grid dimensions
    nx = int(np.ceil(np.sqrt(n_zones * (maxx - minx) / (maxy - miny))))
    ny = int(np.ceil(n_zones / nx))
    
    dx = (maxx - minx) / nx
    dy = (maxy - miny) / ny
    
    zones = []
    zone_ids = []
    zone_names = []
    
    idx = 0
    for i in range(nx):
        for j in range(ny):
            if idx >= n_zones:
                break
            
            x0 = minx + i * dx
            y0 = miny + j * dy
            x1 = x0 + dx
            y1 = y0 + dy
            
            # Add some irregularity
            jitter = dx * 0.1
            polygon = Polygon([
                (x0 + np.random.uniform(-jitter, jitter), y0 + np.random.uniform(-jitter, jitter)),
                (x1 + np.random.uniform(-jitter, jitter), y0 + np.random.uniform(-jitter, jitter)),
                (x1 + np.random.uniform(-jitter, jitter), y1 + np.random.uniform(-jitter, jitter)),
                (x0 + np.random.uniform(-jitter, jitter), y1 + np.random.uniform(-jitter, jitter)),
            ])
            
            zones.append(polygon)
            zone_ids.append(f"ZONE_{idx:03d}")
            zone_names.append(f"Synthetic Zone {idx}")
            idx += 1
    
    gdf = gpd.GeoDataFrame({
        'zone_id': zone_ids,
        'zone_name': zone_names,
        'geometry': zones
    }, crs="EPSG:27700")
    
    # Calculate area in km²
    gdf['area_km2'] = gdf.geometry.area / 1e6
    
    # Assign onshore/offshore (simplified - all onshore for grid)
    gdf['is_offshore'] = False
    
    logger.info(f"Created {len(gdf)} synthetic zones")
    return gdf


def ingest_zones(
    config: Optional[dict] = None,
    use_synthetic: bool = True,
    n_zones: int = 50
) -> Tuple['gpd.GeoDataFrame', DatasetInfo]:
    """
    Ingest zone boundaries from LAD data or create synthetic zones.
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        If True, create synthetic zones instead of downloading
    n_zones : int
        Number of synthetic zones to create
    
    Returns
    -------
    gdf : GeoDataFrame
        Zone geometries with attributes
    info : DatasetInfo
        Metadata about the ingested dataset
    """
    if not HAS_GEO:
        raise ImportError("geopandas required for zone ingestion")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'zones' / get_date_str())
    
    if use_synthetic:
        # Create synthetic zones as placeholder
        gdf = create_synthetic_zones(n_zones=n_zones)
        source = "synthetic_placeholder"
        notes = f"Synthetic {n_zones}-zone grid covering GB extent"
    else:
        # Attempt to load real LAD data
        # In production, this would download from ONS Geoportal
        try:
            # Try to load from local file if exists
            local_path = raw_dir / 'lad_boundaries.gpkg'
            if local_path.exists():
                gdf = gpd.read_file(local_path)
                source = "ONS_Geoportal"
                notes = "Loaded from local cache"
            else:
                # Fallback to synthetic
                logger.warning("LAD data not found, creating synthetic zones")
                gdf = create_synthetic_zones(n_zones=n_zones)
                source = "synthetic_placeholder"
                notes = "LAD data unavailable, using synthetic grid"
        except Exception as e:
            logger.error(f"Error loading LAD data: {e}")
            gdf = create_synthetic_zones(n_zones=n_zones)
            source = "synthetic_placeholder"
            notes = f"Error loading LAD: {e}, using synthetic"
    
    # Standardize columns
    if 'zone_id' not in gdf.columns:
        if 'LAD23CD' in gdf.columns:
            gdf['zone_id'] = gdf['LAD23CD']
        elif 'lad_code' in gdf.columns:
            gdf['zone_id'] = gdf['lad_code']
        else:
            gdf['zone_id'] = [f"ZONE_{i:03d}" for i in range(len(gdf))]
    
    if 'zone_name' not in gdf.columns:
        if 'LAD23NM' in gdf.columns:
            gdf['zone_name'] = gdf['LAD23NM']
        elif 'lad_name' in gdf.columns:
            gdf['zone_name'] = gdf['lad_name']
        else:
            gdf['zone_name'] = gdf['zone_id']
    
    # Ensure CRS is EPSG:27700
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:27700")
    elif gdf.crs.to_epsg() != 27700:
        gdf = gdf.to_crs("EPSG:27700")
    
    # Calculate area if not present
    if 'area_km2' not in gdf.columns:
        gdf['area_km2'] = gdf.geometry.area / 1e6
    
    # Add offshore flag if not present
    if 'is_offshore' not in gdf.columns:
        gdf['is_offshore'] = False
    
    # Fix invalid geometries
    invalid_count = (~gdf.geometry.is_valid).sum()
    if invalid_count > 0:
        logger.warning(f"Fixing {invalid_count} invalid geometries")
        gdf['geometry'] = gdf.geometry.apply(lambda g: make_valid(g) if not g.is_valid else g)
    
    # Save to raw directory
    output_path = raw_dir / 'zones.gpkg'
    gdf.to_file(output_path, driver='GPKG')
    logger.info(f"Saved zones to {output_path}")
    
    # Create dataset info
    bounds = gdf.total_bounds
    info = DatasetInfo(
        name='zones',
        source=source,
        dtype='vector',
        row_count=len(gdf),
        bbox=tuple(bounds),
        crs='EPSG:27700',
        geometry_valid=gdf.geometry.is_valid.all(),
        notes=notes
    )
    
    return gdf, info


def add_offshore_zones(
    onshore_gdf: 'gpd.GeoDataFrame',
    config: Optional[dict] = None,
    buffer_km: float = 200
) -> 'gpd.GeoDataFrame':
    """
    Create offshore zones as buffers from coastal zones.
    
    This is a simplified approach - in production would use actual
    EEZ boundaries and seabed lease areas.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    # Get coastal zones (simplified: zones at edge of coverage)
    minx, miny, maxx, maxy = onshore_gdf.total_bounds
    
    # Create offshore buffer zones along east coast (North Sea)
    buffer_m = buffer_km * 1000
    
    # Eastern offshore zone
    east_offshore = box(maxx, miny, maxx + buffer_m, maxy)
    
    # Create simple offshore zones
    offshore_zones = []
    n_offshore = 10  # Number of offshore zones
    
    height = (maxy - miny) / n_offshore
    for i in range(n_offshore):
        zone_geom = box(
            maxx,
            miny + i * height,
            maxx + buffer_m,
            miny + (i + 1) * height
        )
        offshore_zones.append({
            'zone_id': f"OFFSHORE_{i:03d}",
            'zone_name': f"Offshore Zone {i}",
            'geometry': zone_geom,
            'area_km2': zone_geom.area / 1e6,
            'is_offshore': True
        })
    
    offshore_gdf = gpd.GeoDataFrame(offshore_zones, crs="EPSG:27700")
    
    # Combine with onshore
    combined = pd.concat([onshore_gdf, offshore_gdf], ignore_index=True)
    
    logger.info(f"Added {len(offshore_gdf)} offshore zones")
    return combined


if __name__ == '__main__':
    # Test zone ingestion
    gdf, info = ingest_zones(use_synthetic=True, n_zones=50)
    print(info)
    print(gdf.head())
