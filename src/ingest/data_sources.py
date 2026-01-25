"""
SSEP Data Sources - Real Data Fetching Utilities
Handles downloading and caching of real datasets from various UK data sources
"""

import logging
import requests
from pathlib import Path
from typing import Optional, Dict, Tuple
import hashlib
import json
from datetime import datetime, timedelta

try:
    import geopandas as gpd
    import pandas as pd
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

from ..utils import ensure_dir, logger


# UK Open Data Sources
DATA_SOURCES = {
    'ons_lad': {
        'name': 'ONS Local Authority Districts',
        'url': 'https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/Local_Authority_Districts_December_2023_Boundaries_UK_BUC/FeatureServer/0/query',
        'params': {
            'where': '1=1',
            'outFields': '*',
            'outSR': '27700',
            'f': 'geojson'
        },
        'format': 'geojson',
        'cache_days': 30
    },
    'naturalengland_sssi': {
        'name': 'Natural England SSSI',
        'url': 'https://services.arcgis.com/JJzESW51TqeY9uat/arcgis/rest/services/SSSI_England/FeatureServer/0/query',
        'params': {
            'where': '1=1',
            'outFields': '*',
            'outSR': '27700',
            'resultRecordCount': 2000,
            'f': 'geojson'
        },
        'format': 'geojson',
        'cache_days': 30
    },
    'naturalengland_sac': {
        'name': 'Natural England SAC',
        'url': 'https://services.arcgis.com/JJzESW51TqeY9uat/arcgis/rest/services/Special_Areas_of_Conservation_England/FeatureServer/0/query',
        'params': {
            'where': '1=1',
            'outFields': '*',
            'outSR': '27700',
            'resultRecordCount': 2000,
            'f': 'geojson'
        },
        'format': 'geojson',
        'cache_days': 30
    },
    'naturalengland_spa': {
        'name': 'Natural England SPA',
        'url': 'https://services.arcgis.com/JJzESW51TqeY9uat/arcgis/rest/services/Special_Protection_Areas_England/FeatureServer/0/query',
        'params': {
            'where': '1=1',
            'outFields': '*',
            'outSR': '27700',
            'resultRecordCount': 2000,
            'f': 'geojson'
        },
        'format': 'geojson',
        'cache_days': 30
    },
    'national_grid_substations': {
        'name': 'National Grid Substations',
        # Note: This would need actual National Grid API access or data partnership
        'url': None,  # Placeholder - requires data access agreement
        'format': 'csv',
        'cache_days': 90
    },
    # UK Power Networks Open Data Portal (Opendatasoft API)
    'ukpn_grid_primary_sites': {
        'name': 'UKPN Grid & Primary Substations',
        'base_url': 'https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/grid-and-primary-sites/exports/geojson',
        'format': 'geojson',
        'cache_days': 90,  # Quarterly refresh - infrastructure changes slowly
        'requires_auth': True
    },
    'ukpn_gsp_insights': {
        'name': 'UKPN GSP Insights',
        'base_url': 'https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-gsp-insights/exports/json',
        'format': 'json',
        'cache_days': 30,  # Monthly refresh - capacity data updates
        'requires_auth': True
    },
    'ukpn_constraints': {
        'name': 'UKPN Constraints Real-Time',
        'base_url': 'https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-constraints-real-time-meter-readings/exports/json',
        'format': 'json',
        'cache_days': 7,  # Weekly refresh - real-time-ish data
        'requires_auth': True
    },
    'ukpn_embedded_capacity': {
        'name': 'UKPN Embedded Capacity Register',
        'base_url': 'https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-embedded-capacity-register/exports/json',
        'format': 'json',
        'cache_days': 30,  # Monthly refresh
        'requires_auth': True
    },
    'ukpn_gsp_boundaries': {
        'name': 'UKPN GSP Supply Points',
        'base_url': 'https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-grid-supply-points/exports/geojson',
        'format': 'geojson',
        'cache_days': 90,  # Quarterly refresh
        'requires_auth': True
    }
}


def get_cache_path(source_key: str, cache_dir: Path) -> Path:
    """Get the cache file path for a data source."""
    source_info = DATA_SOURCES.get(source_key, {})
    ext = 'geojson' if source_info.get('format') == 'geojson' else 'csv'
    return cache_dir / f"{source_key}.{ext}"


def is_cache_valid(cache_path: Path, max_age_days: int = 30) -> bool:
    """Check if cached file exists and is recent enough."""
    if not cache_path.exists():
        return False
    
    age = datetime.now() - datetime.fromtimestamp(cache_path.stat().st_mtime)
    return age < timedelta(days=max_age_days)


