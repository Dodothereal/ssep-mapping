"""
SSEP Feature Store Module
Creates zone-level features for all input datasets
"""

import logging
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import numpy as np
import json

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import box
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

try:
    import rasterio
    from rasterio.mask import mask as rasterio_mask
    HAS_RASTERIO = True
except ImportError:
    HAS_RASTERIO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger, get_date_str
)


def zonal_stats_from_raster(
    zones: 'gpd.GeoDataFrame',
    raster_path: Path,
    stats: List[str] = ['mean', 'min', 'max', 'std', 'p90']
) -> pd.DataFrame:
    """
    Calculate zonal statistics from a raster for each zone.
    
    Parameters
    ----------
    zones : GeoDataFrame
        Zone polygons
    raster_path : Path
        Path to raster file
    stats : list
        Statistics to calculate
    
    Returns
    -------
    df : DataFrame
        Zonal statistics for each zone
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    results = []
    
    # Check if raster exists
    if raster_path.suffix == '.tif' and raster_path.exists():
        if not HAS_RASTERIO:
            logger.warning("rasterio not available, using synthetic stats")
            return zonal_stats_synthetic(zones, stats)
        
        try:
            with rasterio.open(raster_path) as src:
                # Ensure zones are in same CRS as raster
                zones_reproj = zones.to_crs(src.crs)
                
                for idx, zone in zones_reproj.iterrows():
                    zone_id = zones.iloc[idx]['zone_id']
                    
                    try:
                        # Mask raster to zone
                        out_image, out_transform = rasterio_mask(
                            src, [zone.geometry], crop=True, nodata=-9999
                        )
                        data = out_image[0]
                        data = data[data != -9999]  # Remove nodata
                        
                        if len(data) > 0:
                            result = {'zone_id': zone_id}
                            if 'mean' in stats:
                                result['mean'] = float(np.mean(data))
                            if 'min' in stats:
                                result['min'] = float(np.min(data))
                            if 'max' in stats:
                                result['max'] = float(np.max(data))
                            if 'std' in stats:
                                result['std'] = float(np.std(data))
                            if 'p90' in stats:
                                result['p90'] = float(np.percentile(data, 90))
                            results.append(result)
                        else:
                            # No data in zone
                            result = {'zone_id': zone_id}
                            for stat in stats:
                                result[stat] = np.nan
                            results.append(result)
                    except Exception as e:
                        logger.warning(f"Error processing zone {zone_id}: {e}")
                        result = {'zone_id': zone_id}
                        for stat in stats:
                            result[stat] = np.nan
                        results.append(result)
        except Exception as e:
            logger.error(f"Error reading raster {raster_path}: {e}")
            return zonal_stats_synthetic(zones, stats)
    else:
        # Try numpy array fallback
        npy_path = raster_path.with_suffix('.npy')
        json_path = raster_path.with_suffix('.json')
        
        if npy_path.exists() and json_path.exists():
            return zonal_stats_from_array(zones, npy_path, json_path, stats)
        else:
            return zonal_stats_synthetic(zones, stats)
    
    return pd.DataFrame(results)


def zonal_stats_from_array(
    zones: 'gpd.GeoDataFrame',
    array_path: Path,
    meta_path: Path,
    stats: List[str]
) -> pd.DataFrame:
    """Calculate zonal stats from numpy array with metadata."""
    data = np.load(array_path)
    with open(meta_path, 'r') as f:
        meta = json.load(f)
    
    bounds = meta['bounds']
    resolution = meta['resolution']
    
    minx, miny, maxx, maxy = bounds
    height, width = data.shape
    
    results = []
    for idx, zone in zones.iterrows():
        zone_id = zone['zone_id']
        
        # Get zone bounds
        zminx, zminy, zmaxx, zmaxy = zone.geometry.bounds
        
        # Convert to array indices
        col_start = max(0, int((zminx - minx) / resolution))
        col_end = min(width, int((zmaxx - minx) / resolution))
        row_start = max(0, int((maxy - zmaxy) / resolution))
        row_end = min(height, int((maxy - zminy) / resolution))
        
        # Extract zone data
        zone_data = data[row_start:row_end, col_start:col_end]
        zone_data = zone_data[~np.isnan(zone_data)]
        
        result = {'zone_id': zone_id}
        if len(zone_data) > 0:
            if 'mean' in stats:
                result['mean'] = float(np.mean(zone_data))
            if 'min' in stats:
                result['min'] = float(np.min(zone_data))
            if 'max' in stats:
                result['max'] = float(np.max(zone_data))
            if 'std' in stats:
                result['std'] = float(np.std(zone_data))
            if 'p90' in stats:
                result['p90'] = float(np.percentile(zone_data, 90))
        else:
            for stat in stats:
                result[stat] = np.nan
        
        results.append(result)
    
    return pd.DataFrame(results)


def zonal_stats_synthetic(
    zones: 'gpd.GeoDataFrame',
    stats: List[str],
    base_value: float = 7.5,
    variation: float = 1.5,
    config: Optional[dict] = None
) -> pd.DataFrame:
    """Generate synthetic zonal statistics when raster unavailable."""
    np.random.seed(42)
    
    # Get spatial bounds from config
    if config is None:
        config = load_config()
    spatial = config.get('spatial', {})
    bbox = spatial.get('gb_bbox_onshore', [-200000, -50000, 700000, 1300000])
    miny, maxy = bbox[1], bbox[3]
    
    results = []
    for idx, zone in zones.iterrows():
        zone_id = zone['zone_id']
        
        # Generate synthetic values with spatial variation
        centroid = zone.geometry.centroid
        lat_factor = (centroid.y - miny) / (maxy - miny)  # 0 to 1
        
        mean_val = base_value + variation * lat_factor + np.random.normal(0, 0.3)
        
        result = {'zone_id': zone_id}
        if 'mean' in stats:
            result['mean'] = round(mean_val, 2)
        if 'min' in stats:
            result['min'] = round(mean_val - 1.5, 2)
        if 'max' in stats:
            result['max'] = round(mean_val + 1.5, 2)
        if 'std' in stats:
            result['std'] = round(np.random.uniform(0.5, 1.5), 2)
        if 'p90' in stats:
            result['p90'] = round(mean_val + 0.8, 2)
        
        results.append(result)
    
    return pd.DataFrame(results)


def calculate_constraint_coverage(
    zones: 'gpd.GeoDataFrame',
    constraints: 'gpd.GeoDataFrame'
) -> pd.DataFrame:
    """
    Calculate constraint coverage for each zone.
    
    Returns percentage of zone area under different constraint types.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    # Get unique constraint types
    constraint_types = constraints['type'].unique() if 'type' in constraints.columns else ['all']
    
    results = []
    for idx, zone in zones.iterrows():
        zone_id = zone['zone_id']
        zone_area = zone['area_km2'] if 'area_km2' in zone.index else zone.geometry.area / 1e6
        
        result = {'zone_id': zone_id}
        
        # Total constraint coverage
        overlapping = constraints[constraints.geometry.intersects(zone.geometry)]
        if len(overlapping) > 0:
            intersection_area = overlapping.geometry.intersection(zone.geometry).area.sum() / 1e6
            result['pct_constrained'] = min(100, round(100 * intersection_area / zone_area, 2))
            
            # Hard exclusion coverage
            hard_exclusions = overlapping[overlapping.get('is_hard_exclusion', False)]
            if len(hard_exclusions) > 0:
                hard_area = hard_exclusions.geometry.intersection(zone.geometry).area.sum() / 1e6
                result['pct_hard_exclusion'] = min(100, round(100 * hard_area / zone_area, 2))
            else:
                result['pct_hard_exclusion'] = 0.0
        else:
            result['pct_constrained'] = 0.0
            result['pct_hard_exclusion'] = 0.0
        
        results.append(result)
    
    return pd.DataFrame(results)


