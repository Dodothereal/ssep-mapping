"""
SSEP Suitability Scoring Module
Multi-criteria analysis for technology suitability scoring
"""

import logging
from pathlib import Path
from typing import Optional, Dict, List, Tuple
import numpy as np

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger
)


def normalize_feature(
    values: np.ndarray,
    direction: str = 'higher_better',
    method: str = 'minmax'
) -> np.ndarray:
    """
    Normalize feature values to 0-100 scale.
    
    Parameters
    ----------
    values : array
        Raw feature values
    direction : str
        'higher_better' or 'lower_better'
    method : str
        'minmax' for min-max scaling
    
    Returns
    -------
    normalized : array
        Normalized values (0-100)
    """
    values = np.array(values, dtype=float)
    
    # Handle NaN
    valid_mask = ~np.isnan(values)
    if not valid_mask.any():
        return np.full_like(values, 50.0)
    
    v_min = np.nanmin(values)
    v_max = np.nanmax(values)
    
    if v_max == v_min:
        normalized = np.full_like(values, 50.0)
    else:
        normalized = (values - v_min) / (v_max - v_min) * 100
    
    if direction == 'lower_better':
        normalized = 100 - normalized
    
    return normalized


def calculate_suitability_score(
    feature_store: 'pd.DataFrame',
    tech: str,
    config: Optional[dict] = None
) -> Tuple['pd.DataFrame', 'pd.DataFrame']:
    """
    Calculate suitability score for a single technology.
    
    Parameters
    ----------
    feature_store : DataFrame
        Zone-level features
    tech : str
        Technology identifier
    config : dict, optional
        Configuration with weights
    
    Returns
    -------
    scores : DataFrame
        Suitability scores by zone
    reasons : DataFrame
        Top drivers for each zone
    """
    if not HAS_PANDAS:
        raise ImportError("pandas required")
    
    if config is None:
        config = load_config()
    
    weights = config['scoring_weights'].get(tech, {})
    tech_config = config['technologies'].get(tech, {})
    
    # Define feature mappings for each scoring component
    feature_mappings = {
        'wind_resource': ('wind_mean_ms', 'higher_better'),
        'solar_resource': ('solar_mean_kwh_m2', 'higher_better'),
        'distance_to_grid': ('dist_to_nearest_substation_km', 'lower_better'),
        'constraint_absence': ('pct_hard_exclusion', 'lower_better'),
        'land_availability': ('pct_constrained', 'lower_better'),
        'grid_strength': ('grid_access_index', 'higher_better'),
        'settlement_buffer': ('pct_constrained', 'lower_better'),  # Proxy
        'water_depth_suitability': ('is_offshore', 'custom'),  # Special handling
        'coastal_access': ('is_offshore', 'custom'),
        'seabed_suitability': ('is_offshore', 'custom'),
        'geological_suitability': ('area_km2', 'higher_better'),  # Proxy
        'cooling_water_access': ('is_offshore', 'custom'),
        'seismic_stability': ('area_km2', 'higher_better'),  # Proxy (assume stable)
        'co2_storage_proximity': ('is_offshore', 'custom'),  # Proxy
        'industrial_cluster': ('demand_gwh_2030', 'higher_better'),  # Proxy
        'renewable_resource': ('wind_mean_ms', 'higher_better'),  # Proxy
        'water_availability': ('area_km2', 'higher_better'),  # Proxy
        'h2_demand_proximity': ('demand_gwh_2030', 'higher_better'),  # Proxy
        'connectivity_index': ('grid_access_index', 'higher_better'),
    }
    
    # Calculate component scores
    component_scores = {}
    zone_ids = feature_store['zone_id'].values
    n_zones = len(zone_ids)
    
    for component, weight in weights.items():
        if weight == 0:
            continue
        
        if component in feature_mappings:
            feature_name, direction = feature_mappings[component]
            
            if direction == 'custom':
                # Handle special cases
                if component == 'water_depth_suitability':
                    # Offshore zones get higher scores for offshore wind
                    if tech in ['offshore_wind_fixed', 'offshore_wind_floating']:
                        scores = np.where(feature_store['is_offshore'], 80, 20)
                    else:
                        scores = np.where(feature_store['is_offshore'], 20, 80)
                elif component == 'coastal_access':
                    # Coastal zones (simplified - based on x coordinate or offshore flag)
                    scores = np.where(feature_store['is_offshore'] | 
                                     (feature_store['centroid_x'] > 500000), 80, 30)
                elif component == 'seabed_suitability':
                    scores = np.where(feature_store['is_offshore'], 70, 30)
                elif component == 'cooling_water_access':
                    # Coastal zones get higher scores for nuclear
                    scores = np.where(feature_store['is_offshore'] | 
                                     (feature_store['centroid_x'] > 500000), 80, 40)
                elif component == 'co2_storage_proximity':
                    # Offshore/coastal for CCUS
                    scores = np.where(feature_store['is_offshore'] | 
                                     (feature_store['centroid_x'] > 450000), 75, 35)
                else:
                    scores = np.full(n_zones, 50.0)
            else:
                if feature_name in feature_store.columns:
                    scores = normalize_feature(
                        feature_store[feature_name].values,
                        direction
                    )
                else:
                    # Missing feature - use neutral score
                    scores = np.full(n_zones, 50.0)
            
            component_scores[component] = scores
    
    # Calculate weighted total
    total_scores = np.zeros(n_zones)
    total_weight = 0
    
    for component, weight in weights.items():
        if component in component_scores:
            total_scores += weight * component_scores[component]
            total_weight += weight
    
    if total_weight > 0:
        total_scores /= total_weight
    
    # Apply hard exclusions
    if tech_config.get('geography') == 'offshore':
        # Zero score for onshore zones
        total_scores = np.where(feature_store['is_offshore'], total_scores, 0)
    elif tech_config.get('geography') == 'onshore':
        # Zero score for offshore zones
        total_scores = np.where(~feature_store['is_offshore'], total_scores, 0)
    
    # Apply constraint exclusions
    hard_exclusion_mask = feature_store['pct_hard_exclusion'] > 50
    total_scores[hard_exclusion_mask] *= 0.5  # Penalize heavily constrained zones
    
    # Create scores DataFrame
    scores_df = pd.DataFrame({
        'zone_id': zone_ids,
        'technology': tech,
        'suitability_score': np.round(total_scores, 2)
    })
    
    # Create reasons DataFrame (top 3 drivers per zone)
    reasons_records = []
    for i, zone_id in enumerate(zone_ids):
        if total_scores[i] > 0:
            # Get component contributions
            contributions = []
            for component, weight in weights.items():
                if component in component_scores:
                    contrib = weight * component_scores[component][i]
                    contributions.append((component, contrib, component_scores[component][i]))
            
            # Sort by contribution
            contributions.sort(key=lambda x: x[1], reverse=True)
            
            # Top 3 drivers
            top_drivers = contributions[:3] if len(contributions) >= 3 else contributions
            
            reasons_records.append({
                'zone_id': zone_id,
                'technology': tech,
                'driver_1': top_drivers[0][0] if len(top_drivers) > 0 else None,
                'driver_1_score': top_drivers[0][2] if len(top_drivers) > 0 else None,
                'driver_2': top_drivers[1][0] if len(top_drivers) > 1 else None,
                'driver_2_score': top_drivers[1][2] if len(top_drivers) > 1 else None,
                'driver_3': top_drivers[2][0] if len(top_drivers) > 2 else None,
                'driver_3_score': top_drivers[2][2] if len(top_drivers) > 2 else None,
            })
    
    reasons_df = pd.DataFrame(reasons_records)
    
    return scores_df, reasons_df


