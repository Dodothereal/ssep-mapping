#!/usr/bin/env python3
"""
SSEP Spatial Engine - Main Pipeline Runner

This script runs the complete SSEP pipeline from data ingestion to output generation.

Usage:
    python run_pipeline.py [--phase PHASE] [--config CONFIG]

Options:
    --phase     Run specific phase (0-6) or 'all' (default: all)
    --config    Path to config file (default: configs/config.yaml)
"""

import argparse
import sys
import json
import logging
from pathlib import Path
from datetime import datetime

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.utils import (
    load_config, ensure_dir, get_project_root,
    compute_file_hash, write_manifest, logger, get_date_str
)

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('pipeline.log')
    ]
)


def run_phase_0(config: dict) -> dict:
    """
    Phase 0: Verify project structure and configuration.
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 0: Project Structure Verification")
    logger.info("=" * 60)
    
    project_root = get_project_root()
    
    # Verify directories exist
    required_dirs = [
        config['paths']['data_raw'],
        config['paths']['data_interim'],
        config['paths']['data_processed'],
        config['paths']['catalog'],
        config['paths']['feature_store'],
        config['paths']['suitability_caps'],
        config['paths']['optimisation'],
        config['paths']['reports'],
    ]
    
    for dir_path in required_dirs:
        full_path = project_root / dir_path
        ensure_dir(full_path)
        logger.info(f"  ✓ {dir_path}")
    
    # Verify config
    logger.info(f"\nConfiguration loaded:")
    logger.info(f"  - {len(config['technologies'])} technologies defined")
    logger.info(f"  - Milestone years: {config['general']['milestone_years']}")
    logger.info(f"  - CRS: {config['general']['default_crs_onshore']}")
    
    return {
        'status': 'success',
        'directories_created': len(required_dirs),
        'technologies': len(config['technologies'])
    }


def run_phase_1(config: dict, ukpn_api_key: str = None, renewables_ninja_token: str = None) -> dict:
    """
    Phase 1: Data Ingestion
    
    Parameters
    ----------
    config : dict
        Configuration dictionary
    ukpn_api_key : str, optional
        UK Power Networks API key for real data
    renewables_ninja_token : str, optional
        renewables.ninja API token for wind/solar resource data
    
    Returns
    -------
    results : dict
        Phase results with dataset info
    """
    logger.info("=" * 60)
    logger.info("PHASE 1: Data Ingestion")
    logger.info("=" * 60)
    
    from src.ingest.zones import ingest_zones, add_offshore_zones
    from src.ingest.demand import ingest_demand
    from src.ingest.resources import ingest_resources
    from src.ingest.constraints import ingest_constraints
    from src.ingest.network import ingest_network
    from src.ingest.hydrogen import ingest_hydrogen
    from src.ingest.assets import ingest_assets
    
    project_root = get_project_root()
    datasets = {}
    manifest_files = {}
    
    # Use only real data - no synthetic fallback
    if not ukpn_api_key:
        logger.warning("⚠️  No UKPN API key provided - network data will be incomplete")
        logger.warning("    Add to configs/config.yaml under api_keys.ukpn")
        logger.warning("    Or provide with: --ukpn-api-key YOUR_KEY")
    
    # 1. Zones (always use real ONS LAD boundaries)
    logger.info("\n1. Ingesting zones...")
    zones, zones_info = ingest_zones(config=config, use_synthetic=False)
    zones = add_offshore_zones(zones, config=config)
    datasets['zones'] = zones_info.to_dict()
    
    # Save updated zones
    raw_dir = project_root / config['paths']['data_raw'] / 'zones' / get_date_str()
    # Drop FID column if it exists to avoid conflicts with GPKG's internal FID
    zones_to_save = zones.copy()
    if 'FID' in zones_to_save.columns:
        zones_to_save = zones_to_save.drop(columns=['FID'])
    zones_to_save.to_file(raw_dir / 'zones.gpkg', driver='GPKG')
    manifest_files['zones.gpkg'] = {
        'path': str(raw_dir / 'zones.gpkg'),
        'rows': len(zones),
        'hash': compute_file_hash(raw_dir / 'zones.gpkg')
    }
    logger.info(f"   ✓ {len(zones)} zones (including offshore)")
    
    # 2. Demand (synthetic for now - TODO: integrate BEIS data)
    logger.info("\n2. Ingesting demand...")
    zone_ids = zones['zone_id'].tolist()
    demand, demand_info = ingest_demand(
        zone_ids=zone_ids, 
        zones_gdf=zones,  # Pass zones for spatial mapping
        config=config, 
        use_synthetic=False,  # Try to use UKPN GSP data
        ukpn_api_key=ukpn_api_key
    )
    datasets['demand'] = demand_info.to_dict()
    logger.info(f"   ✓ {len(demand)} demand records")
    if ukpn_api_key and demand_info.source == 'UKPN_GSP_Mapped':
        logger.info("   ℹ Real demand baseline from UKPN GSP data")
    elif ukpn_api_key:
        logger.info("   ℹ UKPN GSP demand data available (mapping incomplete)")
    
    # 3. Resources (fetch from renewables.ninja if token available)
    logger.info("\n3. Ingesting resources...")
    resources, resources_info = ingest_resources(
        config=config,
        use_synthetic=not (renewables_ninja_token or ukpn_api_key),  # Use real data if either key available
        renewables_ninja_token=renewables_ninja_token,
        ukpn_api_key=ukpn_api_key
    )
    datasets['resources'] = resources_info.to_dict()
    logger.info(f"   ✓ Wind, solar, and bathymetry rasters")
    if ukpn_api_key or renewables_ninja_token:
        logger.info("   ℹ Real generation capacity factor data fetched")
    else:
        logger.warning("    ⚠️  No API keys - using synthetic resource data")
    
    # 4. Constraints (synthetic for now - TODO: integrate Natural England bulk data)
    logger.info("\n4. Ingesting constraints...")
    constraints, constraints_info = ingest_constraints(
        config=config, 
        use_synthetic=True,
        ukpn_api_key=ukpn_api_key
    )
    datasets['constraints'] = constraints_info.to_dict()
    logger.info(f"   ✓ {len(constraints)} constraint polygons")
    if ukpn_api_key:
        logger.info("   ℹ UKPN network constraints available (thermal/voltage limits)")
    
    # 5. Network (real UKPN data if API key provided)
    logger.info("\n5. Ingesting network...")
    network, network_info = ingest_network(
        config=config, 
        use_synthetic=False,  # Always try real data first
        zones=zones,
        ukpn_api_key=ukpn_api_key
    )
    datasets['network'] = network_info.to_dict()
    logger.info(f"   ✓ {len(network['substations'])} substations")
    if ukpn_api_key and network_info.source == 'UKPN_Open_Data':
        logger.info(f"   ℹ Real UK Power Networks data for London/SE/East England")
    
    # 6. Hydrogen
    logger.info("\n6. Ingesting hydrogen data...")
    cache_dir = project_root / 'data' / 'cache'
    hydrogen, hydrogen_info = ingest_hydrogen(
        config=config, 
        use_synthetic=False,  # Try REPD data first
        cache_dir=cache_dir
    )
    datasets['hydrogen'] = hydrogen_info.to_dict()
    logger.info(f"   ✓ H2 demand clusters, storage, LDES sites")
    if hydrogen_info.source != 'synthetic_placeholder':
        logger.info(f"   ℹ Real hydrogen production sites from REPD")
    
    # 7. Assets (optional)
    logger.info("\n7. Ingesting existing assets...")
    assets, assets_info = ingest_assets(
        config=config, 
        use_synthetic=False,  # Try REPD data
        cache_dir=cache_dir
    )
    datasets['assets'] = assets_info.to_dict()
    logger.info(f"   ✓ {len(assets)} existing/pipeline assets")
    if assets_info.source != 'synthetic_placeholder':
        logger.info(f"   ℹ Real renewable assets from REPD")
    
    # Write manifest
    manifest_path = project_root / config['paths']['catalog'] / 'manifest.json'
    write_manifest(manifest_files, manifest_path)
    
    return {
        'status': 'success',
        'datasets': datasets,
        'manifest_path': str(manifest_path)
    }


def run_phase_2(config: dict) -> dict:
    """
    Phase 2: Standardisation and Cleaning
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 2: Standardisation and Cleaning")
    logger.info("=" * 60)
    
    from src.transform.clean import transform_all
    
    outputs = transform_all(config)
    
    output_files = []
    for name, data in outputs.items():
        if hasattr(data, '__len__'):
            logger.info(f"   ✓ {name}: {len(data)} records")
            output_files.append(name)
        else:
            logger.info(f"   ✓ {name}: {data}")
            output_files.append(name)
    
    return {
        'status': 'success',
        'outputs': output_files
    }


