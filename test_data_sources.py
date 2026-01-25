#!/usr/bin/env python3
"""
Test script for real data fetching functionality
Run this to verify that real data sources are accessible
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))

from src.ingest.data_sources import (
    fetch_ons_lad_boundaries,
    fetch_protected_areas,
    get_data_source_info
)
from src.utils import ensure_dir

def test_data_sources():
    """Test all implemented real data sources."""
    
    print("=" * 70)
    print("SSEP Real Data Sources Test")
    print("=" * 70)
    
    cache_dir = ensure_dir(Path('data/cache'))
    print(f"\nCache directory: {cache_dir}")
    
    # Show available sources
    print("\n" + "=" * 70)
    print("Available Data Sources:")
    print("=" * 70)
    info = get_data_source_info()
    for key, details in info.items():
        status = "✅" if details['implemented'] else "❌"
        print(f"{status} {details['name']}")
        print(f"   Format: {details['format']}, Cache: {details['cache_days']} days")
    
    # Test LAD boundaries
    print("\n" + "=" * 70)
    print("Testing: ONS LAD Boundaries")
    print("=" * 70)
    try:
        lad_gdf = fetch_ons_lad_boundaries(cache_dir)
        if lad_gdf is not None:
            print(f"✅ SUCCESS: Fetched {len(lad_gdf)} LAD boundaries")
            print(f"   Columns: {list(lad_gdf.columns)[:5]}...")
            print(f"   CRS: {lad_gdf.crs}")
            print(f"   Bounds: {lad_gdf.total_bounds}")
        else:
            print("❌ FAILED: Could not fetch LAD boundaries")
    except Exception as e:
        print(f"❌ ERROR: {e}")
    
    # Test protected areas
    print("\n" + "=" * 70)
    print("Testing: Natural England Protected Areas")
    print("=" * 70)
    try:
        protected_gdf = fetch_protected_areas(cache_dir, area_types=['sssi'])
        if protected_gdf is not None:
            print(f"✅ SUCCESS: Fetched {len(protected_gdf)} protected areas")
            print(f"   Columns: {list(protected_gdf.columns)[:5]}...")
            print(f"   Types: {protected_gdf['protection_type'].unique()}")
        else:
            print("❌ FAILED: Could not fetch protected areas")
    except Exception as e:
        print(f"❌ ERROR: {e}")
    
    print("\n" + "=" * 70)
    print("Test Complete")
    print("=" * 70)
    print("\nNote: Network, demand, and resource data require API keys/licenses")
    print("See docs/DATA_SOURCES.md for more information")
    print()

if __name__ == '__main__':
    test_data_sources()