def calculate_all_suitability_scores(
    feature_store: 'pd.DataFrame',
    config: Optional[dict] = None
) -> Tuple['pd.DataFrame', 'pd.DataFrame']:
    """
    Calculate suitability scores for all technologies.
    
    Returns
    -------
    all_scores : DataFrame
        Suitability scores for all zones and technologies
    all_reasons : DataFrame
        Top drivers for all zones and technologies
    """
    if config is None:
        config = load_config()
    
    technologies = config['technologies']
    
    all_scores = []
    all_reasons = []
    
    for tech, tech_config in technologies.items():
        if tech_config.get('enabled', True):
            logger.info(f"Calculating suitability for {tech}")
            scores, reasons = calculate_suitability_score(feature_store, tech, config)
            all_scores.append(scores)
            if len(reasons) > 0:
                all_reasons.append(reasons)
    
    scores_df = pd.concat(all_scores, ignore_index=True)
    reasons_df = pd.concat(all_reasons, ignore_index=True) if all_reasons else pd.DataFrame()
    
    logger.info(f"Calculated suitability for {len(technologies)} technologies")
    
    return scores_df, reasons_df


def pivot_scores_wide(scores: 'pd.DataFrame') -> 'pd.DataFrame':
    """Pivot scores to wide format (one row per zone, columns per tech)."""
    return scores.pivot(
        index='zone_id',
        columns='technology',
        values='suitability_score'
    ).reset_index()


if __name__ == '__main__':
    # Test with synthetic data
    from ..features.feature_store import build_feature_store
    
    feature_store = build_feature_store()
    scores, reasons = calculate_all_suitability_scores(feature_store)
    
    print("Scores sample:")
    print(scores.head(20))
    print("\nReasons sample:")
    print(reasons.head(10))