def download_file(url: str, output_path: Path, params: Optional[Dict] = None, 
                  timeout: int = 300) -> bool:
    """
    Download a file from URL to output path.
    
    Parameters
    ----------
    url : str
        URL to download from
    output_path : Path
        Where to save the file
    params : dict, optional
        URL parameters for the request
    timeout : int
        Request timeout in seconds
        
    Returns
    -------
    success : bool
        Whether download succeeded
    """
    try:
        logger.info(f"Downloading from {url}")
        
        # Add resultRecordCount for ArcGIS services to get all records
        if params and 'resultRecordCount' not in params:
            # Request max records (may need pagination for large datasets)
            params_with_limit = params.copy()
            params_with_limit['resultRecordCount'] = 2000
        else:
            params_with_limit = params
        
        response = requests.get(url, params=params_with_limit, timeout=timeout, stream=True)
        response.raise_for_status()
        
        # Check if response is actually the expected format
        content_type = response.headers.get('content-type', '')
        if 'html' in content_type.lower() and output_path.suffix == '.geojson':
            logger.warning("Received HTML instead of GeoJSON - API may have query limits")
            return False
        
        ensure_dir(output_path.parent)
        
        # Write in chunks
        with open(output_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        logger.info(f"Successfully downloaded to {output_path}")
        return True
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to download from {url}: {e}")
        return False
    except Exception as e:
        logger.error(f"Error saving file to {output_path}: {e}")
        return False


def fetch_ons_lad_boundaries(cache_dir: Path, 
                             force_refresh: bool = False) -> Optional['gpd.GeoDataFrame']:
    """
    Fetch ONS Local Authority District boundaries.
    
    Parameters
    ----------
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    gdf : GeoDataFrame or None
        LAD boundaries or None if fetch failed
    """
    if not HAS_GEO:
        logger.error("geopandas required for LAD boundaries")
        return None
    
    source_info = DATA_SOURCES['ons_lad']
    cache_path = get_cache_path('ons_lad', cache_dir)
    
    # Check cache
    if not force_refresh and is_cache_valid(cache_path, source_info['cache_days']):
        logger.info(f"Loading LAD boundaries from cache: {cache_path}")
        try:
            return gpd.read_file(cache_path)
        except Exception as e:
            logger.warning(f"Failed to load from cache: {e}, will re-download")
    
    # Download
    if download_file(source_info['url'], cache_path, source_info.get('params')):
        try:
            gdf = gpd.read_file(cache_path)
            logger.info(f"Loaded {len(gdf)} LAD boundaries")
            return gdf
        except Exception as e:
            logger.error(f"Failed to read downloaded file: {e}")
            return None
    
    return None


def fetch_protected_areas(cache_dir: Path, 
                          area_types: list = ['sssi', 'sac', 'spa'],
                          force_refresh: bool = False) -> Optional['gpd.GeoDataFrame']:
    """
    Fetch protected area datasets from Natural England.
    
    Parameters
    ----------
    cache_dir : Path
        Directory for caching downloaded data
    area_types : list
        List of protection types to fetch: 'sssi', 'sac', 'spa'
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    gdf : GeoDataFrame or None
        Combined protected areas or None if all fetches failed
    """
    if not HAS_GEO:
        logger.error("geopandas required for protected areas")
        return None
    
    all_areas = []
    
    for area_type in area_types:
        source_key = f'naturalengland_{area_type}'
        if source_key not in DATA_SOURCES:
            logger.warning(f"Unknown area type: {area_type}")
            continue
        
        source_info = DATA_SOURCES[source_key]
        cache_path = get_cache_path(source_key, cache_dir)
        
        # Check cache
        gdf = None
        if not force_refresh and is_cache_valid(cache_path, source_info['cache_days']):
            logger.info(f"Loading {area_type.upper()} from cache")
            try:
                gdf = gpd.read_file(cache_path)
            except Exception as e:
                logger.warning(f"Failed to load from cache: {e}")
        
        # Download if needed
        if gdf is None and source_info['url']:
            if download_file(source_info['url'], cache_path):
                try:
                    gdf = gpd.read_file(cache_path)
                    logger.info(f"Loaded {len(gdf)} {area_type.upper()} areas")
                except Exception as e:
                    logger.error(f"Failed to read {area_type}: {e}")
        
        if gdf is not None:
            # Standardize columns
            gdf['protection_type'] = area_type.upper()
            all_areas.append(gdf)
    
    if not all_areas:
        logger.error("Failed to fetch any protected areas")
        return None
    
    # Combine all protection types
    combined = gpd.GeoDataFrame(pd.concat(all_areas, ignore_index=True))
    logger.info(f"Combined {len(combined)} protected areas from {len(all_areas)} sources")
    
    return combined


def fetch_demand_data(cache_dir: Path, 
                     force_refresh: bool = False) -> Optional['pd.DataFrame']:
    """
    Fetch electricity demand data.
    
    Note: This is a placeholder. Real implementation would use:
    - National Grid ESO API for historical demand
    - FES (Future Energy Scenarios) for projections
    
    Parameters
    ----------
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    df : DataFrame or None
        Demand data or None if unavailable
    """
    logger.warning("Real demand data fetching not yet implemented")
    logger.info("Would fetch from: National Grid ESO Data Portal")
    logger.info("API: https://data.nationalgrideso.com/")
    return None


def fetch_renewables_data(cache_dir: Path, 
                         resource_type: str = 'wind',
                         force_refresh: bool = False) -> Optional[Path]:
    """
    Fetch renewable resource data (wind speed, solar irradiance).
    
    Note: This is a placeholder. Real implementation would use:
    - renewables.ninja API for historical resource data
    - Met Office APIs for UK-specific data
    - ERA5 reanalysis data from Copernicus
    
    Parameters
    ----------
    cache_dir : Path
        Directory for caching downloaded data
    resource_type : str
        'wind' or 'solar'
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    path : Path or None
        Path to downloaded raster file or None if unavailable
    """
    logger.warning(f"Real {resource_type} resource data fetching not yet implemented")
    logger.info("Would fetch from:")
    logger.info("  - renewables.ninja API: https://www.renewables.ninja/")
    logger.info("  - Met Office DataPoint API")
    logger.info("  - Copernicus ERA5: https://cds.climate.copernicus.eu/")
    return None


def fetch_network_data(cache_dir: Path, 
                      data_type: str = 'substations',
                      force_refresh: bool = False) -> Optional['gpd.GeoDataFrame']:
    """
    Fetch electricity network infrastructure data.
    
    Note: This is a placeholder. Real implementation requires:
    - National Grid data partnership/license
    - Elexon BSC data
    - Open Street Map power infrastructure
    
    Parameters
    ----------
    cache_dir : Path
        Directory for caching downloaded data
    data_type : str
        'substations' or 'transmission_lines'
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    gdf : GeoDataFrame or None
        Network data or None if unavailable
    """
    logger.warning(f"Real {data_type} data fetching not yet implemented")
    logger.info("Would fetch from:")
    logger.info("  - National Grid ESO (requires license)")
    logger.info("  - OpenStreetMap power=* tags")
    logger.info("  - Elexon BSC registered units")
    return None


# =============================================================================
# UK POWER NETWORKS DATA FETCHING
# =============================================================================

def fetch_ukpn_data(dataset_id: str, 
                   api_key: str,
                   cache_dir: Path, 
                   force_refresh: bool = False) -> Optional[Dict]:
    """
    Fetch data from UK Power Networks Open Data Portal.
    
    Uses the Opendatasoft API v2.1 for accessing UKPN datasets.
    
    Parameters
    ----------
    dataset_id : str
        UKPN dataset identifier (e.g., 'ukpn_grid_primary_sites')
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    data : dict or GeoDataFrame or None
        Downloaded data or None if fetch failed
    """
    if not api_key:
        logger.error("UKPN API key required but not provided")
        return None
    
    if dataset_id not in DATA_SOURCES:
        logger.error(f"Unknown UKPN dataset: {dataset_id}")
        return None
    
    source_info = DATA_SOURCES[dataset_id]
    cache_path = get_cache_path(dataset_id, cache_dir)
    
    # Check cache
    if not force_refresh and is_cache_valid(cache_path, source_info['cache_days']):
        logger.info(f"Loading {source_info['name']} from cache: {cache_path}")
        try:
            if source_info['format'] == 'geojson' and HAS_GEO:
                return gpd.read_file(cache_path)
            elif source_info['format'] == 'json':
                with open(cache_path, 'r') as f:
                    return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load from cache: {e}, will re-download")
    
    # Download
    url = source_info['base_url']
    headers = {'Authorization': f'Apikey {api_key}'}
    
    try:
        logger.info(f"Fetching {source_info['name']} from UKPN portal...")
        response = requests.get(url, headers=headers, timeout=300)
        response.raise_for_status()
        
        # Save to cache
        ensure_dir(cache_path.parent)
        with open(cache_path, 'wb') as f:
            f.write(response.content)
        
        logger.info(f"Successfully downloaded {source_info['name']} to {cache_path}")
        
        # Load and return
        if source_info['format'] == 'geojson' and HAS_GEO:
            gdf = gpd.read_file(cache_path)
            logger.info(f"Loaded {len(gdf)} features from {source_info['name']}")
            return gdf
        elif source_info['format'] == 'json':
            with open(cache_path, 'r') as f:
                data = json.load(f)
            logger.info(f"Loaded {source_info['name']} JSON data")
            return data
            
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 403:
            logger.error(f"Authentication failed for UKPN API - check API key")
        else:
            logger.error(f"HTTP error fetching {dataset_id}: {e}")
        return None
    except Exception as e:
        logger.error(f"Failed to fetch {dataset_id}: {e}")
        return None


def fetch_ukpn_grid_primary_sites(api_key: str,
                                  cache_dir: Path, 
                                  force_refresh: bool = False) -> Optional['gpd.GeoDataFrame']:
    """
    Fetch UKPN Grid & Primary Substations dataset.
    
    This dataset contains 1,507 substations across London, South East, and East England
    with location, voltage, capacity, demand, and local authority information.
    
    Parameters
    ----------
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    gdf : GeoDataFrame or None
        Substation data with geometry or None if fetch failed
    """
    gdf = fetch_ukpn_data('ukpn_grid_primary_sites', api_key, cache_dir, force_refresh)
    
    if gdf is not None and HAS_GEO:
        # Ensure CRS is set correctly
        if gdf.crs is None:
            gdf = gdf.set_crs('EPSG:4326')  # UKPN data is in WGS84
        
        # Convert to British National Grid for consistency
        if gdf.crs.to_epsg() != 27700:
            gdf = gdf.to_crs('EPSG:27700')
        
        # Standardize column names for compatibility with rest of pipeline
        column_mapping = {
            'sitefunctionallocation': 'substation_id',
            'sitename': 'name',
            'sitevoltage': 'voltage_kv',
            'sitetype': 'type',
            'powertransformercount': 'transformer_count',
            'maxdemandsummer': 'demand_summer_mva',
            'maxdemandwinter': 'demand_winter_mva',
            'transratingsummer': 'capacity_summer_mva',
            'transratingwinter': 'capacity_winter_mva'
        }
        
        # Rename columns that exist
        rename_dict = {k: v for k, v in column_mapping.items() if k in gdf.columns}
        gdf = gdf.rename(columns=rename_dict)
        
        # Convert string MVA values to float (handle comma-separated values by taking first)
        for col in ['demand_summer_mva', 'demand_winter_mva', 'capacity_summer_mva', 'capacity_winter_mva']:
            if col in gdf.columns:
                # Handle comma-separated values and convert to float
                gdf[col] = gdf[col].astype(str).str.split(',').str[0].replace('nan', pd.NA)
                gdf[col] = pd.to_numeric(gdf[col], errors='coerce')
        
        # Add capacity_mva as max of winter ratings (conservative estimate)
        if 'capacity_winter_mva' in gdf.columns:
            gdf['capacity_mva'] = gdf['capacity_winter_mva']
        
        logger.info(f"Loaded {len(gdf)} UKPN substations in EPSG:27700")
    
    return gdf


def fetch_ukpn_gsp_insights(api_key: str,
                           cache_dir: Path, 
                           force_refresh: bool = False) -> Optional[Dict]:
    """
    Fetch UKPN GSP Insights dataset.
    
    Contains capacity and demand information for Grid Supply Points.
    
    Parameters
    ----------
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    data : dict or None
        GSP insights data or None if fetch failed
    """
    return fetch_ukpn_data('ukpn_gsp_insights', api_key, cache_dir, force_refresh)


def fetch_ukpn_constraints(api_key: str,
                          cache_dir: Path, 
                          force_refresh: bool = False) -> Optional[Dict]:
    """
    Fetch UKPN Constraints Real-Time Meter Readings.
    
    Contains real-time constraint information for network planning.
    
    Parameters
    ----------
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    data : dict or None
        Constraints data or None if fetch failed
    """
    return fetch_ukpn_data('ukpn_constraints', api_key, cache_dir, force_refresh)


def fetch_ukpn_embedded_capacity(api_key: str,
                                cache_dir: Path, 
                                force_refresh: bool = False) -> Optional[Dict]:
    """
    Fetch UKPN Embedded Capacity Register.
    
    Contains information about connected generation and storage.
    
    Parameters
    ----------
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    data : dict or None
        Embedded capacity data or None if fetch failed
    """
    return fetch_ukpn_data('ukpn_embedded_capacity', api_key, cache_dir, force_refresh)


def fetch_ukpn_gsp_boundaries(api_key: str,
                             cache_dir: Path, 
                             force_refresh: bool = False) -> Optional['gpd.GeoDataFrame']:
    """
    Fetch UKPN GSP Supply Points (boundaries).
    
    Contains geographical boundaries of Grid Supply Point areas.
    
    Parameters
    ----------
    api_key : str
        UKPN API key for authentication
    cache_dir : Path
        Directory for caching downloaded data
    force_refresh : bool
        Force re-download even if cache is valid
        
    Returns
    -------
    gdf : GeoDataFrame or None
        GSP boundaries or None if fetch failed
    """
    gdf = fetch_ukpn_data('ukpn_gsp_boundaries', api_key, cache_dir, force_refresh)
    
    if gdf is not None and HAS_GEO:
        # Ensure CRS is set correctly
        if gdf.crs is None:
            gdf = gdf.set_crs('EPSG:4326')
        
        # Convert to British National Grid
        if gdf.crs.to_epsg() != 27700:
            gdf = gdf.to_crs('EPSG:27700')
        
        logger.info(f"Loaded {len(gdf)} UKPN GSP boundaries in EPSG:27700")
    
    return gdf


def get_data_source_info() -> Dict:
    """
    Get information about available data sources.
    
    Returns
    -------
    info : dict
        Data source information and status
    """
    info = {}
    for key, source in DATA_SOURCES.items():
        info[key] = {
            'name': source['name'],
            'implemented': source['url'] is not None,
            'format': source['format'],
            'cache_days': source.get('cache_days', 30)
        }
    return info


def fetch_renewables_ninja_pv(
    api_token: str,
    lat: float,
    lon: float,
    date_from: str = "2019-01-01",
    date_to: str = "2019-12-31",
    dataset: str = "merra2",
    capacity: float = 1.0,
    system_loss: float = 0.1,
    tracking: int = 0,
    tilt: float = 35,
    azim: float = 180,
    cache_dir: Optional[Path] = None,
    cache_days: int = 90
) -> Optional[pd.DataFrame]:
    """
    Fetch solar PV generation data from renewables.ninja API.
    
    Parameters
    ----------
    api_token : str
        renewables.ninja API token
    lat : float
        Latitude in decimal degrees
    lon : float
        Longitude in decimal degrees
    date_from : str
        Start date (YYYY-MM-DD)
    date_to : str
        End date (YYYY-MM-DD)
    dataset : str
        Climate dataset to use: 'merra2', 'sarah', or 'era5'
    capacity : float
        System capacity in kW
    system_loss : float
        System losses (0-1)
    tracking : int
        Tracking type: 0=fixed, 1=1-axis, 2=2-axis
    tilt : float
        Panel tilt angle in degrees
    azim : float
        Panel azimuth in degrees (180=south)
    cache_dir : Path, optional
        Cache directory
    cache_days : int
        Days to cache results
    
    Returns
    -------
    df : DataFrame or None
        Hourly PV generation timeseries
    """
    if not HAS_GEO:
        return None
    
    # Create cache key
    cache_key = f"rn_pv_{lat}_{lon}_{date_from}_{date_to}_{dataset}"
    cache_file = cache_dir / f"{cache_key}.parquet" if cache_dir else None
    
    # Check cache
    if cache_file and cache_file.exists():
        cache_age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
        if cache_age.days < cache_days:
            logger.info(f"Loading renewables.ninja PV data from cache: {cache_file}")
            df = pd.read_parquet(cache_file)
            df.attrs = {}  # Clear attrs to avoid serialization issues
            return df
    
    # Fetch from API
    url = "https://www.renewables.ninja/api/data/pv"
    
    headers = {
        'Authorization': f'Token {api_token}'
    }
    
    params = {
        'lat': lat,
        'lon': lon,
        'date_from': date_from,
        'date_to': date_to,
        'dataset': dataset,
        'capacity': capacity,
        'system_loss': system_loss,
        'tracking': tracking,
        'tilt': tilt,
        'azim': azim,
        'format': 'json'
    }
    
    try:
        logger.info(f"Fetching PV data from renewables.ninja for ({lat}, {lon})")
        response = requests.get(url, headers=headers, params=params, timeout=60)
        response.raise_for_status()
        
        data = response.json()
        
        # Convert to DataFrame
        # API returns Unix timestamps in milliseconds
        # Values are dicts like {'electricity': 0.123}
        timestamps = list(data['data'].keys())
        values = [v['electricity'] if isinstance(v, dict) else v for v in data['data'].values()]
        
        try:
            # Check if timestamps are numeric (Unix milliseconds) or strings
            if timestamps and str(timestamps[0]).isdigit():
                # Unix milliseconds - convert to datetime
                df = pd.DataFrame({
                    'timestamp': pd.to_datetime([int(ts) for ts in timestamps], unit='ms'),
                    'pv_output': values
                })
            else:
                # String timestamps
                df = pd.DataFrame({
                    'timestamp': pd.to_datetime(timestamps),
                    'pv_output': values
                })
        except Exception as e:
            logger.error(f"Error creating DataFrame: {e}")
            return None
        
        # Store metadata separately (not as attrs to avoid serialization issues)
        metadata = data.get('metadata', {})
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached PV data to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch renewables.ninja PV data: {e}")
        return None


def fetch_renewables_ninja_wind(
    api_token: str,
    lat: float,
    lon: float,
    date_from: str = "2019-01-01",
    date_to: str = "2019-12-31",
    dataset: str = "merra2",
    capacity: float = 1.0,
    height: int = 100,
    turbine: str = "Vestas V90 2000",
    cache_dir: Optional[Path] = None,
    cache_days: int = 90
) -> Optional[pd.DataFrame]:
    """
    Fetch wind power generation data from renewables.ninja API.
    
    Parameters
    ----------
    api_token : str
        renewables.ninja API token
    lat : float
        Latitude in decimal degrees
    lon : float
        Longitude in decimal degrees
    date_from : str
        Start date (YYYY-MM-DD)
    date_to : str
        End date (YYYY-MM-DD)
    dataset : str
        Climate dataset to use: 'merra2' or 'era5'
    capacity : float
        Turbine capacity in kW
    height : int
        Hub height in meters
    turbine : str
        Turbine model name
    cache_dir : Path, optional
        Cache directory
    cache_days : int
        Days to cache results
    
    Returns
    -------
    df : DataFrame or None
        Hourly wind generation timeseries
    """
    if not HAS_GEO:
        return None
    
    # Create cache key
    cache_key = f"rn_wind_{lat}_{lon}_{date_from}_{date_to}_{dataset}_{height}"
    cache_file = cache_dir / f"{cache_key}.parquet" if cache_dir else None
    
    # Check cache
    if cache_file and cache_file.exists():
        cache_age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
        if cache_age.days < cache_days:
            logger.info(f"Loading renewables.ninja wind data from cache: {cache_file}")
            df = pd.read_parquet(cache_file)
            df.attrs = {}  # Clear attrs to avoid serialization issues
            return df
    
    # Fetch from API
    url = "https://www.renewables.ninja/api/data/wind"
    
    headers = {
        'Authorization': f'Token {api_token}'
    }
    
    params = {
        'lat': lat,
        'lon': lon,
        'date_from': date_from,
        'date_to': date_to,
        'dataset': dataset,
        'capacity': capacity,
        'height': height,
        'turbine': turbine,
        'format': 'json'
    }
    
    try:
        logger.info(f"Fetching wind data from renewables.ninja for ({lat}, {lon})")
        response = requests.get(url, headers=headers, params=params, timeout=60)
        response.raise_for_status()
        
        data = response.json()
        
        # Convert to DataFrame
        # API returns Unix timestamps in milliseconds
        # Values are dicts like {'electricity': 0.812}
        timestamps = list(data['data'].keys())
        values = [v['electricity'] if isinstance(v, dict) else v for v in data['data'].values()]
        
        try:
            # Check if timestamps are numeric (Unix milliseconds) or strings
            if timestamps and str(timestamps[0]).isdigit():
                # Unix milliseconds - convert to datetime
                df = pd.DataFrame({
                    'timestamp': pd.to_datetime([int(ts) for ts in timestamps], unit='ms'),
                    'wind_output': values
                })
            else:
                # String timestamps
                df = pd.DataFrame({
                    'timestamp': pd.to_datetime(timestamps),
                    'wind_output': values
                })
        except Exception as e:
            logger.error(f"Error creating DataFrame: {e}")
            return None
        
        # Store metadata separately (not as attrs to avoid serialization issues)
        metadata = data.get('metadata', {})
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached wind data to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch renewables.ninja wind data: {e}")
        return None


def fetch_ukpn_technology_profiles(
    api_key: str,
    cache_dir: Optional[Path] = None,
    cache_days: int = 90
) -> Optional[pd.DataFrame]:
    """
    Fetch UKPN standard technology profiles for generation.
    
    Contains half-hourly generation profiles (% of capacity) for:
    - Solar PV
    - Wind
    - Non-variable generation
    - Storage (legacy)
    
    Parameters
    ----------
    api_key : str
        UKPN API key
    cache_dir : Path, optional
        Cache directory
    cache_days : int
        Days to cache results
    
    Returns
    -------
    df : DataFrame or None
        Technology generation profiles with columns:
        - timestamp: datetime
        - solar: float (% capacity)
        - wind: float (% capacity)
        - non_variable: float (% capacity)
        - storage: float (% capacity)
    """
    if not HAS_GEO:
        return None
    
    # Check cache
    cache_file = cache_dir / "ukpn_technology_profiles.parquet" if cache_dir else None
    if cache_file and cache_file.exists():
        cache_age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
        if cache_age.days < cache_days:
            logger.info(f"Loading UKPN technology profiles from cache: {cache_file}")
            return pd.read_parquet(cache_file)
    
    # Fetch all records
    url = "https://ukpowernetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/ukpn-standard-technology-profiles-generation/exports/json"
    
    headers = {
        'Authorization': f'Apikey {api_key}'
    }
    
    params = {
        'select': 'timestamp,solar,wind,non_variable,storage',
        'timezone': 'UTC'
    }
    
    try:
        logger.info("Fetching UKPN standard technology profiles...")
        response = requests.get(url, headers=headers, params=params, timeout=120)
        response.raise_for_status()
        
        data = response.json()
        
        # Convert to DataFrame
        df = pd.DataFrame(data)
        
        # Parse timestamp
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        
        # Ensure numeric columns
        for col in ['solar', 'wind', 'non_variable', 'storage']:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        
        # Sort by timestamp
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        logger.info(f"Successfully fetched {len(df)} technology profile records")
        logger.info(f"  - Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        logger.info(f"  - Mean solar: {df['solar'].mean():.1f}%")
        logger.info(f"  - Mean wind: {df['wind'].mean():.1f}%")
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached technology profiles to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch UKPN technology profiles: {e}")
        return None


def fetch_repd_hydrogen(cache_dir: Path = None, cache_days: int = 90) -> pd.DataFrame:
    """
    Fetch hydrogen and fuel cell projects from the UK Renewable Energy Planning Database (REPD).
    
    REPD contains planning applications, permissions, and operational status for renewable energy
    projects across the UK. This function filters for hydrogen production facilities including:
    - Hydrogen electrolysers
    - Fuel cells (hydrogen-powered)
    - Hydrogen storage facilities
    
    Parameters:
    -----------
    cache_dir : Path, optional
        Directory to cache the downloaded data
    cache_days : int, default=90
        Number of days to cache the data before re-fetching
    
    Returns:
    --------
    pd.DataFrame or None
        DataFrame containing hydrogen projects with columns:
        - ref_id: Unique REPD reference
        - site_name: Name of the project
        - technology_type: Type (Hydrogen, Fuel Cell, etc.)
        - capacity_mw: Installed capacity in MW
        - status: Development status (Operational, Under Construction, Planning, etc.)
        - operator: Project operator/applicant
        - lat, lon: Coordinates (converted from British National Grid)
        - x, y: Original BNG coordinates
        - address, county, region, country, postcode
        - planning_authority, planning_ref
        - dates: planning_submitted, planning_granted, operational
    """
    logger.info("Fetching REPD hydrogen projects from gov.uk...")
    
    # Check cache
    cache_file = None
    if cache_dir:
        cache_file = cache_dir / 'repd_hydrogen.parquet'
        if cache_file.exists():
            cache_age = (datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)).days
            if cache_age < cache_days:
                logger.info(f"Loading REPD hydrogen data from cache: {cache_file}")
                df = pd.read_parquet(cache_file)
                logger.info(f"Loaded {len(df)} hydrogen projects from cache (age: {cache_age} days)")
                return df
    
    try:
        # Scrape the latest REPD CSV URL from gov.uk
        logger.info("Finding latest REPD publication...")
        response = requests.get(
            'https://www.gov.uk/government/publications/renewable-energy-planning-database-monthly-extract',
            timeout=30
        )
        response.raise_for_status()
        
        # Extract CSV URL from page
        import re
        csv_urls = re.findall(r'href="(https://assets\.publishing\.service\.gov\.uk/media/[^"]+\.csv)"', response.text)
        if not csv_urls:
            logger.error("Could not find REPD CSV download link")
            return None
        
        csv_url = csv_urls[0]
        logger.info(f"Found REPD CSV: {csv_url}")
        
        # Download and parse CSV
        logger.info("Downloading REPD data...")
        df = pd.read_csv(csv_url, low_memory=False, encoding='latin1')  # REPD uses Windows-1252/Latin-1 encoding
        logger.info(f"Downloaded {len(df)} total REPD records")
        
        # Filter for hydrogen-related technologies
        hydrogen_mask = df['Technology Type'].str.contains('Hydrogen|Fuel Cell.*Hydrogen', case=False, na=False, regex=True)
        df = df[hydrogen_mask].copy()
        logger.info(f"Filtered to {len(df)} hydrogen/fuel cell projects")
        
        if len(df) == 0:
            logger.warning("No hydrogen projects found in REPD")
            return None
        
        # Standardize column names
        column_mapping = {
            'Ref ID': 'ref_id',
            'Site Name': 'site_name',
            'Technology Type': 'technology_type',
            'Storage Type': 'storage_type',
            'Installed Capacity (MWelec)': 'capacity_mw',
            'Development Status': 'status',
            'Development Status (short)': 'status_short',
            'Operator (or Applicant)': 'operator',
            'Address': 'address',
            'County': 'county',
            'Region': 'region',
            'Country': 'country',
            'Post Code': 'postcode',
            'X-coordinate': 'x',
            'Y-coordinate': 'y',
            'Planning Authority': 'planning_authority',
            'Planning Application Reference': 'planning_ref',
            'Planning Application Submitted': 'planning_submitted',
            'Planning Permission Granted': 'planning_granted',
            'Operational': 'operational_date',
            'CHP Enabled': 'chp_enabled'
        }
        
        df = df.rename(columns=column_mapping)
        
        # Select relevant columns
        cols_to_keep = [col for col in column_mapping.values() if col in df.columns]
        df = df[cols_to_keep]
        
        # Convert coordinates from British National Grid (EPSG:27700) to WGS84 (EPSG:4326)
        df['x'] = pd.to_numeric(df['x'], errors='coerce')
        df['y'] = pd.to_numeric(df['y'], errors='coerce')
        
        # Remove records without coordinates
        valid_coords = df['x'].notna() & df['y'].notna()
        logger.info(f"Removed {(~valid_coords).sum()} records without valid coordinates")
        df = df[valid_coords].copy()
        
        # Convert to lat/lon
        from pyproj import Transformer
        transformer = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
        lons, lats = transformer.transform(df['x'].values, df['y'].values)
        df['lon'] = lons
        df['lat'] = lats
        
        # Clean capacity values
        df['capacity_mw'] = pd.to_numeric(df['capacity_mw'], errors='coerce')
        
        # Parse dates
        date_cols = ['planning_submitted', 'planning_granted', 'operational_date']
        for col in date_cols:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], format='%d/%m/%Y', errors='coerce')
        
        logger.info(f"Successfully fetched {len(df)} hydrogen projects from REPD")
        logger.info(f"  - Technology types: {df['technology_type'].value_counts().to_dict()}")
        logger.info(f"  - Status breakdown: {df['status_short'].value_counts().head().to_dict()}")
        logger.info(f"  - Total capacity: {df['capacity_mw'].sum():.1f} MW")
        logger.info(f"  - Operational: {(df['status_short'] == 'Operational').sum()} projects")
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached REPD hydrogen data to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch REPD hydrogen data: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return None


