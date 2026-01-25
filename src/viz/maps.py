"""
SSEP Visualization Module
Maps, charts, and report generation
"""

import logging
from pathlib import Path
from typing import Optional, Dict, List
import numpy as np

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

try:
    import geopandas as gpd
    HAS_GEO = True
except ImportError:
    HAS_GEO = False

try:
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

from ..utils import (
    load_config, ensure_dir, get_project_root,
    logger
)


def create_choropleth_map(
    zones: 'gpd.GeoDataFrame',
    values: 'pd.Series',
    title: str,
    output_path: Path,
    cmap: str = 'viridis',
    vmin: Optional[float] = None,
    vmax: Optional[float] = None,
    legend_label: str = 'Value'
) -> None:
    """
    Create a choropleth map of zone values.
    
    Parameters
    ----------
    zones : GeoDataFrame
        Zone geometries
    values : Series
        Values to plot (indexed by zone_id)
    title : str
        Map title
    output_path : Path
        Output file path
    cmap : str
        Colormap name
    vmin, vmax : float
        Value range for colormap
    legend_label : str
        Label for colorbar
    """
    if not HAS_GEO or not HAS_MPL:
        logger.warning("geopandas or matplotlib not available, skipping map")
        return
    
    # Merge values with zones
    zones_plot = zones.copy()
    zones_plot = zones_plot.merge(
        values.reset_index().rename(columns={'index': 'zone_id', 0: 'value'}),
        on='zone_id',
        how='left'
    )
    
    if 'value' not in zones_plot.columns:
        zones_plot['value'] = values.reindex(zones_plot['zone_id']).values
    
    fig, ax = plt.subplots(1, 1, figsize=(12, 10))
    
    # Plot
    zones_plot.plot(
        column='value',
        ax=ax,
        legend=True,
        legend_kwds={'label': legend_label, 'shrink': 0.8},
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        edgecolor='white',
        linewidth=0.3
    )
    
    ax.set_title(title, fontsize=14, fontweight='bold')
    ax.set_axis_off()
    
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    
    logger.info(f"Saved map to {output_path}")


def create_suitability_maps(
    config: Optional[dict] = None
) -> None:
    """Create suitability choropleth maps for all technologies."""
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    interim_dir = project_root / config['paths']['data_interim']
    suitability_dir = project_root / config['paths']['suitability_caps']
    output_dir = ensure_dir(project_root / config['paths']['reports'] / 'maps')
    
    # Load data
    zones_path = interim_dir / 'zones_clean.gpkg'
    if not zones_path.exists():
        logger.warning("zones_clean.gpkg not found, skipping maps")
        return
    
    zones = gpd.read_file(zones_path)
    scores = pd.read_parquet(suitability_dir / 'suitability_scores.parquet')
    
    # Create map for each technology
    technologies = scores['technology'].unique()
    
    for tech in technologies:
        tech_scores = scores[scores['technology'] == tech].set_index('zone_id')['suitability_score']
        
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        
        create_choropleth_map(
            zones=zones,
            values=tech_scores,
            title=f'{tech_name} Suitability Score',
            output_path=output_dir / f'suitability_{tech}.png',
            vmin=0,
            vmax=100,
            legend_label='Suitability (0-100)'
        )
    
    logger.info(f"Created {len(technologies)} suitability maps")


def create_pathway_maps(
    config: Optional[dict] = None
) -> None:
    """Create build capacity maps for pathways."""
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    interim_dir = project_root / config['paths']['data_interim']
    opt_dir = project_root / config['paths']['optimisation']
    output_dir = ensure_dir(project_root / config['paths']['reports'] / 'maps')
    
    # Load data
    zones_path = interim_dir / 'zones_clean.gpkg'
    if not zones_path.exists():
        logger.warning("zones_clean.gpkg not found, skipping maps")
        return
    
    zones = gpd.read_file(zones_path)
    pathways = pd.read_parquet(opt_dir / 'pathways.parquet')
    
    # Create maps for key combinations
    pathway_types = pathways['pathway'].unique()
    years = [2030, 2050]
    
    for pathway in pathway_types:
        pathway_data = pathways[pathways['pathway'] == pathway]
        
        for year in years:
            year_data = pathway_data[pathway_data['year'] == year]
            
            # Total build by zone
            total_by_zone = year_data.groupby('zone_id')['build_capacity'].sum()
            
            if len(total_by_zone) > 0:
                create_choropleth_map(
                    zones=zones,
                    values=total_by_zone,
                    title=f'Total Build Capacity - {pathway.replace("_", " ").title()} ({year})',
                    output_path=output_dir / f'pathway_{pathway}_{year}.png',
                    cmap='YlOrRd',
                    legend_label='Build Capacity (GW)'
                )
    
    logger.info(f"Created pathway maps")