def calculate_network_features(
    zones: 'gpd.GeoDataFrame',
    substations: 'gpd.GeoDataFrame'
) -> pd.DataFrame:
    """
    Calculate network proximity features for each zone.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    results = []
    zone_centroids = zones.geometry.centroid
    
    for idx, zone in zones.iterrows():
        zone_id = zone['zone_id']
        centroid = zone_centroids.iloc[idx]
        
        # Distance to all substations
        distances = substations.geometry.distance(centroid) / 1000  # km
        
        # Nearest substation
        nearest_idx = distances.idxmin()
        nearest_dist = distances.min()
        
        # Capacity-weighted access
        weights = substations['capacity_mva'] / (distances + 1)**2
        weighted_access = weights.sum() / 1e6
        
        # Density metrics
        subs_10km = (distances <= 10).sum()
        subs_25km = (distances <= 25).sum()
        subs_50km = (distances <= 50).sum()
        
        results.append({
            'zone_id': zone_id,
            'dist_to_nearest_substation_km': round(nearest_dist, 2),
            'nearest_substation_capacity_mva': substations.loc[nearest_idx, 'capacity_mva'],
            'substations_within_10km': subs_10km,
            'substations_within_25km': subs_25km,
            'substations_within_50km': subs_50km,
            'grid_access_index': round(weighted_access, 4)
        })
    
    return pd.DataFrame(results)


def calculate_demand_features(
    zones: 'gpd.GeoDataFrame',
    demand: pd.DataFrame,
    config: Optional[dict] = None
) -> pd.DataFrame:
    """
    Calculate demand features for each zone.
    """
    if config is None:
        config = load_config()
    
    years = config['general']['milestone_years']
    
    # Filter to baseline scenario
    baseline = demand[demand['scenario'] == 'baseline'].copy()
    
    # Pivot to wide format (handle both demand_gwh and demand_GWh column names)
    demand_col = 'demand_GWh' if 'demand_GWh' in baseline.columns else 'demand_gwh'
    pivot = baseline.pivot(index='zone_id', columns='year', values=demand_col)
    pivot.columns = [f'demand_gwh_{y}' for y in pivot.columns]
    pivot = pivot.reset_index()
    
    # Merge with zones to ensure all zones have values
    result = zones[['zone_id']].merge(pivot, on='zone_id', how='left')
    
    # Fill missing with zone-based estimates
    for col in result.columns:
        if col.startswith('demand_gwh'):
            result[col] = result[col].fillna(result[col].median())
    
    return result


def build_feature_store(
    config: Optional[dict] = None,
    zones: Optional['gpd.GeoDataFrame'] = None,
    constraints: Optional['gpd.GeoDataFrame'] = None,
    substations: Optional['gpd.GeoDataFrame'] = None,
    demand: Optional[pd.DataFrame] = None,
    wind_raster: Optional[Path] = None,
    solar_raster: Optional[Path] = None
) -> pd.DataFrame:
    """
    Build complete feature store with all zone-level features.
    
    Parameters
    ----------
    config : dict, optional
        Configuration
    zones : GeoDataFrame, optional
        Zone polygons
    constraints : GeoDataFrame, optional
        Constraint polygons
    substations : GeoDataFrame, optional
        Substation points
    demand : DataFrame, optional
        Demand data
    wind_raster : Path, optional
        Path to wind resource raster
    solar_raster : Path, optional
        Path to solar resource raster
    
    Returns
    -------
    feature_store : DataFrame
        Complete feature store
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    interim_dir = project_root / config['paths']['data_interim']
    
    # Load data if not provided
    if zones is None:
        zones_path = interim_dir / 'zones_clean.gpkg'
        if zones_path.exists():
            zones = gpd.read_file(zones_path)
        else:
            raise FileNotFoundError("zones_clean.gpkg not found")
    
    # Start with base zone features
    feature_store = zones[['zone_id', 'zone_name', 'area_km2', 'is_offshore']].copy()
    
    # Add geometry centroid coordinates
    centroids = zones.geometry.centroid
    feature_store['centroid_x'] = centroids.x
    feature_store['centroid_y'] = centroids.y
    
    logger.info(f"Building feature store for {len(feature_store)} zones")
    
    # 1. Wind resource features
    if wind_raster is None:
        wind_raster = interim_dir / 'resources' / 'wind_speed_100m.tif'
    
    logger.info("Calculating wind resource features...")
    wind_stats = zonal_stats_from_raster(zones, wind_raster, ['mean', 'p90', 'std'])
    wind_stats = wind_stats.rename(columns={
        'mean': 'wind_mean_ms',
        'p90': 'wind_p90_ms',
        'std': 'wind_std_ms'
    })
    feature_store = feature_store.merge(wind_stats, on='zone_id', how='left')
    
    # 2. Solar resource features
    if solar_raster is None:
        solar_raster = interim_dir / 'resources' / 'solar_ghi.tif'
    
    logger.info("Calculating solar resource features...")
    solar_stats = zonal_stats_from_raster(zones, solar_raster, ['mean', 'p90'])
    solar_stats = solar_stats.rename(columns={
        'mean': 'solar_mean_kwh_m2',
        'p90': 'solar_p90_kwh_m2'
    })
    feature_store = feature_store.merge(solar_stats, on='zone_id', how='left')
    
    # 3. Constraint features
    if constraints is None:
        constraints_path = interim_dir / 'constraints_clean.gpkg'
        if constraints_path.exists():
            constraints = gpd.read_file(constraints_path)
    
    if constraints is not None:
        logger.info("Calculating constraint features...")
        constraint_features = calculate_constraint_coverage(zones, constraints)
        feature_store = feature_store.merge(constraint_features, on='zone_id', how='left')
    else:
        feature_store['pct_constrained'] = 0.0
        feature_store['pct_hard_exclusion'] = 0.0
    
    # 4. Network features
    if substations is None:
        network_dir = list((project_root / config['paths']['data_raw'] / 'network').glob('*'))
        if network_dir:
            sub_path = max(network_dir) / 'substations.gpkg'
            if sub_path.exists():
                substations = gpd.read_file(sub_path)
    
    if substations is not None:
        logger.info("Calculating network features...")
        network_features = calculate_network_features(zones, substations)
        feature_store = feature_store.merge(network_features, on='zone_id', how='left')
    else:
        # Synthetic network features
        feature_store['dist_to_nearest_substation_km'] = np.random.uniform(5, 50, len(feature_store))
        feature_store['grid_access_index'] = np.random.uniform(0.1, 1.0, len(feature_store))
    
    # 5. Demand features
    if demand is None:
        demand_dir = list((project_root / config['paths']['data_raw'] / 'demand').glob('*'))
        if demand_dir:
            demand_path = max(demand_dir) / 'demand.parquet'
            if demand_path.exists():
                demand = pd.read_parquet(demand_path)
    
    if demand is not None:
        logger.info("Calculating demand features...")
        demand_features = calculate_demand_features(zones, demand, config)
        feature_store = feature_store.merge(demand_features, on='zone_id', how='left')
    
    # Fill any remaining NaN values
    numeric_cols = feature_store.select_dtypes(include=[np.number]).columns
    for col in numeric_cols:
        if feature_store[col].isna().any():
            feature_store[col] = feature_store[col].fillna(feature_store[col].median())
    
    logger.info(f"Feature store complete: {len(feature_store)} zones, {len(feature_store.columns)} features")
    
    return feature_store


