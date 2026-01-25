"""
SSEP Transform Module
Data cleaning, CRS harmonisation, and standardisation
"""

import logging
from pathlib import Path
from typing import Optional, Tuple, List
import numpy as np

try:
    import geopandas as gpd
    import pandas as pd
    from shapely.validation import make_valid
    from shapely.geometry import box
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger, get_date_str
)


def get_spatial_config(config: Optional[dict] = None) -> dict:
    """Get spatial configuration, with defaults if not available."""
    if config is None:
        config = load_config()
    
    spatial = config.get('spatial', {})
    return {
        'gb_bbox_onshore': tuple(spatial.get('gb_bbox_onshore', [-200000, -50000, 700000, 1300000])),
        'gb_bbox_offshore': tuple(spatial.get('gb_bbox_offshore', [-200000, -50000, 900000, 1300000])),
        'offshore_buffer_m': spatial.get('offshore_buffer_m', 20000),
    }


def standardise_crs(gdf: 'gpd.GeoDataFrame', target_crs: str = "EPSG:27700") -> 'gpd.GeoDataFrame':
    """
    Standardise CRS to target (default British National Grid).
    
    Parameters
    ----------
    gdf : GeoDataFrame
        Input GeoDataFrame
    target_crs : str
        Target CRS (default EPSG:27700)
    
    Returns
    -------
    gdf : GeoDataFrame
        Transformed GeoDataFrame
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    if gdf.crs is None:
        logger.warning("No CRS defined, assuming EPSG:27700")
        gdf = gdf.set_crs(target_crs)
    elif gdf.crs.to_string() != target_crs:
        logger.info(f"Transforming from {gdf.crs} to {target_crs}")
        gdf = gdf.to_crs(target_crs)
    
    return gdf


def fix_invalid_geometries(gdf: 'gpd.GeoDataFrame') -> 'gpd.GeoDataFrame':
    """
    Fix invalid geometries using make_valid.
    
    Parameters
    ----------
    gdf : GeoDataFrame
        Input GeoDataFrame
    
    Returns
    -------
    gdf : GeoDataFrame
        GeoDataFrame with valid geometries
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    invalid_mask = ~gdf.geometry.is_valid
    n_invalid = invalid_mask.sum()
    
    if n_invalid > 0:
        logger.info(f"Fixing {n_invalid} invalid geometries")
        gdf = gdf.copy()
        gdf.loc[invalid_mask, 'geometry'] = gdf.loc[invalid_mask, 'geometry'].apply(make_valid)
    
    return gdf