def create_capacity_tables(
    config: Optional[dict] = None
) -> Dict[str, 'pd.DataFrame']:
    """
    Create capacity summary tables.
    
    Returns
    -------
    tables : dict
        Dictionary of summary tables
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    opt_dir = project_root / config['paths']['optimisation']
    suitability_dir = project_root / config['paths']['suitability_caps']
    output_dir = ensure_dir(project_root / config['paths']['reports'] / 'tables')
    
    pathways = pd.read_parquet(opt_dir / 'pathways.parquet')
    scores = pd.read_parquet(suitability_dir / 'suitability_scores.parquet')
    
    tables = {}
    
    # 1. Capacity by tech by year (GB total)
    capacity_by_tech_year = pathways.pivot_table(
        index='technology',
        columns=['pathway', 'year'],
        values='build_capacity',
        aggfunc='sum'
    ).round(2)
    capacity_by_tech_year.to_csv(output_dir / 'capacity_by_tech_year.csv')
    tables['capacity_by_tech_year'] = capacity_by_tech_year
    
    # 2. Capacity by zone by tech (for 2050, cost_minimising pathway)
    cm_2050 = pathways[(pathways['pathway'] == 'cost_minimising') & (pathways['year'] == 2050)]
    capacity_by_zone_tech = cm_2050.pivot_table(
        index='zone_id',
        columns='technology',
        values='build_capacity',
        aggfunc='sum'
    ).fillna(0).round(2)
    capacity_by_zone_tech.to_csv(output_dir / 'capacity_by_zone_tech_2050.csv')
    tables['capacity_by_zone_tech'] = capacity_by_zone_tech
    
    # 3. Top 20 zones per tech with reasons
    top_zones_all = []
    
    for tech in pathways['technology'].unique():
        # Get scores
        tech_scores = scores[scores['technology'] == tech].copy()
        tech_scores = tech_scores.sort_values('suitability_score', ascending=False)
        
        # Top 20
        top_20 = tech_scores.head(20)[['zone_id', 'suitability_score']]
        top_20['technology'] = tech
        top_20['rank'] = range(1, len(top_20) + 1)
        
        top_zones_all.append(top_20)
    
    top_zones_df = pd.concat(top_zones_all, ignore_index=True)
    top_zones_df.to_csv(output_dir / 'top_20_zones_per_tech.csv', index=False)
    tables['top_zones'] = top_zones_df
    
    logger.info(f"Created capacity tables in {output_dir}")
    
    return tables


def create_decision_pack(
    config: Optional[dict] = None
) -> str:
    """
    Create the decision pack markdown report.
    
    Returns
    -------
    report : str
        Markdown report content
    """
    if config is None:
        config = load_config()
    
    project_root = get_project_root()
    opt_dir = project_root / config['paths']['optimisation']
    suitability_dir = project_root / config['paths']['suitability_caps']
    output_dir = ensure_dir(project_root / config['paths']['reports'])
    
    # Load data
    pathways = pd.read_parquet(opt_dir / 'pathways.parquet')
    summary = pd.read_parquet(opt_dir / 'summary_metrics.parquet')
    scores = pd.read_parquet(suitability_dir / 'suitability_scores.parquet')
    caps = pd.read_parquet(suitability_dir / 'build_caps.parquet')
    
    report = f"""# SSEP Decision Pack

## Strategic Spatial Energy Planning - GB Prototype

**Generated:** {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}

---

## 1. Executive Summary

This document presents the results of a GB-wide strategic spatial energy planning analysis,
covering {len(pathways['technology'].unique())} technologies across {len(pathways['zone_id'].unique())} zones
for the period 2030-2050.

