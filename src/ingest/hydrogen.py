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
from .data_sources import fetch_repd_hydrogen, fetch_repd_storage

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
    use_synthetic: bool = True,
    cache_dir: Path = None
) -> Tuple[dict, DatasetInfo]:
    """
    Ingest hydrogen and long-duration storage data.
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool, default=True
        If True, create synthetic data. If False, attempt to fetch real REPD data.
    cache_dir : Path, optional
        Directory for caching downloaded data
    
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
    
    if not cache_dir:
        cache_dir = project_root / 'data' / 'cache'
    
    # Initialize with defaults
    repd_available = False
    demand_clusters = None
    storage_sites = None
    ldes_sites = None
    
    if not use_synthetic:
        logger.info("Attempting to fetch real hydrogen data from REPD...")
        repd_data = fetch_repd_hydrogen(cache_dir=cache_dir)
        
        if repd_data is not None and len(repd_data) > 0:
            repd_available = True
            logger.info(f"✓ Fetched {len(repd_data)} hydrogen projects from REPD")
            
            # Convert to GeoDataFrame
            repd_gdf = gpd.GeoDataFrame(
                repd_data,
                geometry=gpd.points_from_xy(repd_data['lon'], repd_data['lat']),
                crs="EPSG:4326"
            ).to_crs("EPSG:27700")
            
            # Separate by technology type and development status
            # Demand clusters = operational or under construction hydrogen production
            production_mask = (
                (repd_gdf['technology_type'].str.contains('Hydrogen', case=False, na=False)) &
                (repd_gdf['status_short'].isin(['Operational', 'Under Construction', 'Awaiting Construction']))
            )
            
            if production_mask.sum() > 0:
                production_sites = repd_gdf[production_mask].copy()
                
                # Create demand clusters from production sites (add buffer for demand area)
                demand_clusters_list = []
                for idx, row in production_sites.iterrows():
                    # 5km radius buffer around production site
                    buffer_geom = row.geometry.buffer(5000)
                    
                    demand_clusters_list.append({
                        'cluster_id': f"REPD_{row['ref_id']}",
                        'name': row['site_name'],
                        'industry_type': 'Hydrogen_Production',
                        'demand_level': 'medium' if pd.isna(row['capacity_mw']) or row['capacity_mw'] < 10 else 'high',
                        'h2_demand_tpa': row['capacity_mw'] * 1000 if pd.notna(row['capacity_mw']) else 5000,  # Rough estimate
                        'operator': row.get('operator', 'Unknown'),
                        'status': row['status_short'],
                        'geometry': buffer_geom,
                        'area_km2': buffer_geom.area / 1e6,
                        'source': 'REPD'
                    })
                
                demand_clusters = gpd.GeoDataFrame(demand_clusters_list, crs="EPSG:27700")
                logger.info(f"Created {len(demand_clusters)} H2 demand clusters from REPD production sites")
            
            # Storage sites = planned/potential hydrogen storage
            storage_mask = (
                (repd_gdf['storage_type'].notna()) |
                (repd_gdf['technology_type'].str.contains('storage', case=False, na=False))
            )
            
            if storage_mask.sum() > 0:
                storage_projects = repd_gdf[storage_mask].copy()
                
                storage_sites_list = []
                for idx, row in storage_projects.iterrows():
                    buffer_geom = row.geometry.buffer(2000)  # 2km buffer
                    
                    storage_sites_list.append({
                        'site_id': f"REPD_STORAGE_{row['ref_id']}",
                        'name': row['site_name'],
                        'storage_type': row.get('storage_type', 'Unknown'),
                        'capacity_level': 'medium',
                        'capacity_kt': row['capacity_mw'] * 10 if pd.notna(row['capacity_mw']) else 50,  # Estimate
                        'suitability_score': 75.0,
                        'development_status': row['status_short'].lower(),
                        'geometry': buffer_geom,
                        'area_km2': buffer_geom.area / 1e6,
                        'source': 'REPD'
                    })
                
                storage_sites = gpd.GeoDataFrame(storage_sites_list, crs="EPSG:27700")
                logger.info(f"Created {len(storage_sites)} H2 storage sites from REPD")
            
            # Save REPD data for reference
            repd_gdf.to_file(raw_dir / 'repd_hydrogen_projects.gpkg', driver='GPKG')
            logger.info(f"Saved REPD hydrogen projects to {raw_dir / 'repd_hydrogen_projects.gpkg'}")
    
    # Fetch LDES projects from REPD
    ldes_sites = None
    repd_ldes = fetch_repd_storage(cache_dir=cache_dir, storage_type='ldes')
    
    if repd_ldes is not None and len(repd_ldes) > 0:
        logger.info(f"✓ Fetched {len(repd_ldes)} LDES projects from REPD")
        
        # Convert to GeoDataFrame
        ldes_gdf = gpd.GeoDataFrame(
            repd_ldes,
            geometry=gpd.points_from_xy(repd_ldes['lon'], repd_ldes['lat']),
            crs="EPSG:4326"
        ).to_crs("EPSG:27700")
        
        # Create LDES sites from REPD projects
        ldes_sites_list = []
        for idx, row in ldes_gdf.iterrows():
            # Classify LDES type
            tech = str(row['technology_type']).lower()
            if 'pumped' in tech:
                ldes_type = 'Pumped_Hydro'
                description = 'Pumped storage hydroelectricity'
            elif 'compressed air' in tech:
                ldes_type = 'CAES'
                description = 'Compressed air energy storage'
            elif 'liquid air' in tech:
                ldes_type = 'LAES'
                description = 'Liquid air energy storage'
            elif 'flow' in tech:
                ldes_type = 'Flow_Battery'
                description = 'Flow battery (vanadium/zinc)'
            else:
                ldes_type = 'Other_LDES'
                description = str(row['technology_type'])
            
            # Create buffer geometry (1km radius)
            buffer_geom = row.geometry.buffer(1000)
            
            # Estimate duration (hours) from technology type
            if ldes_type == 'Pumped_Hydro':
                duration = np.random.choice([4, 8, 12])  # Typical pumped hydro
            elif ldes_type in ['CAES', 'LAES']:
                duration = np.random.choice([8, 12, 24])  # Long duration
            elif ldes_type == 'Flow_Battery':
                duration = np.random.choice([4, 8, 12])
            else:
                duration = 8
            
            # Convert MW to GWh (capacity * duration)
            capacity_gwh = (row['capacity_mw'] / 1000) * duration if pd.notna(row['capacity_mw']) else 0.5
            
            ldes_sites_list.append({
                'site_id': f"REPD_LDES_{row['ref_id']}",
                'name': row['site_name'],
                'ldes_type': ldes_type,
                'description': description,
                'capacity_gwh': round(capacity_gwh, 2),
                'duration_hours': duration,
                'suitability_score': 80.0 if row['status_short'] == 'Operational' else 60.0,
                'operator': row.get('operator', 'Unknown'),
                'status': row.get('status_short', 'Unknown'),
                'geometry': buffer_geom,
                'area_km2': buffer_geom.area / 1e6,
                'source': 'REPD'
            })
        
        ldes_sites = gpd.GeoDataFrame(ldes_sites_list, crs="EPSG:27700")
        logger.info(f"Created {len(ldes_sites)} LDES sites from REPD")
        
        # Save REPD LDES data
        ldes_gdf.to_file(raw_dir / 'repd_ldes_projects.gpkg', driver='GPKG')
        logger.info(f"Saved REPD LDES projects to {raw_dir / 'repd_ldes_projects.gpkg'}")
    
    # Create synthetic data for missing components
    if demand_clusters is None or len(demand_clusters) == 0:
        logger.info("Creating synthetic H2 demand clusters...")
        demand_clusters = create_synthetic_h2_demand_clusters()
        source = "synthetic_placeholder"
    else:
        source = "REPD_Hydrogen_Projects"
    
    if storage_sites is None or len(storage_sites) == 0:
        logger.info("Creating synthetic H2 storage sites...")
        storage_sites = create_synthetic_h2_storage_potential()
    
    # LDES - use REPD data if available, otherwise synthetic
    if ldes_sites is None or len(ldes_sites) == 0:
        logger.info("Creating synthetic LDES sites...")
        ldes_sites = create_synthetic_ldes_potential()
    
    # Save all components
    demand_clusters.to_file(raw_dir / 'h2_demand_clusters.gpkg', driver='GPKG')
    storage_sites.to_file(raw_dir / 'h2_storage_potential.gpkg', driver='GPKG')
    ldes_sites.to_file(raw_dir / 'ldes_sites.gpkg', driver='GPKG')
    
    h2_data = {
        'demand_clusters': demand_clusters,
        'storage_sites': storage_sites,
        'ldes_sites': ldes_sites
    }
    
    # Build notes
    notes_parts = []
    if repd_available:
        notes_parts.append(f"Real hydrogen data from REPD ({len(demand_clusters)} demand clusters from production sites)")
    else:
        notes_parts.append("Synthetic H2 demand clusters")
    
    notes_parts.append(f"{len(storage_sites)} storage sites")
    
    # Check if LDES is from REPD
    if ldes_sites is not None and len(ldes_sites) > 0 and 'source' in ldes_sites.columns and (ldes_sites['source'] == 'REPD').any():
        notes_parts.append(f"{len(ldes_sites)} LDES sites from REPD")
    else:
        notes_parts.append(f"{len(ldes_sites)} LDES sites (synthetic)")
    
    notes = " | ".join(notes_parts)
    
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
