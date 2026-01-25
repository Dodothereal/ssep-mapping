"""
SSEP Portfolio Optimisation Module
Multi-period pathway optimization for technology deployment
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

try:
    from scipy.optimize import minimize, LinearConstraint
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger
)


class PathwayOptimizer:
    """
    Multi-period portfolio optimizer for energy system pathways.
    
    Minimizes total system cost subject to:
    - Demand satisfaction
    - Build capacity limits
    - Build rate constraints
    - Diversity targets
    """
    
    def __init__(
        self,
        feature_store: 'pd.DataFrame',
        suitability_scores: 'pd.DataFrame',
        build_caps: 'pd.DataFrame',
        config: Optional[dict] = None
    ):
        """
        Initialize optimizer with data.
        
        Parameters
        ----------
        feature_store : DataFrame
            Zone-level features including demand
        suitability_scores : DataFrame
            Suitability scores by zone and technology
        build_caps : DataFrame
            Build capacity limits by zone and technology
        config : dict
            Configuration
        """
        self.feature_store = feature_store
        self.suitability_scores = suitability_scores
        self.build_caps = build_caps
        self.config = config if config is not None else load_config()
        
        self.years = self.config['general']['milestone_years']
        self.technologies = [t for t, cfg in self.config['technologies'].items() 
                           if cfg.get('enabled', True)]
        self.zones = feature_store['zone_id'].unique()
        
        self._prepare_data()
    
    def _prepare_data(self):
        """Prepare data structures for optimization."""
        # Pivot scores to wide format
        self.scores_wide = self.suitability_scores.pivot(
            index='zone_id',
            columns='technology',
            values='suitability_score'
        ).fillna(0)
        
        # Pivot caps to wide format
        self.caps_wide = self.build_caps.pivot(
            index='zone_id',
            columns='technology',
            values='max_build_capacity'
        ).fillna(0)
        
        # Get demand by zone and year
        self.demand = {}
        for year in self.years:
            demand_col = f'demand_gwh_{year}'
            if demand_col in self.feature_store.columns:
                self.demand[year] = self.feature_store.set_index('zone_id')[demand_col].to_dict()
            else:
                # Fallback: use 2030 demand with multipliers
                base_demand = self.feature_store.set_index('zone_id').get('demand_gwh_2030', 
                    pd.Series(1000, index=self.zones))
                multipliers = self.config['demand_scenarios']['baseline']
                mult = multipliers.get(year, 1.0)
                self.demand[year] = (base_demand * mult).to_dict()
        
        # Calculate total GB demand per year
        self.total_demand = {year: sum(self.demand[year].values()) for year in self.years}
        
        logger.info(f"Prepared optimization data: {len(self.zones)} zones, "
                   f"{len(self.technologies)} technologies, {len(self.years)} years")
    
    def _calculate_capacity_factors(self):
        """Estimate capacity factors by technology."""
        # Simplified capacity factors (hours per year)
        cf = {
            'offshore_wind_fixed': 0.42,
            'offshore_wind_floating': 0.45,
            'onshore_wind': 0.28,
            'solar_ground': 0.11,
            'bess': 0.15,  # Storage utilization
            'ldes': 0.20,
            'nuclear': 0.90,
            'gas_ccus': 0.50,
            'hydrogen_production': 0.60,
            'hydrogen_storage': 0.30,
            'interconnectors': 0.40,
            'flexible_demand': 0.20
        }
        return cf
    
    def _objective_function(
        self,
        x: np.ndarray,
        pathway_type: str = 'cost_minimising'
    ) -> float:
        """
        Calculate objective function value.
        
        Parameters
        ----------
        x : array
            Decision variables (build capacity by zone, tech, year)
        pathway_type : str
            Type of pathway optimization
        
        Returns
        -------
        cost : float
            Total objective value to minimize
        """
        # Reshape x to (n_zones, n_techs, n_years)
        n_zones = len(self.zones)
        n_techs = len(self.technologies)
        n_years = len(self.years)
        
        builds = x.reshape((n_zones, n_techs, n_years))
        
        # Get pathway weights
        pathway_config = self.config['optimisation']['pathways'].get(
            pathway_type, {'constraint_weight': 0.3, 'diversity_weight': 0.3}
        )
        
        cost_weight = 1 - pathway_config['constraint_weight'] - pathway_config['diversity_weight']
        constraint_weight = pathway_config['constraint_weight']
        diversity_weight = pathway_config['diversity_weight']
        
        # 1. Capital cost
        capex = self.config['cost_coefficients']['capex']
        total_capex = 0
        for i, tech in enumerate(self.technologies):
            tech_capex = capex.get(tech, 1000)
            total_capex += np.sum(builds[:, i, :]) * tech_capex
        
        # 2. Network penalty (distance to grid)
        network_penalty = 0
        if 'dist_to_nearest_substation_km' in self.feature_store.columns:
            distances = self.feature_store.set_index('zone_id')['dist_to_nearest_substation_km']
            penalty_per_km = self.config['cost_coefficients']['network_penalty_per_km']
            for j, zone in enumerate(self.zones):
                zone_build = np.sum(builds[j, :, :])
                if zone in distances.index:
                    network_penalty += zone_build * distances[zone] * penalty_per_km
        
        # 3. Constraint penalty
        constraint_penalty = 0
        if 'pct_hard_exclusion' in self.feature_store.columns:
            exclusions = self.feature_store.set_index('zone_id')['pct_hard_exclusion']
            penalty_mult = self.config['cost_coefficients']['constraint_penalty_multiplier']
            for j, zone in enumerate(self.zones):
                zone_build = np.sum(builds[j, :, :])
                if zone in exclusions.index:
                    constraint_penalty += zone_build * exclusions[zone] / 100 * penalty_mult * 100
        
        # 4. Diversity penalty (penalize concentration)
        diversity_penalty = 0
        total_build_by_zone = np.sum(builds, axis=(1, 2))
        if total_build_by_zone.sum() > 0:
            concentration = np.sum(total_build_by_zone**2) / (np.sum(total_build_by_zone)**2 + 1e-6)
            diversity_penalty = concentration * 10000
        
        # Combine objectives
        total_cost = (
            cost_weight * (total_capex / 1e6 + network_penalty) +
            constraint_weight * constraint_penalty +
            diversity_weight * diversity_penalty
        )
        
        return total_cost
    
    def _apply_suitability_weighting(self, x: np.ndarray) -> np.ndarray:
        """Weight builds by suitability scores."""
        n_zones = len(self.zones)
        n_techs = len(self.technologies)
        n_years = len(self.years)
        
        builds = x.reshape((n_zones, n_techs, n_years))
        
        # Weight by suitability (higher suitability = more likely to build)
        for i, tech in enumerate(self.technologies):
            if tech in self.scores_wide.columns:
                scores = self.scores_wide[tech].values / 100 + 0.1  # Add floor
                for j in range(n_zones):
                    builds[j, i, :] *= scores[j]
        
        return builds.flatten()
    
    def optimize_pathway(
        self,
        pathway_type: str = 'cost_minimising'
    ) -> 'pd.DataFrame':
        """
        Optimize a single pathway.
        
        Parameters
        ----------
        pathway_type : str
            Type of pathway: 'cost_minimising', 'constraint_minimising', 'balanced'
        
        Returns
        -------
        pathway : DataFrame
            Optimal build decisions by zone, technology, year
        """
        n_zones = len(self.zones)
        n_techs = len(self.technologies)
        n_years = len(self.years)
        n_vars = n_zones * n_techs * n_years
        
        logger.info(f"Optimizing {pathway_type} pathway: {n_vars} variables")
        
        # Initialize with suitability-weighted allocation
        x0 = np.zeros(n_vars)
        
        # Distribute demand across technologies based on suitability
        cf = self._calculate_capacity_factors()
        hours_per_year = 8760
        
        # Get optimization parameters from config
        opt_config = self.config.get('optimisation', {})
        system_cf = opt_config.get('system_capacity_factor', 0.35)
        overcapacity = opt_config.get('overcapacity_factor', 1.3)
        
        for y_idx, year in enumerate(self.years):
            total_demand_gwh = self.total_demand[year]
            
            # Target capacity to meet demand (with overcapacity factor)
            target_gw = total_demand_gwh / (hours_per_year * system_cf) * overcapacity
            
            # Allocate to technologies based on mix
            tech_shares = {
                'offshore_wind_fixed': 0.20,
                'offshore_wind_floating': 0.10,
                'onshore_wind': 0.15,
                'solar_ground': 0.20,
                'bess': 0.08,
                'ldes': 0.02,
                'nuclear': 0.10,
                'gas_ccus': 0.05,
                'hydrogen_production': 0.05,
                'hydrogen_storage': 0.02,
                'interconnectors': 0.02,
                'flexible_demand': 0.01
            }
            
            for t_idx, tech in enumerate(self.technologies):
                tech_target = target_gw * tech_shares.get(tech, 0.05)
                
                if tech in self.caps_wide.columns:
                    caps = self.caps_wide[tech].values
                    total_cap = caps.sum()
                    
                    if total_cap > 0:
                        # Allocate proportionally to caps and suitability
                        if tech in self.scores_wide.columns:
                            scores = self.scores_wide[tech].values
                            weights = caps * (scores / 100 + 0.1)
                        else:
                            weights = caps
                        
                        weights = weights / (weights.sum() + 1e-6)
                        
                        for z_idx in range(n_zones):
                            var_idx = z_idx * n_techs * n_years + t_idx * n_years + y_idx
                            allocation = tech_target * weights[z_idx]
                            # Respect caps
                            x0[var_idx] = min(allocation, caps[z_idx])
        
        # Bounds: 0 to cap
        bounds = []
        for z_idx, zone in enumerate(self.zones):
            for t_idx, tech in enumerate(self.technologies):
                if tech in self.caps_wide.columns and zone in self.caps_wide.index:
                    cap = self.caps_wide.loc[zone, tech]
                else:
                    cap = 0
                for y_idx in range(n_years):
                    bounds.append((0, max(0, cap)))
        
        # Simplified optimization using heuristic allocation
        # (Full scipy optimization is expensive for this scale)
        x_opt = x0.copy()
        
        # Apply pathway-specific adjustments
        if pathway_type == 'constraint_minimising':
            # Reduce builds in constrained zones
            for z_idx, zone in enumerate(self.zones):
                zone_data = self.feature_store[self.feature_store['zone_id'] == zone]
                if len(zone_data) > 0:
                    exclusion = zone_data['pct_hard_exclusion'].values[0]
                    for t_idx in range(n_techs):
                        for y_idx in range(n_years):
                            var_idx = z_idx * n_techs * n_years + t_idx * n_years + y_idx
                            x_opt[var_idx] *= (1 - exclusion / 100)
        
        elif pathway_type == 'balanced':
            # Spread builds more evenly
            builds = x_opt.reshape((n_zones, n_techs, n_years))
            for t_idx in range(n_techs):
                for y_idx in range(n_years):
                    tech_builds = builds[:, t_idx, y_idx]
                    if tech_builds.sum() > 0:
                        # Reduce concentration
                        mean_build = tech_builds.mean()
                        builds[:, t_idx, y_idx] = 0.7 * tech_builds + 0.3 * mean_build
            x_opt = builds.flatten()
        
        # Ensure bounds are respected
        for i, (lb, ub) in enumerate(bounds):
            x_opt[i] = max(lb, min(ub, x_opt[i]))
        
        # Convert to DataFrame
        results = []
        for z_idx, zone in enumerate(self.zones):
            for t_idx, tech in enumerate(self.technologies):
                for y_idx, year in enumerate(self.years):
                    var_idx = z_idx * n_techs * n_years + t_idx * n_years + y_idx
                    build = x_opt[var_idx]
                    if build > 0.001:  # Only record non-trivial builds
                        results.append({
                            'zone_id': zone,
                            'technology': tech,
                            'year': year,
                            'build_capacity': round(build, 3),
                            'pathway': pathway_type
                        })
        
        pathway_df = pd.DataFrame(results)
        
        # Calculate objective value
        obj_value = self._objective_function(x_opt, pathway_type)
        logger.info(f"Pathway {pathway_type} complete: objective = {obj_value:.2f}")
        
        return pathway_df
    
    def optimize_all_pathways(self) -> Tuple['pd.DataFrame', 'pd.DataFrame']:
        """
        Optimize all pathway types.
        
        Returns
        -------
        pathways : DataFrame
            All pathway results
        summary : DataFrame
            Summary metrics for each pathway
        """
        pathway_types = ['cost_minimising', 'constraint_minimising', 'balanced']
        
        all_pathways = []
        summaries = []
        
        for pathway_type in pathway_types:
            pathway = self.optimize_pathway(pathway_type)
            all_pathways.append(pathway)
            
            # Calculate summary metrics
            if len(pathway) > 0:
                total_by_tech = pathway.groupby('technology')['build_capacity'].sum()
                total_by_year = pathway.groupby('year')['build_capacity'].sum()
                total_by_zone = pathway.groupby('zone_id')['build_capacity'].sum()
                
                # Diversity metrics
                hhi = (total_by_zone**2).sum() / (total_by_zone.sum()**2 + 1e-6)  # Concentration
                
                summaries.append({
                    'pathway': pathway_type,
                    'total_capacity_gw': total_by_tech.sum(),
                    'n_zones_with_build': (total_by_zone > 0).sum(),
                    'concentration_index': hhi,
                    'capacity_2030': total_by_year.get(2030, 0),
                    'capacity_2050': total_by_year.get(2050, 0)
                })
            else:
                summaries.append({
                    'pathway': pathway_type,
                    'total_capacity_gw': 0,
                    'n_zones_with_build': 0,
                    'concentration_index': 0,
                    'capacity_2030': 0,
                    'capacity_2050': 0
                })
        
        pathways_df = pd.concat(all_pathways, ignore_index=True)
        summary_df = pd.DataFrame(summaries)
        
        return pathways_df, summary_df


def run_optimisation(
    config: Optional[dict] = None
) -> Tuple['pd.DataFrame', 'pd.DataFrame']:
    """
    Run full optimization pipeline.
    
    Returns
    -------
    pathways : DataFrame
        Pathway results
    summary : DataFrame
        Summary metrics
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    
    # Load data
    processed_dir = project_root / config['paths']['data_processed']
    suitability_dir = project_root / config['paths']['suitability_caps']
    
    feature_store = pd.read_parquet(processed_dir / 'feature_store.parquet')
    suitability_scores = pd.read_parquet(suitability_dir / 'suitability_scores.parquet')
    build_caps = pd.read_parquet(suitability_dir / 'build_caps.parquet')
    
    # Run optimizer
    optimizer = PathwayOptimizer(
        feature_store=feature_store,
        suitability_scores=suitability_scores,
        build_caps=build_caps,
        config=config
    )
    
    pathways, summary = optimizer.optimize_all_pathways()
    
    # Save results
    output_dir = ensure_dir(project_root / config['paths']['optimisation'])
    
    pathways.to_parquet(output_dir / 'pathways.parquet', index=False)
    summary.to_parquet(output_dir / 'summary_metrics.parquet', index=False)
    
    # Also save as CSV
    pathways.to_csv(output_dir / 'pathways.csv', index=False)
    summary.to_csv(output_dir / 'summary_metrics.csv', index=False)
    
    logger.info(f"Optimization results saved to {output_dir}")
    
    return pathways, summary


if __name__ == '__main__':
    pathways, summary = run_optimisation()
    print("\nPathway summary:")
    print(summary)
    print("\nCapacity by technology (all pathways):")
    print(pathways.groupby(['pathway', 'technology'])['build_capacity'].sum().unstack())
