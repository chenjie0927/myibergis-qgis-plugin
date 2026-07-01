"""
Pytest configuration and fixtures for QGIS plugin testing.
"""
import sys
import importlib.util
from pathlib import Path
import pytest
import tempfile
import shutil
from unittest.mock import patch

# Add parent of plugin directory to Python path so we can import the plugin as a package
plugin_dir = Path(__file__).parent.parent.absolute()
plugin_parent_dir = plugin_dir.parent

# Add parent directory to path so plugin can be imported as ibergis_qgis_plugin.lib.tools_qt
if str(plugin_parent_dir) not in sys.path:
    sys.path.insert(0, str(plugin_parent_dir))


def load_plugin_module():
    """Helper to load the plugin module properly."""
    from qgis.testing.mocked import get_iface
    import qgis.utils

    # Patch qgis.utils.iface with mocked iface BEFORE loading any plugin modules
    # This ensures tools_qgis.py imports the mocked iface instead of None
    if qgis.utils.iface is None:
        qgis.utils.iface = get_iface()

    plugin_path = Path(__file__).parent.parent.absolute()
    init_file = plugin_path / '__init__.py'

    # Load as a proper package
    spec = importlib.util.spec_from_file_location("ibergis_qgis_plugin", init_file)
    plugin_module = importlib.util.module_from_spec(spec)

    # Only add to sys.modules if not already there
    if 'ibergis_qgis_plugin' not in sys.modules:
        sys.modules['ibergis_qgis_plugin'] = plugin_module

    # Set __path__ so Python knows this is a package with submodules
    plugin_module.__path__ = [str(plugin_path)]

    spec.loader.exec_module(plugin_module)

    # Manually load lib submodule from the correct path
    lib_path = plugin_path / 'lib'
    lib_init = lib_path / '__init__.py'

    lib_spec = importlib.util.spec_from_file_location("ibergis_qgis_plugin.lib", lib_init)
    lib_module = importlib.util.module_from_spec(lib_spec)
    sys.modules['ibergis_qgis_plugin.lib'] = lib_module
    lib_spec.loader.exec_module(lib_module)

    # Helper to load specific tools modules from lib_path
    def load_tools_module(module_name):
        module_file = lib_path / f"{module_name}.py"
        spec = importlib.util.spec_from_file_location(f"ibergis_qgis_plugin.lib.{module_name}", module_file)
        module = importlib.util.module_from_spec(spec)
        sys.modules[f'ibergis_qgis_plugin.lib.{module_name}'] = module
        spec.loader.exec_module(module)

    # Load all required lib tools modules
    for name in ["tools_qt", "tools_qgis", "tools_db", "tools_gpkgdao", "tools_log", "tools_os", "tools_pgdao"]:
        load_tools_module(name)

    return plugin_module


def create_temp_dir():
    """Create a temporary directory for test artifacts that auto-cleans up."""
    temp_dir = tempfile.mkdtemp(prefix="ibergis_test_")
    return temp_dir


def mock_dialogs():
    """Mock all Qt dialogs to prevent blocking during tests."""
    # Import here to avoid import issues before QGIS is initialized
    try:
        from ibergis_qgis_plugin.lib import tools_qt, tools_qgis
    except ImportError:
        # Fallback if not yet loaded
        import sys
        tools_qt = sys.modules.get('ibergis_qgis_plugin.lib.tools_qt')
        tools_qgis = sys.modules.get('ibergis_qgis_plugin.lib.tools_qgis')

    with patch.object(tools_qt, 'show_question', return_value=True), \
         patch.object(tools_qt, 'show_info_box', return_value=None), \
         patch.object(tools_qgis, 'show_info', return_value=None), \
         patch.object(tools_qgis, 'show_warning', return_value=None), \
         patch.object(tools_qgis, 'show_message', return_value=None):
        yield


def get_test_gpkg_params():
    """Configuration parameters for test GPKG creation."""
    return {
        'gpkg_name': 'test_sample',
        'project_descript': 'Test sample project for E2E testing',
        'project_srid': '25831',
        'locale': 'en_US',
    }
