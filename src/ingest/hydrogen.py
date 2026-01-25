"""
SSEP Hydrogen Ingestion Module
Ingests hydrogen demand clusters and storage potential data
"""

import logging
from pathlib import Path
from typing import Optional, Tuple
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point, Polygon
    from shapely.validation import make_valid
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)

# GB bounding box
GB_BBOX = (-200000, -50000, 700000, 1300000)


def create_synthetic_h2_demand_clusters(
    n_clusters: int = 20,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic hydrogen demand clusters (industrial regions).
    
    Represents major industrial areas with significant H2 demand potential.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    # Industry types and their H2 demand characteristics
    industry_types = [
        ('Steel', 'high'),
        ('Chemical', 'high'),
        ('Refinery', 'high'),
        ('Cement', 'medium'),
        ('Glass', 'medium'),
        ('Food_Processing', 'low'),
        ('General_Manufacturing', 'low')
    ]
    
    clusters = []
    for i in range(n_clusters):
        # Random location (slightly clustered toward center/south)
        cx = np.random.uniform(minx + 100000, maxx - 100000)
        cy = np.random.uniform(miny + 100000, maxy - 200000)  # Bias toward south
        
        # Random size
        size = np.random.uniform(10000, 40000)
        
        # Create irregular polygon
        n_points = np.random.randint(6, 12)
        angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
        radii = size * np.random.uniform(0.7, 1.3, n_points)
        
        points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                  for a, r in zip(angles, radii)]
        
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        # Select industry type
        industry, demand_level = industry_types[np.random.randint(0, len(industry_types))]
        
        # Demand estimates (kt H2/year at 2050)
        demand_ranges = {'high': (50, 200), 'medium': (20, 80), 'low': (5, 30)}
        demand_2050 = np.random.uniform(*demand_ranges[demand_level])
        
        clusters.append({
            'cluster_id': f"H2_CLUSTER_{i:04d}",
            'name': f"Industrial Cluster {i}",
            'industry_type': industry,
            'demand_level': demand_level,
            'h2_demand_2030_kt': round(demand_2050 * 0.2, 1),
            'h2_demand_2035_kt': round(demand_2050 * 0.4, 1),
            'h2_demand_2040_kt': round(demand_2050 * 0.7, 1),
            'h2_demand_2050_kt': round(demand_2050, 1),
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(clusters, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic H2 demand clusters")
    
    return gdf


def create_synthetic_h2_storage_potential(
    n_sites: int = 30,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic hydrogen storage potential sites.
    
    Based on simplified geology proxy (salt caverns, depleted gas fields).
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    storage_types = [
        ('Salt_Cavern', 'high'),
        ('Depleted_Gas_Field', 'high'),
        ('Aquifer', 'medium'),
        ('Lined_Rock_Cavern', 'low')
    ]
    
    sites = []
    for i in range(n_sites):
        # Random location
        cx = np.random.uniform(minx + 50000, maxx - 50000)
        cy = np.random.uniform(miny + 50000, maxy - 50000)
        
        # Random size
        size = np.random.uniform(5000, 25000)
        
        # Create polygon
        n_points = np.random.randint(5, 10)
        angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
        radii = size * np.random.uniform(0.8, 1.2, n_points)
        
        points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                  for a, r in zip(angles, radii)]
        
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        # Select storage type
        stype, capacity_level = storage_types[np.random.randint(0, len(storage_types))]
        
        # Capacity estimates (kt H2)
        capacity_ranges = {'high': (100, 500), 'medium': (30, 150), 'low': (10, 50)}
        capacity = np.random.uniform(*capacity_ranges[capacity_level])
        
        # Suitability score (0-100)
        suitability = np.random.uniform(40, 95)
        
        sites.append({
            'site_id': f"H2_STORAGE_{i:04d}",
            'name': f"H2 Storage Site {i}",
            'storage_type': stype,
            'capacity_level': capacity_level,
            'capacity_kt': round(capacity, 1),
            'suitability_score': round(suitability, 1),
            'development_status': np.random.choice(['potential', 'assessed', 'planned']),
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(sites, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic H2 storage sites")
    
    return gdf


def create_synthetic_ldes_potential(
    n_sites: int = 25,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic long-duration energy storage potential sites.
    
    Includes pumped hydro, compressed air, liquid air, etc.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    ldes_types = [
        ('Pumped_Hydro', 'Requires elevation differential'),
        ('CAES', 'Compressed air - salt caverns'),
        ('LAES', 'Liquid air - any location'),
        ('Gravity_Storage', 'Disused mines/shafts'),
        ('Flow_Battery', 'Large scale vanadium/zinc')
    ]
    
    sites = []
    for i in range(n_sites):
        ldes_type, description = ldes_types[np.random.randint(0, len(ldes_types))]
        
        # Pumped hydro tends to be in hilly areas (higher y in GB)
        if ldes_type == 'Pumped_Hydro':
            cx = np.random.uniform(minx + 50000, maxx - 100000)
            cy = np.random.uniform((miny + maxy) / 2, maxy - 100000)
        else:
            cx = np.random.uniform(minx + 50000, maxx - 50000)
            cy = np.random.uniform(miny + 50000, maxy - 50000)
        
        # Size varies by type
        if ldes_type == 'Pumped_Hydro':
            size = np.random.uniform(20000, 50000)
            capacity_gwh = np.random.uniform(1, 10)
        elif ldes_type in ['CAES', 'Gravity_Storage']:
            size = np.random.uniform(5000, 20000)
            capacity_gwh = np.random.uniform(0.5, 5)
        else:
            size = np.random.uniform(2000, 10000)
            capacity_gwh = np.random.uniform(0.1, 2)
        
        # Create polygon
        n_points = np.random.randint(5, 10)
        angles = np.sort(np.random.uniform(0, 2*np.pi, n_points))
        radii = size * np.random.uniform(0.7, 1.3, n_points)
        
        points = [(cx + r * np.cos(a), cy + r * np.sin(a)) 
                  for a, r in zip(angles, radii)]
        
        polygon = Polygon(points)
        if not polygon.is_valid:
            polygon = make_valid(polygon)
        
        sites.append({
            'site_id': f"LDES_{i:04d}",
            'name': f"LDES Site {i}",
            'ldes_type': ldes_type,
            'description': description,
            'capacity_gwh': round(capacity_gwh, 2),
            'duration_hours': np.random.choice([4, 8, 12, 24, 48, 100]),
            'suitability_score': round(np.random.uniform(30, 90), 1),
            'geometry': polygon,
            'area_km2': polygon.area / 1e6
        })
    
    gdf = gpd.GeoDataFrame(sites, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic LDES sites")
    
    return gdf


def ingest_hydrogen(
    config: Optional[dict] = None,
    use_synthetic: bool = True
) -> Tuple[dict, DatasetInfo]:
    """
    Ingest hydrogen and long-duration storage data.
    
    Returns
    -------
    h2_data : dict
        Dictionary containing demand clusters, storage sites, and LDES
    info : DatasetInfo
        Metadata
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'hydrogen' / get_date_str())
    
    if use_synthetic:
        demand_clusters = create_synthetic_h2_demand_clusters()
        storage_sites = create_synthetic_h2_storage_potential()
        ldes_sites = create_synthetic_ldes_potential()
        source = "synthetic_placeholder"
        notes = "Synthetic H2 demand clusters, storage, and LDES sites"
    else:
        try:
            demand_path = raw_dir / 'h2_demand_clusters.gpkg'
            if demand_path.exists():
                demand_clusters = gpd.read_file(demand_path)
                storage_sites = gpd.read_file(raw_dir / 'h2_storage.gpkg')
                ldes_sites = gpd.read_file(raw_dir / 'ldes_sites.gpkg')
                source = "BEIS_BGS"
                notes = "Loaded from local cache"
            else:
                logger.warning("Hydrogen data not found, creating synthetic")
                demand_clusters = create_synthetic_h2_demand_clusters()
                storage_sites = create_synthetic_h2_storage_potential()
                ldes_sites = create_synthetic_ldes_potential()
                source = "synthetic_placeholder"
                notes = "Real data unavailable, using synthetic"
        except Exception as e:
            logger.error(f"Error loading hydrogen data: {e}")
            demand_clusters = create_synthetic_h2_demand_clusters()
            storage_sites = create_synthetic_h2_storage_potential()
            ldes_sites = create_synthetic_ldes_potential()
            source = "synthetic_placeholder"
            notes = f"Error: {e}, using synthetic"
    
    # Save
    demand_clusters.to_file(raw_dir / 'h2_demand_clusters.gpkg', driver='GPKG')
    storage_sites.to_file(raw_dir / 'h2_storage_potential.gpkg', driver='GPKG')
    ldes_sites.to_file(raw_dir / 'ldes_sites.gpkg', driver='GPKG')
    
    h2_data = {
        'demand_clusters': demand_clusters,
        'storage_sites': storage_sites,
        'ldes_sites': ldes_sites
    }
    
    info = DatasetInfo(
        name='hydrogen',
        source=source,
        dtype='vector',
        row_count=len(demand_clusters) + len(storage_sites) + len(ldes_sites),
        crs='EPSG:27700',
        notes=notes
    )
    
    return h2_data, info


if __name__ == '__main__':
    h2_data, info = ingest_hydrogen(use_synthetic=True)
    print(info)
    print(f"\nDemand clusters: {len(h2_data['demand_clusters'])}")
    print(f"Storage sites: {len(h2_data['storage_sites'])}")
    print(f"LDES sites: {len(h2_data['ldes_sites'])}")