def fetch_repd_storage(cache_dir: Path = None, cache_days: int = 90, storage_type: str = 'all') -> pd.DataFrame:
    """
    Fetch energy storage projects from REPD.
    
    Parameters:
    -----------
    cache_dir : Path, optional
        Directory to cache the downloaded data
    cache_days : int, default=90
        Number of days to cache the data before re-fetching
    storage_type : str, default='all'
        Filter by storage type:
        - 'all': All storage projects (batteries + LDES)
        - 'battery': Short-duration battery storage (BESS)
        - 'ldes': Long-duration energy storage (pumped hydro, CAES, LAES)
    
    Returns:
    --------
    pd.DataFrame or None
        DataFrame containing storage projects with coordinates and capacity
    """
    logger.info(f"Fetching REPD {storage_type} storage projects from gov.uk...")
    
    # Check cache
    cache_file = None
    if cache_dir:
        cache_file = cache_dir / f'repd_storage_{storage_type}.parquet'
        if cache_file.exists():
            cache_age = (datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)).days
            if cache_age < cache_days:
                logger.info(f"Loading REPD storage data from cache: {cache_file}")
                df = pd.read_parquet(cache_file)
                logger.info(f"Loaded {len(df)} storage projects from cache (age: {cache_age} days)")
                return df
    
    try:
        # Scrape the latest REPD CSV URL
        response = requests.get(
            'https://www.gov.uk/government/publications/renewable-energy-planning-database-monthly-extract',
            timeout=30
        )
        response.raise_for_status()
        
        import re
        csv_urls = re.findall(r'href="(https://assets\.publishing\.service\.gov\.uk/media/[^"]+\.csv)"', response.text)
        if not csv_urls:
            logger.error("Could not find REPD CSV download link")
            return None
        
        csv_url = csv_urls[0]
        
        # Download and parse CSV
        logger.info("Downloading REPD data...")
        df = pd.read_csv(csv_url, low_memory=False, encoding='latin1')
        logger.info(f"Downloaded {len(df)} total REPD records")
        
        # Filter by storage type
        if storage_type == 'ldes':
            # Long-duration: Pumped hydro, CAES, LAES, flow batteries
            storage_mask = df['Technology Type'].str.contains(
                'Pumped Storage|Compressed Air|Liquid Air|Flow Battery',
                case=False, na=False, regex=True
            )
            logger.info("Filtering for LDES technologies (Pumped Hydro, CAES, LAES)")
        elif storage_type == 'battery':
            # Short-duration battery storage (BESS)
            storage_mask = df['Technology Type'].str.contains('Battery', case=False, na=False)
            logger.info("Filtering for battery storage (BESS)")
        else:  # 'all'
            # All storage projects
            storage_mask = (
                df['Technology Type'].str.contains(
                    'Battery|Pumped Storage|Compressed Air|Liquid Air|Storage',
                    case=False, na=False, regex=True
                ) | df['Storage Type'].notna()
            )
            logger.info("Filtering for all energy storage technologies")
        
        df = df[storage_mask].copy()
        logger.info(f"Filtered to {len(df)} storage projects")
        
        if len(df) == 0:
            logger.warning(f"No {storage_type} storage projects found in REPD")
            return None
        
        # Standardize column names
        column_mapping = {
            'Ref ID': 'ref_id',
            'Site Name': 'site_name',
            'Technology Type': 'technology_type',
            'Storage Type': 'storage_type',
            'Installed Capacity (MWelec)': 'capacity_mw',
            'Development Status': 'status',
            'Development Status (short)': 'status_short',
            'Operator (or Applicant)': 'operator',
            'Address': 'address',
            'County': 'county',
            'Region': 'region',
            'Country': 'country',
            'Post Code': 'postcode',
            'X-coordinate': 'x',
            'Y-coordinate': 'y',
            'Planning Authority': 'planning_authority',
            'Planning Permission Granted': 'planning_granted',
            'Operational': 'operational_date',
        }
        
        df = df.rename(columns=column_mapping)
        cols_to_keep = [col for col in column_mapping.values() if col in df.columns]
        df = df[cols_to_keep]
        
        # Convert coordinates
        df['x'] = pd.to_numeric(df['x'], errors='coerce')
        df['y'] = pd.to_numeric(df['y'], errors='coerce')
        
        valid_coords = df['x'].notna() & df['y'].notna()
        logger.info(f"Removed {(~valid_coords).sum()} records without valid coordinates")
        df = df[valid_coords].copy()
        
        # Convert to lat/lon
        from pyproj import Transformer
        transformer = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
        lons, lats = transformer.transform(df['x'].values, df['y'].values)
        df['lon'] = lons
        df['lat'] = lats
        
        # Clean capacity
        df['capacity_mw'] = pd.to_numeric(df['capacity_mw'], errors='coerce')
        
        # Parse dates
        if 'planning_granted' in df.columns:
            df['planning_granted'] = pd.to_datetime(df['planning_granted'], format='%d/%m/%Y', errors='coerce')
        if 'operational_date' in df.columns:
            df['operational_date'] = pd.to_datetime(df['operational_date'], format='%d/%m/%Y', errors='coerce')
        
        logger.info(f"Successfully fetched {len(df)} {storage_type} storage projects from REPD")
        logger.info(f"  - Technology types: {df['technology_type'].value_counts().head(10).to_dict()}")
        logger.info(f"  - Total capacity: {df['capacity_mw'].sum():.1f} MW")
        logger.info(f"  - Operational: {(df['status_short'] == 'Operational').sum()} projects")
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached REPD storage data to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch REPD storage data: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return None