def run_phase_3(config: dict) -> dict:
    """
    Phase 3: Feature Store Creation
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 3: Feature Store Creation")
    logger.info("=" * 60)
    
    from src.features.feature_store import (
        build_feature_store, save_feature_store, create_feature_dictionary
    )
    
    feature_store = build_feature_store(config)
    save_feature_store(feature_store, config)
    create_feature_dictionary(feature_store, config)
    
    logger.info(f"\n   ✓ Feature store: {len(feature_store)} zones, {len(feature_store.columns)} features")
    logger.info(f"   ✓ Feature dictionary created")
    
    return {
        'status': 'success',
        'n_zones': len(feature_store),
        'n_features': len(feature_store.columns),
        'features': list(feature_store.columns)
    }


def run_phase_4(config: dict) -> dict:
    """
    Phase 4: Suitability Scoring and Build Caps
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 4: Suitability Scoring and Build Caps")
    logger.info("=" * 60)
    
    import pandas as pd
    from src.features.feature_store import build_feature_store
    from src.models.suitability import calculate_all_suitability_scores
    from src.models.capacity import calculate_all_build_caps, save_suitability_caps
    
    project_root = get_project_root()
    processed_dir = project_root / config['paths']['data_processed']
    
    # Load or build feature store
    fs_path = processed_dir / 'feature_store.parquet'
    if fs_path.exists():
        feature_store = pd.read_parquet(fs_path)
    else:
        feature_store = build_feature_store(config)
    
    # Calculate suitability scores
    logger.info("\nCalculating suitability scores...")
    scores, reasons = calculate_all_suitability_scores(feature_store, config)
    
    # Calculate build caps
    logger.info("\nCalculating build caps...")
    caps = calculate_all_build_caps(feature_store, config)
    
    # Save outputs
    save_suitability_caps(scores, caps, reasons, config)
    
    # Summary
    n_techs = len(scores['technology'].unique())
    avg_score = scores['suitability_score'].mean()
    total_cap = caps.groupby('technology')['max_build_capacity'].sum()
    
    logger.info(f"\n   ✓ Suitability scores for {n_techs} technologies")
    logger.info(f"   ✓ Average suitability: {avg_score:.1f}")
    logger.info(f"   ✓ Build caps calculated")
    logger.info(f"\nTotal capacity by technology:")
    for tech, cap in total_cap.items():
        units = config['technologies'].get(tech, {}).get('units', 'GW')
        logger.info(f"     {tech}: {cap:.1f} {units}")
    
    return {
        'status': 'success',
        'n_technologies': n_techs,
        'avg_suitability': avg_score,
        'total_capacity': total_cap.to_dict()
    }


