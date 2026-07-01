"""
Test plugin loading and initialization in QGIS.
"""
import pytest
import os

from qgis.testing import start_app, unittest
from qgis.testing.mocked import get_iface
from conftest import load_plugin_module

start_app()


class TestPluginLoad(unittest.TestCase):
    """Test basic plugin loading functionality."""

    @classmethod
    def setUpClass(cls):
        cls.iface = get_iface()
        cls.plugin_module = load_plugin_module()

    @pytest.mark.timeout(30)  # 30 second timeout to prevent hanging
    def test_plugin_instantiation(self):
        """
        Test that the plugin can be instantiated via classFactory.
        """
        from unittest.mock import patch
        import sys

        # Get the lib.tools_qt module that was loaded
        tools_qt = sys.modules.get('ibergis_qgis_plugin.lib.tools_qt')
        tools_qgis = sys.modules.get('ibergis_qgis_plugin.lib.tools_qgis')

        # Patch dialog functions using the actual imported module
        with patch.object(tools_qt, 'show_question', return_value=True), \
             patch.object(tools_qgis, 'show_info', return_value=None), \
             patch.object(tools_qgis, 'show_warning', return_value=None):

            classFactory = self.plugin_module.classFactory

            # Create plugin instance
            plugin = classFactory(self.iface)

            # Assert it returns a Drain instance
            assert plugin is not None
            assert plugin.__class__.__name__ == 'Drain'
            assert hasattr(plugin, 'iface')
            assert plugin.iface == self.iface

    def test_plugin_has_required_methods(self):
        """
        Test that the plugin has all required QGIS plugin methods.
        """
        from unittest.mock import patch
        import sys

        # Get the lib.tools_qt module that was loaded
        tools_qt = sys.modules.get('ibergis_qgis_plugin.lib.tools_qt')
        tools_qgis = sys.modules.get('ibergis_qgis_plugin.lib.tools_qgis')

        # Patch dialog functions using the actual imported module
        with patch.object(tools_qt, 'show_question', return_value=True), \
             patch.object(tools_qgis, 'show_info', return_value=None), \
             patch.object(tools_qgis, 'show_warning', return_value=None):

            classFactory = self.plugin_module.classFactory

            # Create plugin instance
            plugin = classFactory(self.iface)

            # Check for required plugin methods
            assert hasattr(plugin, 'initGui')
            assert callable(plugin.initGui)

            assert hasattr(plugin, 'unload')
            assert callable(plugin.unload)

    @pytest.mark.timeout(30)  # 30 second timeout to prevent hanging
    def test_plugin_initialization(self):
        """
        Test that the plugin can be initialized without errors.
        This is the main test - if the plugin loads in QGIS, this passes.
        """
        from unittest.mock import patch
        import sys

        # Get the lib.tools_qt module that was loaded
        tools_qt = sys.modules.get('ibergis_qgis_plugin.lib.tools_qt')
        tools_qgis = sys.modules.get('ibergis_qgis_plugin.lib.tools_qgis')

        # Patch dialog functions to prevent hanging
        with patch.object(tools_qt, 'show_question', return_value=True), \
             patch.object(tools_qgis, 'show_info', return_value=None), \
             patch.object(tools_qgis, 'show_warning', return_value=None):

            plugin_module = load_plugin_module()
            classFactory = plugin_module.classFactory

            # Create plugin instance
            plugin = classFactory(self.iface)

            # Initialize plugin GUI
            # This should not raise any exceptions
            try:
                plugin.initGui()
                initialization_successful = True
            except Exception as e:
                initialization_successful = False
                pytest.fail(f"Plugin initialization failed with error: {e}")

            assert initialization_successful, "Plugin should initialize without errors"

            # Check that key attributes are set after initialization
            # Note: Some of these might not be set if config file is missing,
            # but the plugin should still initialize
            assert hasattr(plugin, 'load_project')
            assert hasattr(plugin, 'provider')
            assert hasattr(plugin, 'provider_mesh')

            # Cleanup
            try:
                plugin.unload()
            except Exception:
                # Ignore cleanup errors in test
                pass

    def test_plugin_metadata_exists(self):
        """
        Test that plugin metadata file exists and is valid.
        """
        from configparser import ConfigParser

        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        metadata_path = os.path.join(plugin_dir, 'metadata.txt')

        assert os.path.exists(metadata_path), "metadata.txt should exist"

        # Parse metadata
        config = ConfigParser()
        config.read(metadata_path)

        # Check required fields
        assert config.has_section('general'), "metadata.txt should have [general] section"
        assert config.has_option('general', 'name'), "metadata.txt should have 'name' field"
        assert config.has_option('general', 'version'), "metadata.txt should have 'version' field"
        assert config.has_option('general', 'qgisMinimumVersion'), "metadata.txt should have 'qgisMinimumVersion' field"

        # Check specific values
        name = config.get('general', 'name')
        assert name == 'IberGIS', f"Plugin name should be 'IberGIS', got '{name}'"


