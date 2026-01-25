"""
SSEP Common Utilities
Shared functions for configuration loading, logging, and file operations
"""

import yaml
import logging
import hashlib
import json
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('ssep')


def get_project_root() -> Path:
    """Get the project root directory.
    
    Uses multiple fallback strategies:
    1. Check for .git directory (most reliable for git repos)
    2. Check for configs/config.yaml
    3. Fall back to current working directory
    """
    current = Path(__file__).resolve()
    for parent in current.parents:
        # Check for .git directory first (most reliable)
        if (parent / '.git').exists():
            return parent
        # Fallback: check for config file
        if (parent / 'configs' / 'config.yaml').exists():
            return parent
    # Fallback: assume running from project root
    return Path.cwd()


def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load configuration from YAML file."""
    if config_path is None:
        config_path = get_project_root() / 'configs' / 'config.yaml'
    
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    
    logger.info(f"Loaded configuration from {config_path}")
    return config


def ensure_dir(path: Path) -> Path:
    """Ensure directory exists, create if not."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def compute_file_hash(filepath: Path, algorithm: str = 'sha256') -> str:
    """Compute hash of a file for checksumming."""
    h = hashlib.new(algorithm)
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(files: Dict[str, Dict], output_path: Path) -> None:
    """Write a manifest JSON file with file metadata and checksums."""
    manifest = {
        'generated_at': datetime.now().isoformat(),
        'files': files
    }
    with open(output_path, 'w') as f:
        json.dump(manifest, f, indent=2)
    logger.info(f"Manifest written to {output_path}")


def get_timestamp() -> str:
    """Get current timestamp string for versioning."""
    return datetime.now().strftime('%Y%m%d_%H%M%S')


def get_date_str() -> str:
    """Get current date string for as_of_date."""
    return datetime.now().strftime('%Y-%m-%d')


class DatasetInfo:
    """Container for dataset metadata."""
    
    def __init__(
        self,
        name: str,
        source: str,
        dtype: str,
        row_count: Optional[int] = None,
        bbox: Optional[tuple] = None,
        crs: Optional[str] = None,
        geometry_valid: Optional[bool] = None,
        as_of_date: Optional[str] = None,
        notes: str = ""
    ):
        self.name = name
        self.source = source
        self.dtype = dtype
        self.row_count = row_count
        self.bbox = bbox
        self.crs = crs
        self.geometry_valid = geometry_valid
        self.as_of_date = as_of_date or get_date_str()
        self.notes = notes
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'name': self.name,
            'source': self.source,
            'type': self.dtype,
            'row_count': self.row_count,
            'bbox': self.bbox,
            'crs': self.crs,
            'geometry_valid': self.geometry_valid,
            'as_of_date': self.as_of_date,
            'notes': self.notes
        }
    
    def __repr__(self) -> str:
        return f"DatasetInfo({self.name}, rows={self.row_count}, crs={self.crs})"