### Key Findings

"""
    
    # Summary statistics
    for _, row in summary.iterrows():
        report += f"""
**{row['pathway'].replace('_', ' ').title()} Pathway:**
- Total capacity: {row['total_capacity_gw']:.1f} GW
- Active zones: {row['n_zones_with_build']:.0f}
- 2030 capacity: {row['capacity_2030']:.1f} GW
- 2050 capacity: {row['capacity_2050']:.1f} GW
"""
    
    report += """

---

## 2. Data Sources

All analysis uses the data catalog located at:
`outputs/analysis/ssep_spatial_engine/01_catalog/data_catalog.csv`

### Key Data Sources

| Category | Source | Notes |
|----------|--------|-------|
| Zones | UK Local Authority Districts | Synthetic placeholder |
| Wind Resource | Global Wind Atlas | Synthetic placeholder |
| Solar Resource | PVGIS | Synthetic placeholder |
| Constraints | Natural England | Synthetic placeholder |
| Network | National Grid ESO | Synthetic placeholder |
| Demand | BEIS | Synthetic placeholder |

**Note:** All datasets use synthetic placeholder data for this prototype. Production deployment
requires integration of real data sources as documented in the catalog.

---

## 3. Methodology

### 3.1 Suitability Scoring

Multi-Criteria Analysis (MCA) with weighted scoring:
- Each technology has defined criteria weights
- Features normalized to 0-100 scale
- Weighted sum produces final suitability score

### 3.2 Build Capacity

Capacity limits calculated as:
```
max_build = available_area × density × utilization_factor
```

Where:
- Available area excludes protected zones
- Density is technology-specific (MW/km² or MWh/km²)
- Utilization factor accounts for spacing and access

### 3.3 Pathway Optimization

Three pathway options generated:
1. **Cost Minimising:** Minimize total system cost
2. **Constraint Minimising:** Minimize environmental impact
3. **Balanced:** Weighted compromise

---

## 4. Pathway Comparison

"""
    
    # Pathway comparison table
    report += "| Metric | Cost Minimising | Constraint Minimising | Balanced |\n"
    report += "|--------|-----------------|----------------------|----------|\n"
    
    for metric in ['total_capacity_gw', 'n_zones_with_build', 'concentration_index', 'capacity_2050']:
        report += f"| {metric.replace('_', ' ').title()} |"
        for pathway in ['cost_minimising', 'constraint_minimising', 'balanced']:
            row = summary[summary['pathway'] == pathway]
            if len(row) > 0:
                val = row[metric].values[0]
                report += f" {val:.2f} |"
            else:
                report += " N/A |"
        report += "\n"
    
    report += """

### Interpretation

- **Cost Minimising:** Concentrates build in highest-value zones, potentially increasing
  local impacts but minimizing system cost.
- **Constraint Minimising:** Spreads development more widely to avoid sensitive areas,
  at higher overall cost.
- **Balanced:** Provides middle-ground between cost efficiency and constraint avoidance.

---

## 5. Technology Highlights

"""
    
    # Technology summary
    tech_totals = pathways.groupby('technology')['build_capacity'].sum().sort_values(ascending=False)
    
    report += "### Total Capacity by Technology (All Pathways)\n\n"
    report += "| Technology | Total Capacity |\n|------------|----------------|\n"
    
    for tech, total in tech_totals.items():
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        units = config['technologies'].get(tech, {}).get('units', 'GW')
        report += f"| {tech_name} | {total:.1f} {units} |\n"
    
    report += """

---

## 6. Top Zones Analysis

### Highest Suitability Zones (by Technology)

"""
    
    # Top zones per tech
    for tech in pathways['technology'].unique()[:5]:  # Top 5 techs
        tech_name = config['technologies'].get(tech, {}).get('full_name', tech)
        tech_scores = scores[scores['technology'] == tech].nlargest(5, 'suitability_score')
        
        report += f"\n**{tech_name}:**\n\n"
        report += "| Zone | Suitability Score |\n|------|-------------------|\n"
        
        for _, row in tech_scores.iterrows():
            report += f"| {row['zone_id']} | {row['suitability_score']:.1f} |\n"
    
    report += """