class TestPluginStructure(unittest.TestCase):
    """Test plugin structure and file organization."""

    @classmethod
    def setUpClass(cls):
        cls.iface = get_iface()

    def test_plugin_directory_structure(self):
        """
        Test that key plugin directories and files exist.
        """
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        # Check main files
        assert os.path.exists(os.path.join(plugin_dir, '__init__.py'))
        assert os.path.exists(os.path.join(plugin_dir, 'main.py'))
        assert os.path.exists(os.path.join(plugin_dir, 'metadata.txt'))

        # Check main directories
        assert os.path.isdir(os.path.join(plugin_dir, 'core'))
        assert os.path.isdir(os.path.join(plugin_dir, 'lib'))
        assert os.path.isdir(os.path.join(plugin_dir, 'icons'))
        assert os.path.isdir(os.path.join(plugin_dir, 'config'))

    def test_required_config_files_exist(self):
        """
        Test that required configuration files exist.
        """
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config_dir = os.path.join(plugin_dir, 'config')

        # Check config directory exists
        assert os.path.isdir(config_dir), "config directory should exist"

        # Check for drain.config (required by plugin)
        drain_config = os.path.join(config_dir, 'drain.config')
        assert os.path.exists(drain_config), "drain.config should exist in config directory"


class TestProcessingProvider(unittest.TestCase):
    """Test QGIS Processing provider integration."""

    @classmethod
    def setUpClass(cls):
        cls.iface = get_iface()
        cls.plugin_module = load_plugin_module()

    @pytest.mark.timeout(30)  # 30 second timeout to prevent hanging
    def test_providers_registered_after_init(self):
        """
        Test that processing providers are registered when plugin initializes.
        This tests the providers indirectly through plugin initialization.
        """
        from unittest.mock import patch
        import sys

        # Get the lib modules that were loaded
        tools_qt = sys.modules.get('ibergis_qgis_plugin.lib.tools_qt')
        tools_qgis = sys.modules.get('ibergis_qgis_plugin.lib.tools_qgis')

        # Patch dialog functions using the actual imported modules
        with patch.object(tools_qt, 'show_question', return_value=True), \
             patch.object(tools_qgis, 'show_info', return_value=None), \
             patch.object(tools_qgis, 'show_warning', return_value=None):

            classFactory = self.plugin_module.classFactory

            # Create and initialize plugin
            plugin = classFactory(self.iface)
            plugin.initGui()

            # Check that providers were created
            assert hasattr(plugin, 'provider'), "Plugin should have 'provider' attribute"
            assert plugin.provider is not None, "Provider should be initialized"

            assert hasattr(plugin, 'provider_mesh'), "Plugin should have 'provider_mesh' attribute"
            assert plugin.provider_mesh is not None, "Mesh provider should be initialized"

            # Check that providers have the loadAlgorithms method
            assert hasattr(plugin.provider, 'loadAlgorithms'), "Provider should have loadAlgorithms method"
            assert hasattr(plugin.provider_mesh, 'loadAlgorithms'), "Mesh provider should have loadAlgorithms method"

            # Cleanup
            try:
                plugin.unload()
            except Exception:
                pass

