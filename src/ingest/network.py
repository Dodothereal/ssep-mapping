"""
SSEP Network Ingestion Module
Ingests grid infrastructure data (substations, transmission lines)
"""

import logging
from pathlib import Path
from typing import Optional, Tuple
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point, LineString
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)
from .data_sources import (
    fetch_network_data,
    fetch_ukpn_grid_primary_sites,
    fetch_ukpn_gsp_boundaries
)

# GB bounding box
GB_BBOX = (-200000, -50000, 700000, 1300000)


def create_synthetic_substations(
    n_substations: int = 100,
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic transmission substation locations.
    
    Substations are clustered near demand centers (simulated).
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    # Create cluster centers (major load areas)
    n_clusters = 15
    cluster_centers = np.column_stack([
        np.random.uniform(minx + 100000, maxx - 100000, n_clusters),
        np.random.uniform(miny + 100000, maxy - 100000, n_clusters)
    ])
    
    substations = []
    for i in range(n_substations):
        # Pick a cluster
        cluster_idx = np.random.randint(0, n_clusters)
        cx, cy = cluster_centers[cluster_idx]
        
        # Add offset from cluster center
        x = cx + np.random.normal(0, 50000)
        y = cy + np.random.normal(0, 50000)
        
        # Keep within bounds
        x = np.clip(x, minx + 10000, maxx - 10000)
        y = np.clip(y, miny + 10000, maxy - 10000)
        
        # Assign voltage level
        voltage_probs = [0.1, 0.3, 0.6]  # 400kV, 275kV, 132kV
        voltage = np.random.choice([400, 275, 132], p=voltage_probs)
        
        # Capacity based on voltage
        base_capacity = {400: 2000, 275: 1000, 132: 500}
        capacity = base_capacity[voltage] * np.random.uniform(0.5, 1.5)
        
        substations.append({
            'substation_id': f"SUB_{i:04d}",
            'name': f"Substation {i}",
            'voltage_kv': voltage,
            'capacity_mva': round(capacity, 0),
            'geometry': Point(x, y)
        })
    
    gdf = gpd.GeoDataFrame(substations, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic substations")
    
    return gdf


def create_synthetic_grid_lines(
    substations: 'gpd.GeoDataFrame',
    seed: int = 42
) -> 'gpd.GeoDataFrame':
    """
    Create synthetic transmission lines connecting substations.
    
    Uses a simplified spanning tree approach.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    np.random.seed(seed)
    
    # Get substation coordinates
    coords = np.array([(p.x, p.y) for p in substations.geometry])
    n = len(coords)
    
    # Create a simple network: connect each substation to nearest neighbors
    lines = []
    line_id = 0
    
    for i in range(n):
        # Calculate distances to all other substations
        distances = np.sqrt(np.sum((coords - coords[i])**2, axis=1))
        distances[i] = np.inf  # Exclude self
        
        # Connect to 1-3 nearest neighbors
        n_connections = np.random.randint(1, 4)
        nearest_indices = np.argsort(distances)[:n_connections]
        
        for j in nearest_indices:
            # Avoid duplicate lines
            if i < j:
                line = LineString([coords[i], coords[j]])
                
                # Voltage is minimum of the two substations
                voltage = min(
                    substations.iloc[i]['voltage_kv'],
                    substations.iloc[j]['voltage_kv']
                )
                
                lines.append({
                    'line_id': f"LINE_{line_id:04d}",
                    'from_substation': substations.iloc[i]['substation_id'],
                    'to_substation': substations.iloc[j]['substation_id'],
                    'voltage_kv': voltage,
                    'length_km': line.length / 1000,
                    'geometry': line
                })
                line_id += 1
    
    gdf = gpd.GeoDataFrame(lines, crs="EPSG:27700")
    logger.info(f"Created {len(gdf)} synthetic transmission lines")
    
    return gdf


def create_grid_access_index(
    zones: 'gpd.GeoDataFrame',
    substations: 'gpd.GeoDataFrame'
) -> 'pd.DataFrame':
    """
    Calculate grid access index for each zone.
    
    Based on distance to nearest substations weighted by capacity.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    # Get zone centroids
    zone_centroids = zones.geometry.centroid
    
    results = []
    for idx, zone in zones.iterrows():
        centroid = zone_centroids.iloc[idx]
        zone_id = zone['zone_id']
        
        # Calculate distance to all substations
        distances = substations.geometry.distance(centroid) / 1000  # km
        
        # Find nearest substations
        nearest_idx = distances.idxmin()
        nearest_dist = distances.min()
        
        # Capacity-weighted access index
        # Higher capacity and closer distance = higher index
        weights = substations['capacity_mva'] / (distances + 1)**2
        weighted_access = weights.sum() / 1e6  # Normalize
        
        # Count substations within 50km
        nearby_count = (distances < 50).sum()
        
        results.append({
            'zone_id': zone_id,
            'nearest_substation_km': round(nearest_dist, 2),
            'nearest_substation_id': substations.loc[nearest_idx, 'substation_id'],
            'nearest_substation_capacity_mva': substations.loc[nearest_idx, 'capacity_mva'],
            'substations_within_50km': nearby_count,
            'grid_access_index': round(weighted_access, 4)
        })
    
    df = pd.DataFrame(results)
    logger.info(f"Calculated grid access index for {len(df)} zones")
    
    return df


def ingest_network(
    config: Optional[dict] = None,
    use_synthetic: bool = False,
    zones: Optional['gpd.GeoDataFrame'] = None,
    ukpn_api_key: Optional[str] = None
) -> Tuple[dict, DatasetInfo]:
    """
    Ingest network infrastructure data.
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        Force synthetic data even if real data available
    zones : GeoDataFrame, optional
        Zone boundaries for calculating grid access metrics
    ukpn_api_key : str, optional
        UK Power Networks API key for accessing real data
    
    Returns
    -------
    network_data : dict
        Dictionary containing substations, lines, and grid access
    info : DatasetInfo
        Metadata
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'network' / get_date_str())
    cache_dir = ensure_dir(project_root / 'data' / 'cache')
    
    substations = None
    gsp_boundaries = None
    source = "synthetic_placeholder"
    notes = "Synthetic substations and transmission lines"
    
    # Try to fetch real UKPN data if API key provided and not forcing synthetic
    if not use_synthetic and ukpn_api_key:
        logger.info("Fetching UK Power Networks infrastructure data...")
        
        # Fetch Grid & Primary Substations
        ukpn_substations = fetch_ukpn_grid_primary_sites(ukpn_api_key, cache_dir)
        
        if ukpn_substations is not None:
            logger.info(f"Successfully fetched {len(ukpn_substations)} UKPN substations")
            substations = ukpn_substations
            source = "UKPN_Open_Data"
            notes = f"Real UK Power Networks data: {len(substations)} substations (London, SE, East England)"
            
            # Also fetch GSP boundaries if available
            gsp_boundaries = fetch_ukpn_gsp_boundaries(ukpn_api_key, cache_dir)
            if gsp_boundaries is not None:
                logger.info(f"Fetched {len(gsp_boundaries)} UKPN GSP boundaries")
        else:
            logger.warning("Failed to fetch UKPN data, falling back to synthetic")
    
    elif not use_synthetic and not ukpn_api_key:
        logger.info("UKPN API key not provided, trying generic network data sources...")
        substations = fetch_network_data(cache_dir, data_type='substations')
        
        if substations is not None:
            logger.info(f"Fetched {len(substations)} substations from generic source")
            source = "Generic_Network_Data"
            notes = "Generic network data (non-UKPN source)"
    
    # Handle case where no real data obtained
    if substations is None:
        if use_synthetic:
            logger.warning("Synthetic mode enabled - creating placeholder network data")
            substations = create_synthetic_substations(n_substations=100)
            source = "synthetic_placeholder"
            notes = "Synthetic data for testing (provide UKPN API key for real data)"
        else:
            raise RuntimeError(
                "Failed to fetch network data. UKPN API key required for real data.\n"
                "Provide with: --ukpn-api-key YOUR_KEY\n"
                "Or set use_synthetic=True for testing with placeholder data."
            )
    
    # Create transmission lines (always synthetic for now)
    lines = create_synthetic_grid_lines(substations)
    
    # Save substations and lines
    substations.to_file(raw_dir / 'substations.gpkg', driver='GPKG')
    lines.to_file(raw_dir / 'transmission_lines.gpkg', driver='GPKG')
    
    # Save GSP boundaries if available
    if gsp_boundaries is not None:
        gsp_boundaries.to_file(raw_dir / 'gsp_boundaries.gpkg', driver='GPKG')
    
    # Calculate grid access if zones provided
    grid_access = None
    if zones is not None:
        grid_access = create_grid_access_index(zones, substations)
        grid_access.to_parquet(raw_dir / 'grid_access.parquet', index=False)
    
    network_data = {
        'substations': substations,
        'lines': lines,
        'grid_access': grid_access,
        'gsp_boundaries': gsp_boundaries
    }
    
    info = DatasetInfo(
        name='network',
        source=source,
        dtype='vector',
        row_count=len(substations),
        crs='EPSG:27700',
        notes=notes
    )
    
    return network_data, info


if __name__ == '__main__':
    from .zones import ingest_zones
    
    zones, _ = ingest_zones(use_synthetic=True, n_zones=30)
    network, info = ingest_network(use_synthetic=True, zones=zones)
    
    print(info)
    print(f"\nSubstations: {len(network['substations'])}")
    print(f"Lines: {len(network['lines'])}")
    print(f"\nGrid access sample:")
    print(network['grid_access'].head())
