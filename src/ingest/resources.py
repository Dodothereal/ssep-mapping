"""
SSEP Resource Ingestion Module
Ingests wind and solar resource rasters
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

try:
    import rasterio
    from rasterio.transform import from_bounds
    HAS_RASTERIO = True
except ImportError:
    HAS_RASTERIO = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    DatasetInfo, logger, get_date_str
)
from .data_sources import (
    fetch_renewables_ninja_wind,
    fetch_renewables_ninja_pv,
    fetch_ukpn_technology_profiles
)

# GB bounding box in EPSG:27700
GB_BBOX = (-200000, -50000, 700000, 1300000)


def create_synthetic_wind_raster(
    output_path: Path,
    resolution: float = 5000,  # 5km resolution
    seed: int = 42
) -> Dict:
    """
    Create a synthetic wind resource raster.
    
    Wind speed varies with latitude (higher in north) and distance from coast.
    """
    if not HAS_RASTERIO:
        # Create a simple array-based version
        logger.warning("rasterio not available, creating array-based wind data")
        return create_synthetic_wind_array(output_path, resolution, seed)
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    
    # Calculate dimensions
    width = int((maxx - minx) / resolution)
    height = int((maxy - miny) / resolution)
    
    # Create wind speed array (m/s at 100m hub height)
    # Base: 6-10 m/s varying with latitude
    y_coords = np.linspace(miny, maxy, height)
    x_coords = np.linspace(minx, maxx, width)
    
    # Latitude effect (higher in north)
    lat_factor = (y_coords - miny) / (maxy - miny)  # 0 to 1
    base_wind = 6 + 4 * lat_factor  # 6 to 10 m/s
    
    # Create 2D grid
    wind_speed = np.outer(base_wind, np.ones(width))
    
    # Add coastal effect (higher near edges - simplified)
    x_norm = (x_coords - minx) / (maxx - minx)
    coastal_boost = 0.5 * (np.exp(-10 * x_norm) + np.exp(-10 * (1 - x_norm)))
    wind_speed += np.outer(np.ones(height), coastal_boost)
    
    # Add random variation
    wind_speed += np.random.normal(0, 0.5, wind_speed.shape)
    wind_speed = np.clip(wind_speed, 4, 12)
    
    # Create transform
    transform = from_bounds(minx, miny, maxx, maxy, width, height)
    
    # Save raster
    with rasterio.open(
        output_path,
        'w',
        driver='GTiff',
        height=height,
        width=width,
        count=1,
        dtype='float32',
        crs='EPSG:27700',
        transform=transform
    ) as dst:
        dst.write(wind_speed.astype('float32'), 1)
        dst.update_tags(
            units='m/s',
            description='Synthetic wind speed at 100m hub height'
        )
    
    logger.info(f"Created synthetic wind raster: {output_path}")
    
    return {
        'path': str(output_path),
        'shape': (height, width),
        'resolution': resolution,
        'bounds': GB_BBOX,
        'min': float(wind_speed.min()),
        'max': float(wind_speed.max()),
        'mean': float(wind_speed.mean())
    }


def create_synthetic_wind_array(
    output_path: Path,
    resolution: float = 5000,
    seed: int = 42
) -> Dict:
    """Fallback when rasterio not available - save as numpy array."""
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    width = int((maxx - minx) / resolution)
    height = int((maxy - miny) / resolution)
    
    # Create wind speed array
    y_coords = np.linspace(miny, maxy, height)
    lat_factor = (y_coords - miny) / (maxy - miny)
    base_wind = 6 + 4 * lat_factor
    wind_speed = np.outer(base_wind, np.ones(width))
    wind_speed += np.random.normal(0, 0.5, wind_speed.shape)
    wind_speed = np.clip(wind_speed, 4, 12)
    
    # Save as numpy file
    np.save(output_path.with_suffix('.npy'), wind_speed)
    
    # Also save metadata
    metadata = {
        'path': str(output_path.with_suffix('.npy')),
        'shape': (height, width),
        'resolution': resolution,
        'bounds': GB_BBOX,
        'crs': 'EPSG:27700',
        'min': float(wind_speed.min()),
        'max': float(wind_speed.max()),
        'mean': float(wind_speed.mean()),
        'units': 'm/s',
        'description': 'Synthetic wind speed at 100m hub height'
    }
    
    import json
    with open(output_path.with_suffix('.json'), 'w') as f:
        json.dump(metadata, f, indent=2)
    
    logger.info(f"Created synthetic wind array: {output_path.with_suffix('.npy')}")
    return metadata


def create_synthetic_solar_raster(
    output_path: Path,
    resolution: float = 5000,
    seed: int = 42
) -> Dict:
    """
    Create a synthetic solar resource raster.
    
    Solar irradiance varies with latitude (higher in south).
    """
    if not HAS_RASTERIO:
        return create_synthetic_solar_array(output_path, resolution, seed)
    
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    width = int((maxx - minx) / resolution)
    height = int((maxy - miny) / resolution)
    
    # Create GHI array (kWh/m²/year)
    # GB range roughly 900-1100 kWh/m²/year
    y_coords = np.linspace(miny, maxy, height)
    
    # Latitude effect (higher in south = lower y)
    lat_factor = 1 - (y_coords - miny) / (maxy - miny)  # 1 at south, 0 at north
    base_ghi = 900 + 200 * lat_factor  # 900 to 1100
    
    # Create 2D grid
    ghi = np.outer(base_ghi, np.ones(width))
    
    # Add random variation
    ghi += np.random.normal(0, 30, ghi.shape)
    ghi = np.clip(ghi, 800, 1200)
    
    # Create transform
    transform = from_bounds(minx, miny, maxx, maxy, width, height)
    
    # Save raster
    with rasterio.open(
        output_path,
        'w',
        driver='GTiff',
        height=height,
        width=width,
        count=1,
        dtype='float32',
        crs='EPSG:27700',
        transform=transform
    ) as dst:
        dst.write(ghi.astype('float32'), 1)
        dst.update_tags(
            units='kWh/m2/year',
            description='Synthetic global horizontal irradiance'
        )
    
    logger.info(f"Created synthetic solar raster: {output_path}")
    
    return {
        'path': str(output_path),
        'shape': (height, width),
        'resolution': resolution,
        'bounds': GB_BBOX,
        'min': float(ghi.min()),
        'max': float(ghi.max()),
        'mean': float(ghi.mean())
    }


def create_synthetic_solar_array(
    output_path: Path,
    resolution: float = 5000,
    seed: int = 42
) -> Dict:
    """Fallback when rasterio not available."""
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    width = int((maxx - minx) / resolution)
    height = int((maxy - miny) / resolution)
    
    y_coords = np.linspace(miny, maxy, height)
    lat_factor = 1 - (y_coords - miny) / (maxy - miny)
    base_ghi = 900 + 200 * lat_factor
    ghi = np.outer(base_ghi, np.ones(width))
    ghi += np.random.normal(0, 30, ghi.shape)
    ghi = np.clip(ghi, 800, 1200)
    
    np.save(output_path.with_suffix('.npy'), ghi)
    
    metadata = {
        'path': str(output_path.with_suffix('.npy')),
        'shape': (height, width),
        'resolution': resolution,
        'bounds': GB_BBOX,
        'crs': 'EPSG:27700',
        'min': float(ghi.min()),
        'max': float(ghi.max()),
        'mean': float(ghi.mean()),
        'units': 'kWh/m2/year',
        'description': 'Synthetic global horizontal irradiance'
    }
    
    import json
    with open(output_path.with_suffix('.json'), 'w') as f:
        json.dump(metadata, f, indent=2)
    
    logger.info(f"Created synthetic solar array: {output_path.with_suffix('.npy')}")
    return metadata


def create_synthetic_bathymetry(
    output_path: Path,
    resolution: float = 5000,
    seed: int = 42
) -> Dict:
    """Create synthetic bathymetry raster for offshore wind depth suitability."""
    np.random.seed(seed)
    
    minx, miny, maxx, maxy = GB_BBOX
    # Extend eastward for offshore
    offshore_extent = 200000  # 200km offshore
    
    width = int((maxx - minx + offshore_extent) / resolution)
    height = int((maxy - miny) / resolution)
    
    x_coords = np.linspace(minx, maxx + offshore_extent, width)
    
    # Depth increases with distance from coast (east)
    x_norm = np.clip((x_coords - maxx) / offshore_extent, 0, 1)
    base_depth = 200 * x_norm  # 0 at coast, 200m at edge
    
    depth = np.outer(np.ones(height), base_depth)
    depth += np.random.normal(0, 10, depth.shape)
    depth = np.clip(depth, 0, 300)
    
    # Onshore is NaN
    onshore_mask = x_coords < maxx - 10000  # 10km buffer
    depth[:, onshore_mask] = np.nan
    
    if HAS_RASTERIO:
        transform = from_bounds(minx, miny, maxx + offshore_extent, maxy, width, height)
        
        with rasterio.open(
            output_path,
            'w',
            driver='GTiff',
            height=height,
            width=width,
            count=1,
            dtype='float32',
            crs='EPSG:27700',
            transform=transform,
            nodata=-9999
        ) as dst:
            depth_masked = np.where(np.isnan(depth), -9999, depth)
            dst.write(depth_masked.astype('float32'), 1)
        
        logger.info(f"Created synthetic bathymetry raster: {output_path}")
    else:
        np.save(output_path.with_suffix('.npy'), depth)
        logger.info(f"Created synthetic bathymetry array: {output_path.with_suffix('.npy')}")
    
    return {
        'path': str(output_path),
        'shape': (height, width),
        'resolution': resolution,
        'min': float(np.nanmin(depth)),
        'max': float(np.nanmax(depth)),
        'mean': float(np.nanmean(depth))
    }


def ingest_resources(
    config: Optional[dict] = None,
    use_synthetic: bool = True,
    renewables_ninja_token: Optional[str] = None,
    ukpn_api_key: Optional[str] = None
) -> Tuple[Dict, DatasetInfo]:
    """
    Ingest all resource rasters (wind, solar, bathymetry).
    
    Parameters
    ----------
    config : dict, optional
        Configuration dictionary
    use_synthetic : bool
        If True, create synthetic resource data
    renewables_ninja_token : str, optional
        renewables.ninja API token for real resource data
    ukpn_api_key : str, optional
        UKPN API key for technology generation profiles
    
    Returns
    -------
    resources : dict
        Dictionary of resource metadata
    info : DatasetInfo
        Combined metadata
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    raw_dir = ensure_dir(project_root / config['paths']['data_raw'] / 'resources' / get_date_str())
    cache_dir = ensure_dir(project_root / 'data' / 'cache')
    
    resources = {}
    
    # Try to fetch real resource data if API keys provided
    rn_data_available = False
    ukpn_profiles_available = False
    
    # First try UKPN technology profiles (faster, UK-specific)
    if not use_synthetic and ukpn_api_key:
        logger.info("Fetching UKPN technology generation profiles...")
        ukpn_profiles = fetch_ukpn_technology_profiles(ukpn_api_key, cache_dir, cache_days=90)
        
        if ukpn_profiles is not None:
            ukpn_profiles_available = True
            logger.info(f"✓ UKPN technology profiles fetched: {len(ukpn_profiles)} half-hourly records")
            
            # Calculate capacity factors from profiles
            solar_cf = ukpn_profiles['solar'].mean() / 100.0  # Convert % to fraction
            wind_cf = ukpn_profiles['wind'].mean() / 100.0
            
            # Save profiles
            ukpn_profiles.to_csv(raw_dir / 'ukpn_technology_profiles.csv', index=False)
            
            # Save summary
            summary_df = pd.DataFrame({
                'technology': ['solar', 'wind', 'non_variable', 'storage'],
                'mean_capacity_factor': [
                    ukpn_profiles['solar'].mean() / 100.0,
                    ukpn_profiles['wind'].mean() / 100.0,
                    ukpn_profiles['non_variable'].mean() / 100.0 if 'non_variable' in ukpn_profiles else None,
                    ukpn_profiles['storage'].mean() / 100.0 if 'storage' in ukpn_profiles else None
                ],
                'source': 'UKPN'
            })
            summary_df.to_csv(raw_dir / 'generation_capacity_factors.csv', index=False)
            
            logger.info(f"  - Solar CF: {solar_cf:.2%}")
            logger.info(f"  - Wind CF: {wind_cf:.2%}")
    
    # Then try renewables.ninja for spatial variation (if UKPN not available or for validation)
    if not use_synthetic and renewables_ninja_token and not ukpn_profiles_available:
        logger.info("Fetching resource data from renewables.ninja...")
        
        # Sample locations across GB for wind/solar resource assessment
        # Use grid of representative points
        sample_locs = [
            (54.5, -3.5, "North England"),  # Cumbria
            (52.5, -1.8, "Midlands"),       # Birmingham area
            (51.5, -0.1, "Southeast"),      # London area
            (50.7, -3.5, "Southwest"),      # Devon
            (55.9, -3.2, "Scotland"),       # Edinburgh area
        ]
        
        wind_samples = []
        pv_samples = []
        
        for lat, lon, name in sample_locs:
            # Fetch wind data
            wind_df = fetch_renewables_ninja_wind(
                api_token=renewables_ninja_token,
                lat=lat,
                lon=lon,
                date_from="2019-01-01",
                date_to="2019-12-31",
                dataset="merra2",
                height=100,
                cache_dir=cache_dir,
                cache_days=90
            )
            
            if wind_df is not None:
                wind_samples.append({
                    'location': name,
                    'lat': lat,
                    'lon': lon,
                    'mean_cf': wind_df['wind_output'].mean(),
                    'data': wind_df
                })
            
            # Fetch PV data
            pv_df = fetch_renewables_ninja_pv(
                api_token=renewables_ninja_token,
                lat=lat,
                lon=lon,
                date_from="2019-01-01",
                date_to="2019-12-31",
                dataset="merra2",
                tilt=35,
                azim=180,
                cache_dir=cache_dir,
                cache_days=90
            )
            
            if pv_df is not None:
                pv_samples.append({
                    'location': name,
                    'lat': lat,
                    'lon': lon,
                    'mean_cf': pv_df['pv_output'].mean(),
                    'data': pv_df
                })
        
        if wind_samples and pv_samples:
            rn_data_available = True
            logger.info(f"✓ renewables.ninja data fetched: {len(wind_samples)} wind samples, {len(pv_samples)} PV samples")
            
            # Save sample data
            wind_summary = pd.DataFrame([{
                'location': s['location'],
                'lat': s['lat'],
                'lon': s['lon'],
                'mean_capacity_factor': s['mean_cf'],
                'source': 'renewables.ninja'
            } for s in wind_samples])
            
            pv_summary = pd.DataFrame([{
                'location': s['location'],
                'lat': s['lat'],
                'lon': s['lon'],
                'mean_capacity_factor': s['mean_cf'],
                'source': 'renewables.ninja'
            } for s in pv_samples])
            
            # If UKPN profiles available, merge for comparison
            if ukpn_profiles_available:
                wind_summary.to_csv(raw_dir / 'wind_capacity_factors_rn.csv', index=False)
                pv_summary.to_csv(raw_dir / 'solar_capacity_factors_rn.csv', index=False)
                logger.info(f"  - Wind CF range (RN): {wind_summary['mean_capacity_factor'].min():.2%} to {wind_summary['mean_capacity_factor'].max():.2%}")
                logger.info(f"  - Solar CF range (RN): {pv_summary['mean_capacity_factor'].min():.2%} to {pv_summary['mean_capacity_factor'].max():.2%}")
            else:
                wind_summary.to_csv(raw_dir / 'wind_capacity_factors.csv', index=False)
                pv_summary.to_csv(raw_dir / 'solar_capacity_factors.csv', index=False)
                logger.info(f"  - Wind CF range: {wind_summary['mean_capacity_factor'].min():.2%} to {wind_summary['mean_capacity_factor'].max():.2%}")
                logger.info(f"  - Solar CF range: {pv_summary['mean_capacity_factor'].min():.2%} to {pv_summary['mean_capacity_factor'].max():.2%}")
    
    if use_synthetic or (not rn_data_available and not ukpn_profiles_available):
        if not use_synthetic:
            logger.warning("⚠️  No real resource data available - using synthetic")
            logger.info("Note: For real resource data, provide renewables.ninja token or UKPN API key")
        
        # Wind resource
        wind_path = raw_dir / 'wind_speed_100m.tif'
        resources['wind'] = create_synthetic_wind_raster(wind_path)
        
        # Solar resource
        solar_path = raw_dir / 'solar_ghi.tif'
        resources['solar'] = create_synthetic_solar_raster(solar_path)
        
        # Bathymetry
        bathy_path = raw_dir / 'bathymetry.tif'
        resources['bathymetry'] = create_synthetic_bathymetry(bathy_path)
        
        source = 'synthetic_placeholder'
        notes = 'Synthetic wind/solar/bathymetry - TODO: integrate renewables.ninja rasters'
    elif ukpn_profiles_available:
        # Have UKPN profiles - create rasters from profiles
        logger.info("Creating resource rasters from UKPN technology profiles...")
        # TODO: Interpolate profiles to rasters
        # For now, still create synthetic rasters but note we have real profile data
        
        wind_path = raw_dir / 'wind_speed_100m.tif'
        resources['wind'] = create_synthetic_wind_raster(wind_path)
        
        solar_path = raw_dir / 'solar_ghi.tif'
        resources['solar'] = create_synthetic_solar_raster(solar_path)
        
        bathy_path = raw_dir / 'bathymetry.tif'
        resources['bathymetry'] = create_synthetic_bathymetry(bathy_path)
        
        source = 'UKPN_Technology_Profiles'
        notes = f'Real generation profiles from UKPN ({len(ukpn_profiles)} half-hourly records) - raster interpolation pending'
    else:
        # Have renewables.ninja data - create rasters from samples
        logger.info("Creating resource rasters from renewables.ninja samples...")
        # TODO: Interpolate point samples to rasters
        # For now, still create synthetic rasters but note we have real CF data
        
        wind_path = raw_dir / 'wind_speed_100m.tif'
        resources['wind'] = create_synthetic_wind_raster(wind_path)
        
        solar_path = raw_dir / 'solar_ghi.tif'
        resources['solar'] = create_synthetic_solar_raster(solar_path)
        
        bathy_path = raw_dir / 'bathymetry.tif'
        resources['bathymetry'] = create_synthetic_bathymetry(bathy_path)
        
        source = 'RenewablesNinja_Partial'
        notes = f'Real capacity factors from renewables.ninja ({len(wind_samples)} samples) - raster interpolation pending'
    
    info = DatasetInfo(
        name='resources',
        source=source,
        dtype='raster',
        row_count=3,  # Number of rasters
        notes=notes
    )
    
    return resources, info


if __name__ == '__main__':
    resources, info = ingest_resources(use_synthetic=True)
    print(info)
    for name, meta in resources.items():
        print(f"{name}: {meta}")