def fetch_repd_renewable_assets(cache_dir: Path = None, cache_days: int = 90, status_filter: list = None) -> pd.DataFrame:
    """
    Fetch operational and pipeline renewable energy assets from REPD.
    
    This function retrieves existing renewable energy projects (operational, under construction,
    or with planning permission) to represent the current and near-term asset base.
    
    Parameters:
    -----------
    cache_dir : Path, optional
        Directory to cache the downloaded data
    cache_days : int, default=90
        Number of days to cache the data before re-fetching
    status_filter : list, optional
        List of status values to include. Default: ['Operational', 'Under Construction', 'Awaiting Construction']
    
    Returns:
    --------
    pd.DataFrame or None
        DataFrame containing renewable assets with:
        - ref_id, site_name, technology_type, capacity_mw
        - status, operator, lat, lon
        - planning_granted, operational_date
    """
    logger.info("Fetching REPD renewable assets from gov.uk...")
    
    if status_filter is None:
        status_filter = ['Operational', 'Under Construction', 'Awaiting Construction']
    
    # Check cache
    cache_file = None
    if cache_dir:
        cache_file = cache_dir / 'repd_renewable_assets.parquet'
        if cache_file.exists():
            cache_age = (datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)).days
            if cache_age < cache_days:
                logger.info(f"Loading REPD renewable assets from cache: {cache_file}")
                df = pd.read_parquet(cache_file)
                logger.info(f"Loaded {len(df)} renewable assets from cache (age: {cache_age} days)")
                return df
    
    try:
        # Scrape the latest REPD CSV URL
        response = requests.get(
            'https://www.gov.uk/government/publications/renewable-energy-planning-database-monthly-extract',
            timeout=30
        )
        response.raise_for_status()
        
        import re
        csv_urls = re.findall(r'href="(https://assets\.publishing\.service\.gov\.uk/media/[^"]+\.csv)"', response.text)
        if not csv_urls:
            logger.error("Could not find REPD CSV download link")
            return None
        
        csv_url = csv_urls[0]
        
        # Download and parse CSV
        logger.info("Downloading REPD data...")
        df = pd.read_csv(csv_url, low_memory=False, encoding='latin1')
        logger.info(f"Downloaded {len(df)} total REPD records")
        
        # Filter for renewable energy technologies (exclude hydrogen, battery storage handled separately)
        renewable_techs = [
            'Wind Onshore', 'Wind Offshore', 'Solar Photovoltaics',
            'Biomass', 'Anaerobic Digestion', 'EfW', 'Landfill Gas',
            'Sewage Sludge Digestion', 'Hydro', 'Wave', 'Tidal',
            'Geothermal'
        ]
        
        # Create mask for renewable technologies
        tech_mask = df['Technology Type'].str.contains('|'.join(renewable_techs), case=False, na=False, regex=True)
        
        # Exclude battery/storage and hydrogen (handled in other modules)
        exclude_mask = df['Technology Type'].str.contains('Battery|Storage|Hydrogen|Fuel Cell', case=False, na=False, regex=True)
        
        # Filter by development status
        status_mask = df['Development Status (short)'].isin(status_filter)
        
        # Combined filter
        df = df[tech_mask & ~exclude_mask & status_mask].copy()
        logger.info(f"Filtered to {len(df)} renewable assets ({', '.join(status_filter)})")
        
        if len(df) == 0:
            logger.warning("No renewable assets found in REPD")
            return None
        
        # Standardize column names
        column_mapping = {
            'Ref ID': 'ref_id',
            'Site Name': 'site_name',
            'Technology Type': 'technology_type',
            'Installed Capacity (MWelec)': 'capacity_mw',
            'Development Status': 'status',
            'Development Status (short)': 'status_short',
            'Operator (or Applicant)': 'operator',
            'Address': 'address',
            'County': 'county',
            'Region': 'region',
            'Country': 'country',
            'Post Code': 'postcode',
            'X-coordinate': 'x',
            'Y-coordinate': 'y',
            'Planning Permission Granted': 'planning_granted',
            'Operational': 'operational_date',
            'No. of Turbines': 'num_turbines',
            'CfD Capacity (MW)': 'cfd_capacity',
        }
        
        df = df.rename(columns=column_mapping)
        cols_to_keep = [col for col in column_mapping.values() if col in df.columns]
        df = df[cols_to_keep]
        
        # Convert coordinates
        df['x'] = pd.to_numeric(df['x'], errors='coerce')
        df['y'] = pd.to_numeric(df['y'], errors='coerce')
        
        valid_coords = df['x'].notna() & df['y'].notna()
        logger.info(f"Removed {(~valid_coords).sum()} records without valid coordinates")
        df = df[valid_coords].copy()
        
        # Convert to lat/lon
        from pyproj import Transformer
        transformer = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)
        lons, lats = transformer.transform(df['x'].values, df['y'].values)
        df['lon'] = lons
        df['lat'] = lats
        
        # Clean capacity
        df['capacity_mw'] = pd.to_numeric(df['capacity_mw'], errors='coerce')
        
        # Parse dates
        if 'planning_granted' in df.columns:
            df['planning_granted'] = pd.to_datetime(df['planning_granted'], format='%d/%m/%Y', errors='coerce')
        if 'operational_date' in df.columns:
            df['operational_date'] = pd.to_datetime(df['operational_date'], format='%d/%m/%Y', errors='coerce')
        
        logger.info(f"Successfully fetched {len(df)} renewable assets from REPD")
        logger.info(f"  - Technology types: {df['technology_type'].value_counts().head(10).to_dict()}")
        logger.info(f"  - Status breakdown: {df['status_short'].value_counts().to_dict()}")
        logger.info(f"  - Total capacity: {df['capacity_mw'].sum():.1f} MW")
        logger.info(f"  - Operational: {(df['status_short'] == 'Operational').sum()} projects")
        
        # Cache result
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cache_file)
            logger.info(f"Cached REPD renewable assets to {cache_file}")
        
        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch REPD renewable assets: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return None