---

## 7. Key Assumptions

Full assumptions documented in:
`outputs/analysis/ssep_spatial_engine/03_suitability_caps/assumptions.md`

### Summary of Critical Assumptions

1. **Capacity Density:** Technology-specific MW/km² based on UK experience
2. **Exclusion Zones:** Hard exclusions for designated sites (SSSI, SAC, SPA, etc.)
3. **Network Access:** Distance-based penalties for grid connection
4. **Cost Coefficients:** Proxy values based on BEIS/DESNZ estimates

---

## 8. Limitations

### Data Limitations

1. **Synthetic Data:** All data is synthetic placeholder - real data required for production
2. **Simplified Constraints:** Binary hard/soft classification
3. **No Temporal Variation:** Annual average resource data only
4. **Simplified Grid Model:** No transmission capacity constraints

### Methodological Limitations

1. **Linear Optimization:** May not capture all system dynamics
2. **No Dispatch Modeling:** Simplified capacity adequacy assessment
3. **Independent Technology Assessment:** No cross-technology interactions
4. **Static Costs:** No learning curves or cost trajectories

### Improvements with Better Data

| Data Gap | Impact | Priority |
|----------|--------|----------|
| Real LAD boundaries | More accurate zone definitions | High |
| Actual wind/solar resource | Better suitability scores | High |
| Detailed constraint layers | More precise exclusions | Medium |
| Grid capacity data | Network-aware optimization | Medium |
| Project pipeline (REPD) | Calibration and validation | Medium |

---

## 9. How to Reproduce

### Prerequisites

```bash
pip install pandas geopandas shapely pyproj numpy pyyaml pyarrow matplotlib
```

### Run Pipeline

```bash
python run_pipeline.py
```

Or run individual phases:

```python
from src.ingest import zones, demand, resources, constraints, network, hydrogen
from src.transform import clean
from src.features import feature_store
from src.models import suitability, capacity
from src.optimise import pathway
from src.viz import maps
```

### Configuration

All parameters in `configs/config.yaml`:
- Scoring weights
- Capacity densities
- Cost coefficients
- Optimization parameters

---

## 10. Output Files

### Data Outputs

| File | Location | Description |
|------|----------|-------------|
| feature_store.parquet | data/processed/ | Zone-level features |
| suitability_scores.parquet | 03_suitability_caps/ | Technology scores |
| build_caps.parquet | 03_suitability_caps/ | Capacity limits |
| pathways.parquet | 04_optimisation/ | Pathway results |
| summary_metrics.parquet | 04_optimisation/ | Pathway summaries |

### Documentation

| File | Location | Description |
|------|----------|-------------|
| data_catalog.csv | 01_catalog/ | Data source registry |
| feature_dictionary.md | 02_feature_store/ | Feature definitions |
| assumptions.md | 03_suitability_caps/ | Methodology documentation |
| decision_pack.md | 05_outputs_reports/ | This document |

---

## 11. Next Steps

1. **Data Integration:** Replace synthetic data with real sources
2. **Validation:** Compare against REPD pipeline and actual deployment
3. **Stakeholder Review:** Present pathways for feedback
4. **Refinement:** Update weights and assumptions based on feedback
5. **Scenario Analysis:** Run additional demand/policy scenarios

---

*This report was generated by the SSEP Spatial Engine prototype.*
"""
    
    # Save report
    with open(output_dir / 'decision_pack.md', 'w') as f:
        f.write(report)
    
    logger.info(f"Decision pack saved to {output_dir / 'decision_pack.md'}")
    
    return report


def generate_all_outputs(config: Optional[dict] = None) -> None:
    """Generate all visualization outputs."""
    if config is None:
        config = load_config()
    
    logger.info("Generating all outputs...")
    
    # Create maps (if matplotlib available)
    if HAS_MPL and HAS_GEO:
        create_suitability_maps(config)
        create_pathway_maps(config)
    else:
        logger.warning("matplotlib or geopandas not available, skipping maps")
    
    # Create tables
    create_capacity_tables(config)
    
    # Create decision pack
    create_decision_pack(config)
    
    logger.info("All outputs generated successfully")


if __name__ == '__main__':
    generate_all_outputs()