def clip_to_extent(
    gdf: 'gpd.GeoDataFrame',
    bbox: Tuple[float, float, float, float],
    keep_partial: bool = True
) -> 'gpd.GeoDataFrame':
    """
    Clip GeoDataFrame to bounding box extent.
    
    Parameters
    ----------
    gdf : GeoDataFrame
        Input GeoDataFrame
    bbox : tuple
        Bounding box (minx, miny, maxx, maxy)
    keep_partial : bool
        If True, clip geometries at boundary; if False, keep only fully contained
    
    Returns
    -------
    gdf : GeoDataFrame
        Clipped GeoDataFrame
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    clip_box = box(*bbox)
    
    if keep_partial:
        # Clip to boundary
        gdf = gdf.copy()
        gdf['geometry'] = gdf.geometry.intersection(clip_box)
        # Remove empty geometries
        gdf = gdf[~gdf.geometry.is_empty]
    else:
        # Keep only fully contained
        gdf = gdf[gdf.geometry.within(clip_box)]
    
    logger.info(f"Clipped to extent, {len(gdf)} features remaining")
    return gdf


def standardise_columns(
    gdf: 'gpd.GeoDataFrame',
    id_col: str = 'zone_id',
    name_col: str = 'zone_name'
) -> 'gpd.GeoDataFrame':
    """
    Standardise column names for consistency.
    
    Parameters
    ----------
    gdf : GeoDataFrame
        Input GeoDataFrame
    id_col : str
        Name for ID column
    name_col : str
        Name for name column
    
    Returns
    -------
    gdf : GeoDataFrame
        GeoDataFrame with standardised columns
    """
    gdf = gdf.copy()
    
    # Map common column name variations
    id_variants = ['id', 'ID', 'code', 'CODE', 'LAD23CD', 'lad_code', 'zone_code']
    name_variants = ['name', 'NAME', 'LAD23NM', 'lad_name', 'zone_name']
    
    # Find and rename ID column
    if id_col not in gdf.columns:
        for variant in id_variants:
            if variant in gdf.columns:
                gdf = gdf.rename(columns={variant: id_col})
                break
        else:
            # Generate if not found
            gdf[id_col] = [f"ZONE_{i:04d}" for i in range(len(gdf))]
    
    # Find and rename name column
    if name_col not in gdf.columns:
        for variant in name_variants:
            if variant in gdf.columns:
                gdf = gdf.rename(columns={variant: name_col})
                break
        else:
            gdf[name_col] = gdf[id_col]
    
    return gdf


def separate_onshore_offshore(
    gdf: 'gpd.GeoDataFrame',
    coastline: Optional['gpd.GeoDataFrame'] = None,
    config: Optional[dict] = None
) -> Tuple['gpd.GeoDataFrame', 'gpd.GeoDataFrame']:
    """
    Separate features into onshore and offshore.
    
    Uses a simplified approach if no coastline provided.
    """
    if not HAS_GEO:
        raise ImportError("geopandas required")
    
    spatial_config = get_spatial_config(config)
    
    if 'is_offshore' in gdf.columns:
        onshore = gdf[~gdf['is_offshore']].copy()
        offshore = gdf[gdf['is_offshore']].copy()
    else:
        # Simplified: use x-coordinate threshold
        minx, miny, maxx, maxy = spatial_config['gb_bbox_onshore']
        offshore_buffer = spatial_config['offshore_buffer_m']
        
        centroids = gdf.geometry.centroid
        offshore_mask = centroids.x > maxx - offshore_buffer
        
        onshore = gdf[~offshore_mask].copy()
        offshore = gdf[offshore_mask].copy()
        
        onshore['is_offshore'] = False
        offshore['is_offshore'] = True
    
    logger.info(f"Separated into {len(onshore)} onshore and {len(offshore)} offshore features")
    return onshore, offshore


def clean_zones(
    gdf: 'gpd.GeoDataFrame',
    config: Optional[dict] = None
) -> 'gpd.GeoDataFrame':
    """
    Full cleaning pipeline for zones.
    
    Parameters
    ----------
    gdf : GeoDataFrame
        Raw zones GeoDataFrame
    config : dict, optional
        Configuration dictionary
    
    Returns
    -------
    gdf : GeoDataFrame
        Cleaned zones GeoDataFrame
    """
    if config is None:
        config = load_config()
    
    target_crs = config['general']['default_crs_onshore']
    spatial_config = get_spatial_config(config)
    
    # 1. Standardise CRS
    gdf = standardise_crs(gdf, target_crs)
    
    # 2. Fix invalid geometries
    gdf = fix_invalid_geometries(gdf)
    
    # 3. Standardise columns
    gdf = standardise_columns(gdf)
    
    # 4. Calculate area
    if 'area_km2' not in gdf.columns:
        gdf['area_km2'] = gdf.geometry.area / 1e6
    
    # 5. Add offshore flag
    if 'is_offshore' not in gdf.columns:
        minx, miny, maxx, maxy = spatial_config['gb_bbox_onshore']
        offshore_buffer = spatial_config['offshore_buffer_m']
        centroids = gdf.geometry.centroid
        gdf['is_offshore'] = centroids.x > maxx - offshore_buffer
    
    logger.info(f"Cleaned {len(gdf)} zones")
    return gdf


def clean_constraints(
    gdf: 'gpd.GeoDataFrame',
    config: Optional[dict] = None
) -> 'gpd.GeoDataFrame':
    """
    Full cleaning pipeline for constraints.
    """
    if config is None:
        config = load_config()
    
    target_crs = config['general']['default_crs_onshore']
    spatial_config = get_spatial_config(config)
    
    # 1. Standardise CRS
    gdf = standardise_crs(gdf, target_crs)
    
    # 2. Fix invalid geometries
    gdf = fix_invalid_geometries(gdf)
    
    # 3. Clip to extent
    gdf = clip_to_extent(gdf, spatial_config['gb_bbox_offshore'])
    
    # 4. Ensure required columns
    if 'constraint_id' not in gdf.columns:
        gdf['constraint_id'] = [f"CONST_{i:04d}" for i in range(len(gdf))]
    
    if 'is_hard_exclusion' not in gdf.columns:
        hard_types = config.get('exclusions', {}).get('hard', [])
        gdf['is_hard_exclusion'] = gdf.get('type', pd.Series(['unknown']*len(gdf))).isin(hard_types)
    
    logger.info(f"Cleaned {len(gdf)} constraints")
    return gdf


def transform_all(config: Optional[dict] = None) -> dict:
    """
    Run full transformation pipeline on all raw data.
    
    Returns
    -------
    outputs : dict
        Dictionary of cleaned datasets
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = project_root / config['paths']['data_raw']
    interim_dir = ensure_dir(project_root / config['paths']['data_interim'])
    
    outputs = {}
    
    # Find most recent raw data directories
    def get_latest_dir(source_name):
        source_dir = raw_dir / source_name
        if source_dir.exists():
            subdirs = [d for d in source_dir.iterdir() if d.is_dir()]
            if subdirs:
                return max(subdirs, key=lambda x: x.name)
        return None
    
    # Transform zones
    zones_dir = get_latest_dir('zones')
    if zones_dir:
        zones_file = zones_dir / 'zones.gpkg'
        if zones_file.exists():
            zones = gpd.read_file(zones_file)
            zones_clean = clean_zones(zones, config)
            zones_clean.to_parquet(interim_dir / 'zones_clean.parquet')
            zones_clean.to_file(interim_dir / 'zones_clean.gpkg', driver='GPKG')
            outputs['zones'] = zones_clean
            logger.info(f"Transformed zones saved to {interim_dir}")
    
    # Transform constraints
    constraints_dir = get_latest_dir('constraints')
    if constraints_dir:
        constraints_file = constraints_dir / 'constraints.gpkg'
        if constraints_file.exists():
            constraints = gpd.read_file(constraints_file)
            constraints_clean = clean_constraints(constraints, config)
            constraints_clean.to_file(interim_dir / 'constraints_clean.gpkg', driver='GPKG')
            outputs['constraints'] = constraints_clean
            logger.info(f"Transformed constraints saved to {interim_dir}")
    
    # Transform assets
    assets_dir = get_latest_dir('assets')
    if assets_dir:
        assets_file = assets_dir / 'assets.gpkg'
        if assets_file.exists():
            assets = gpd.read_file(assets_file)
            assets = standardise_crs(assets, config['general']['default_crs_onshore'])
            assets = fix_invalid_geometries(assets)
            assets.to_parquet(interim_dir / 'assets_clean.parquet')
            outputs['assets'] = assets
            logger.info(f"Transformed assets saved to {interim_dir}")
    
    # Copy resources (already in correct format)
    resources_dir = get_latest_dir('resources')
    if resources_dir:
        resources_out = ensure_dir(interim_dir / 'resources')
        import shutil
        for f in resources_dir.glob('*'):
            if f.is_file():
                shutil.copy(f, resources_out / f.name)
        outputs['resources_dir'] = resources_out
        logger.info(f"Copied resources to {resources_out}")
    
    return outputs


if __name__ == '__main__':
    outputs = transform_all()
    print(f"\nTransformed datasets:")
    for name, data in outputs.items():
        if hasattr(data, '__len__'):
            print(f"  {name}: {len(data)} records")
        else:
            print(f"  {name}: {data}")
