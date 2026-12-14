"""
JTech Tally Bridge - Plugin system

Allows custom readers and reports to be loaded dynamically without
modifying the core codebase. Each plugin has a manifest.yaml
describing its name, type, entry function, and required tier.

Plugin directory: plugins/

Manifest format:
    name: my_custom_report
    type: report              # or 'reader', 'integrations'
    entry: my_module.generate # imports plugins/my_module.py, calls generate()
    description: Custom sales analysis report
    required_tier: business

Tier: Enterprise
Feature flag: custom_plugins
"""

import importlib
import os
from pathlib import Path
from typing import List, Dict

import yaml

from config.settings import BASE_DIR
from config.logging_config import get_logger
from core.feature_flags import is_enabled, check_feature

log = get_logger(__name__)


PLUGINS_DIR = BASE_DIR / "plugins"


def discover_plugins() -> List[Dict]:
    """
    Scan the plugins/ directory for manifests.

    Returns:
        list of dicts: [{name, type, entry, description, required_tier, path}, ...]
    """

    if not PLUGINS_DIR.exists():
        return []

    plugins = []
    for entry in PLUGINS_DIR.iterdir():
        if not entry.is_dir():
            continue
        if entry.name.startswith("_") or entry.name.startswith("."):
            continue

        manifest_path = entry / "manifest.yaml"
        if not manifest_path.exists():
            continue

        try:
            with open(manifest_path) as f:
                manifest = yaml.safe_load(f)
            manifest["path"] = str(entry)
            manifest["dir_name"] = entry.name
            plugins.append(manifest)
        except Exception as exc:
            log.warning("Failed to load plugin manifest %s: %s", manifest_path, exc)

    return plugins


def list_plugins() -> List[Dict]:
    """List all discovered plugins."""

    return discover_plugins()


def run_plugin(name: str, *args, **kwargs):
    """
    Execute a plugin's entry function.

    Checks feature flag `custom_plugins` first, then loads the
    plugin's entry module and calls the entry function.
    """

    check_feature("custom_plugins")

    plugins = discover_plugins()
    plugin = next((p for p in plugins if p.get("name") == name), None)
    if not plugin:
        raise ValueError(f"Plugin '{name}' not found")

    entry = plugin["entry"]
    if "." not in entry:
        raise ValueError(
            f"Plugin {name} has invalid entry '{entry}'. Expected 'module.function'."
        )

    module_path, fn_name = entry.rsplit(".", 1)
    # Plugins live under plugins/<dir_name>/<module>
    full_module = f"plugins.{plugin['dir_name']}.{module_path}"

    try:
        module = importlib.import_module(full_module)
    except ImportError as exc:
        raise ImportError(
            f"Failed to import plugin {name} module {full_module}: {exc}"
        ) from exc

    fn = getattr(module, fn_name, None)
    if not fn or not callable(fn):
        raise AttributeError(
            f"Plugin {name} entry {entry} not callable in {full_module}"
        )

    log.info("Running plugin %s: %s", name, entry)
    return fn(*args, **kwargs)


def init_plugin_dir():
    """Create plugins/ directory if it doesn't exist, with README."""

    PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
    readme = PLUGINS_DIR / "README.md"
    if not readme.exists():
        readme.write_text(
            "# JTech Tally Bridge Plugins\n\n"
            "Each subdirectory is a plugin. Create a `manifest.yaml`:\n\n"
            "```yaml\n"
            "name: my_plugin\n"
            "type: report\n"
            "entry: my_module.generate\n"
            "description: My custom report\n"
            "required_tier: business\n"
            "```\n\n"
            "Then implement `plugins/my_plugin/my_module.py` with a `generate()` function.\n"
        )


# Initialize on import
init_plugin_dir()