def save_feature_store(
    feature_store: pd.DataFrame,
    config: Optional[dict] = None
) -> None:
    """Save feature store to outputs directory."""
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    output_dir = ensure_dir(project_root / config['paths']['feature_store'])
    processed_dir = ensure_dir(project_root / config['paths']['data_processed'])
    
    # Save to both locations
    feature_store.to_parquet(processed_dir / 'feature_store.parquet', index=False)
    feature_store.to_parquet(output_dir / 'feature_store.parquet', index=False)
    feature_store.to_csv(output_dir / 'feature_store.csv', index=False)
    
    logger.info(f"Feature store saved to {output_dir}")


def create_feature_dictionary(
    feature_store: pd.DataFrame,
    config: Optional[dict] = None
) -> str:
    """Create markdown documentation of feature store."""
    
    doc = """# SSEP Feature Store Dictionary

## Overview

This document describes all features in the zone-level feature store.

## Feature Families

### General Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| zone_id | str | - | Unique zone identifier |
| zone_name | str | - | Human-readable zone name |
| area_km2 | float | km² | Zone area |
| is_offshore | bool | - | True if offshore zone |
| centroid_x | float | m | Zone centroid X coordinate (EPSG:27700) |
| centroid_y | float | m | Zone centroid Y coordinate (EPSG:27700) |

### Resource Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| wind_mean_ms | float | m/s | Mean wind speed at 100m hub height |
| wind_p90_ms | float | m/s | 90th percentile wind speed |
| wind_std_ms | float | m/s | Standard deviation of wind speed |
| solar_mean_kwh_m2 | float | kWh/m²/year | Mean global horizontal irradiance |
| solar_p90_kwh_m2 | float | kWh/m²/year | 90th percentile GHI |

### Constraint Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| pct_constrained | float | % | Percentage of zone area under any constraint |
| pct_hard_exclusion | float | % | Percentage under hard exclusion (no build) |

### Network Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| dist_to_nearest_substation_km | float | km | Distance to nearest transmission substation |
| nearest_substation_capacity_mva | float | MVA | Capacity of nearest substation |
| substations_within_10km | int | - | Count of substations within 10km |
| substations_within_25km | int | - | Count of substations within 25km |
| substations_within_50km | int | - | Count of substations within 50km |
| grid_access_index | float | - | Capacity-weighted grid accessibility score |

### Demand Features

| Feature | Type | Units | Description |
|---------|------|-------|-------------|
| demand_gwh_2024 | float | GWh | Baseline electricity demand |
| demand_gwh_2030 | float | GWh | Projected demand 2030 |
| demand_gwh_2035 | float | GWh | Projected demand 2035 |
| demand_gwh_2040 | float | GWh | Projected demand 2040 |
| demand_gwh_2050 | float | GWh | Projected demand 2050 |

## Data Sources

Features are derived from the following sources:
- Zones: UK Local Authority Districts (synthetic placeholder)
- Wind: Global Wind Atlas (synthetic placeholder)
- Solar: PVGIS (synthetic placeholder)
- Constraints: Natural England protected areas (synthetic placeholder)
- Network: National Grid ESO substations (synthetic placeholder)
- Demand: BEIS subnational statistics (synthetic placeholder)

## Notes

- All spatial data uses EPSG:27700 (British National Grid)
- Placeholder data is used where real data is unavailable
- See data_catalog.csv for full provenance information
"""
    
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    output_dir = ensure_dir(project_root / config['paths']['feature_store'])
    
    with open(output_dir / 'feature_dictionary.md', 'w') as f:
        f.write(doc)
    
    logger.info(f"Feature dictionary saved to {output_dir / 'feature_dictionary.md'}")
    
    return doc


if __name__ == '__main__':
    feature_store = build_feature_store()
    save_feature_store(feature_store)
    create_feature_dictionary(feature_store)
    print(feature_store.head())
