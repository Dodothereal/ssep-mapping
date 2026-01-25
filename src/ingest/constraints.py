"""
SSEP Constraints Ingestion Module
Ingests environmental and societal constraint layers
"""

import logging
from pathlib import Path
from typing import Optional, Tuple, List
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import box, Polygon, Point
    from shapely.validation import make_valid
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)
from .data_sources import (
    fetch_protected_areas,
    fetch_ukpn_constraints
)

# GB bounding box
GB_BBOX = (-200000, -50000, 700000, 1300000)


def create_synthetic_protected_areas(
    n_areas: int = 100,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic protected area polygons.
    
    Creates a mix of different protection types scattered across GB.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    protection_types = ['SSSI', 'SAC', 'SPA', 'National_Park', 'AONB', 'Ramsar']
    
    areas = []
    for i in range(n_areas):
        # Random center
        cx = np.random.uniform(minx + 50000, maxx - 50000)
        cy = np.random.uniform(miny + 50000, maxy - 50000)
        
        # Random size (5-50 km radius equivalent)
        size = np.random.uniform(5000, 50000)
        
        # Create irregular polygon
        n_points = np.random.randint(5, 12)
        angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
        radii = size * np.random.uniform(0.7, 1.3, n_points)
        
        points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                  for a, r in zip(angles, radii)]
        
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        ptype = np.random.choice(protection_types)
        
        areas.append({
            'constraint_id': f"PROT_{i:04d}",
            'name': f"Protected Area {i}",
            'type': ptype,
            'is_hard_exclusion': ptype in ['SSSI', 'SAC', 'SPA', 'National_Park', 'AONB', 'Ramsar'],
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(areas, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic protected areas")
    
    return gdf


def create_synthetic_marine_constraints(
    n_areas: int = 30,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic marine constraint areas (MCZs, shipping lanes, etc.).
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    offshore_extent = 200000
    
    constraint_types = ['MCZ', 'Marine_SPA', 'Shipping_Lane', 'Cable_Zone', 'Aggregate_Area']
    
    areas = []
    for i in range(n_areas):
        # Place in offshore area (east of maxx)
        cx = np.random.uniform(maxx, maxx + offshore_extent - 20000)
        cy = np.random.uniform(miny + 50000, maxy - 50000)
        
        ctype = np.random.choice(constraint_types)
        
        # Shipping lanes are elongated
        if ctype == 'Shipping_Lane':
            width = np.random.uniform(5000, 15000)
            length = np.random.uniform(50000, 150000)
            angle = np.random.uniform(0, np.pi)
            
            dx = length/2 * np.cos(angle)
            dy = length/2 * np.sin(angle)
            wx = width/2 * np.cos(angle + np.pi/2)
            wy = width/2 * np.sin(angle + np.pi/2)
            
            polygon = Polygon([
                (cx - dx + wx, cy - dy + wy),
                (cx + dx + wx, cy + dy + wy),
                (cx + dx - wx, cy + dy - wy),
                (cx - dx - wx, cy - dy - wy)
            ])
        else:
            # Regular areas
            size = np.random.uniform(5000, 30000)
            n_points = np.random.randint(5, 10)
            angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
            radii = size * np.random.uniform(0.7, 1.3, n_points)
            
            points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                      for a, r in zip(angles, radii)]
            polygon = Polygon(points)
        
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        is_hard = ctype in ['MCZ', 'Marine_SPA']
        
        areas.append({
            'constraint_id': f"MARINE_{i:04d}",
            'name': f"Marine Constraint {i}",
            'type': ctype,
            'is_hard_exclusion': is_hard,
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(areas, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic marine constraints")
    
    return gdf


def create_synthetic_soft_constraints(
    n_areas: int = 50,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic soft constraint areas (Green Belt, agricultural land, heritage).
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    constraint_types = ['Green_Belt', 'Grade_1_Agricultural', 'Heritage_Site']
    
    areas = []
    for i in range(n_areas):
        cx = np.random.uniform(minx + 30000, maxx - 30000)
        cy = np.random.uniform(miny + 30000, maxy - 30000)
        
        size = np.random.uniform(10000, 80000)
        
        n_points = np.random.randint(6, 15)
        angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
        radii = size * np.random.uniform(0.6, 1.4, n_points)
        
        points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                  for a, r in zip(angles, radii)]
        
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        ctype = np.random.choice(constraint_types)
        
        areas.append({
            'constraint_id': f"SOFT_{i:04d}",
            'name': f"Soft Constraint {i}",
            'type': ctype,
            'is_hard_exclusion': False,
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(areas, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic soft constraints")
    
    return gdf


def ingest_constraints(
    config: Optional[dict] = None,
    use_synthetic: bool = True,
    ukpn_api_key: Optional[str] = None
) -> Tuple['gpd.GeoDataFrame', DatasetInfo]:
    """
    Ingest all constraint layers and combine into single GeoDataFrame.
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        Use synthetic data
    ukpn_api_key : str, optional
        UKPN API key for network constraints data
    
    Returns
    -------
    gdf : GeoDataFrame
        Combined constraint geometries
    info : DatasetInfo
        Metadata
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'constraints' / get_date_str())
    cache_dir = ensure_dir(project_root / 'data' / 'cache')
    
    # Try to fetch UKPN network constraints if API key provided
    ukpn_constraints_data = None
    if not use_synthetic and ukpn_api_key:
        logger.info("Fetching UKPN network constraints data...")
        ukpn_constraints_data = fetch_ukpn_constraints(ukpn_api_key, cache_dir)
        if ukpn_constraints_data:
            logger.info("✓ UKPN constraints data fetched (thermal/voltage limits)")
    
    if use_synthetic or (not ukpn_constraints_data and use_synthetic):
        # Create synthetic constraints
        if not use_synthetic:
            logger.warning("⚠️  No UKPN network constraints available - using synthetic")
            logger.info("Note: For real constraints, Natural England protected areas + UKPN network limits needed")
        protected = create_synthetic_protected_areas(n_areas=100)
        marine = create_synthetic_marine_constraints(n_areas=30)
        soft = create_synthetic_soft_constraints(n_areas=50)
        
        # Combine
        gdf = pd.concat([protected, marine, soft], ignore_index=True)
        source = "synthetic_placeholder"
        notes = "Synthetic constraints - TODO: Natural England protected areas + UKPN network limits"
    else:
        # Have UKPN data - would process it here
        logger.info("Processing UKPN network constraints...")
        # TODO: Process UKPN thermal/voltage limit data
        # TODO: Fetch Natural England protected areas (bulk download)
        # For now, still create synthetic but note we have UKPN data
        protected = create_synthetic_protected_areas(n_areas=100)
        marine = create_synthetic_marine_constraints(n_areas=30)
        soft = create_synthetic_soft_constraints(n_areas=50)
        
        # Combine
        gdf = pd.concat([protected, marine, soft], ignore_index=True)
        source = "UKPN_Partial"
        notes = "UKPN network constraints available but processing not yet implemented - using synthetic"
    
    # Ensure CRS
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:27700")
    elif gdf.crs.to_epsg() != 27700:
        gdf = gdf.to_crs("EPSG:27700")
    
    # Save
    output_path = raw_dir / 'constraints.gpkg'
    gdf.to_file(output_path, driver='GPKG')
    logger.info(f"Saved constraints to {output_path}")
    
    info = DatasetInfo(
        name='constraints',
        source=source,
        dtype='vector',
        row_count=len(gdf),
        bbox=tuple(gdf.total_bounds),
        crs='EPSG:27700',
        geometry_valid=gdf.geometry.is_valid.all(),
        notes=notes
    )
    
    return gdf, info


if __name__ == '__main__':
    gdf, info = ingest_constraints(use_synthetic=True)
    print(info)
    print(gdf.head())
    print(f"\nConstraint types:\n{gdf['type'].value_counts()}")