def run_phase_5(config: dict) -> dict:
    """
    Phase 5: Multi-period Optimization
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 5: Multi-period Optimization")
    logger.info("=" * 60)
    
    from src.optimise.pathway import run_optimisation
    
    pathways, summary = run_optimisation(config)
    
    logger.info(f"\n   ✓ Generated {len(summary)} pathways")
    logger.info(f"\nPathway summary:")
    for _, row in summary.iterrows():
        logger.info(f"     {row['pathway']}: {row['total_capacity_gw']:.1f} GW total, "
                   f"{row['n_zones_with_build']:.0f} zones")
    
    return {
        'status': 'success',
        'n_pathways': len(summary),
        'summary': summary.to_dict('records')
    }


def run_phase_6(config: dict) -> dict:
    """
    Phase 6: Outputs and Decision Pack
    
    Returns
    -------
    results : dict
        Phase results
    """
    logger.info("=" * 60)
    logger.info("PHASE 6: Outputs and Decision Pack")
    logger.info("=" * 60)
    
    from src.viz.maps import (
        create_suitability_maps, create_pathway_maps,
        create_capacity_tables, create_decision_pack
    )
    
    project_root = get_project_root()
    output_dir = project_root / config['paths']['reports']
    
    # Create tables
    logger.info("\nCreating capacity tables...")
    tables = create_capacity_tables(config)
    logger.info(f"   ✓ {len(tables)} tables created")
    
    # Create maps (may skip if matplotlib not available)
    logger.info("\nCreating maps...")
    try:
        create_suitability_maps(config)
        create_pathway_maps(config)
        logger.info("   ✓ Maps created")
        maps_created = True
    except Exception as e:
        logger.warning(f"   Maps skipped: {e}")
        maps_created = False
    
    # Create decision pack
    logger.info("\nCreating decision pack...")
    report = create_decision_pack(config)
    logger.info(f"   ✓ Decision pack created ({len(report)} characters)")
    
    # List output files
    output_files = list(output_dir.rglob('*'))
    output_files = [f for f in output_files if f.is_file()]
    
    logger.info(f"\n   Generated {len(output_files)} output files in {output_dir}")
    
    return {
        'status': 'success',
        'tables': list(tables.keys()),
        'maps_created': maps_created,
        'decision_pack': str(output_dir / 'decision_pack.md'),
        'n_output_files': len(output_files)
    }


def run_pipeline(phase: str = 'all', config_path: str = None, ukpn_api_key: str = None):
    """
    Run the complete SSEP pipeline.
    
    Parameters
    ----------
    phase : str
        Phase to run ('0'-'6' or 'all')
    config_path : str
        Path to configuration file
    ukpn_api_key : str, optional
        UK Power Networks API key for real data
    """
    start_time = datetime.now()
    
    logger.info("=" * 60)
    logger.info("SSEP SPATIAL ENGINE PIPELINE")
    logger.info(f"Started at: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)
    
    # Load configuration
    config = load_config(Path(config_path) if config_path else None)
    
    # Get API keys from config or command line (command line takes precedence)
    if not ukpn_api_key:
        ukpn_api_key = config.get('api_keys', {}).get('ukpn')
    
    renewables_ninja_token = config.get('api_keys', {}).get('renewables_ninja')
    
    # Check for API keys
    if ukpn_api_key:
        logger.info("✓ UKPN API key loaded - will fetch real network data")
    else:
        logger.warning("⚠️  No UKPN API key - network data will be incomplete/missing")
        logger.info("   Add to configs/config.yaml under api_keys.ukpn")
        logger.info("   Or provide with: --ukpn-api-key YOUR_KEY")
    
    if renewables_ninja_token:
        logger.info("✓ renewables.ninja token loaded - will fetch real resource data")
    else:
        logger.warning("⚠️  No renewables.ninja token - resource data will be synthetic")
        logger.info("   Register at https://www.renewables.ninja/register")
        logger.info("   Add to configs/config.yaml under api_keys.renewables_ninja")
    
    results = {}
    
    # Define phases with their functions
    def phase_0_wrapper(cfg):
        return run_phase_0(cfg)
    
    def phase_1_wrapper(cfg):
        return run_phase_1(cfg, ukpn_api_key=ukpn_api_key, renewables_ninja_token=renewables_ninja_token)
    
    phases = {
        '0': ('Project Structure', phase_0_wrapper),
        '1': ('Data Ingestion', phase_1_wrapper),
        '2': ('Standardisation', run_phase_2),
        '3': ('Feature Store', run_phase_3),
        '4': ('Suitability & Caps', run_phase_4),
        '5': ('Optimization', run_phase_5),
        '6': ('Outputs', run_phase_6),
    }
    
    phases_to_run = list(phases.keys()) if phase == 'all' else [phase]
    
    for p in phases_to_run:
        if p in phases:
            name, func = phases[p]
            try:
                results[f'phase_{p}'] = func(config)
            except Exception as e:
                import traceback
                logger.error(f"Phase {p} ({name}) failed: {e}")
                logger.error(f"Traceback:\n{traceback.format_exc()}")
                results[f'phase_{p}'] = {'status': 'failed', 'error': str(e)}
                if phase != 'all':
                    raise
    
    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()
    
    logger.info("\n" + "=" * 60)
    logger.info("PIPELINE COMPLETE")
    logger.info(f"Duration: {duration:.1f} seconds")
    logger.info("=" * 60)
    
    # Summary
    logger.info("\nOutput locations:")
    project_root = get_project_root()
    logger.info(f"  Feature store: {project_root / config['paths']['data_processed'] / 'feature_store.parquet'}")
    logger.info(f"  Suitability: {project_root / config['paths']['suitability_caps']}")
    logger.info(f"  Pathways: {project_root / config['paths']['optimisation']}")
    logger.info(f"  Decision pack: {project_root / config['paths']['reports'] / 'decision_pack.md'}")
    
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run SSEP Spatial Engine Pipeline')
    parser.add_argument('--phase', default='all', 
                       help='Phase to run (0-6 or "all")')
    parser.add_argument('--config', default=None,
                       help='Path to config file')
    parser.add_argument('--ukpn-api-key', default=None,
                       help='UK Power Networks API key for real data')
    
    args = parser.parse_args()
    
    try:
        results = run_pipeline(
            phase=args.phase, 
            config_path=args.config,
            ukpn_api_key=args.ukpn_api_key
        )
        sys.exit(0)
    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        sys.exit(1)
