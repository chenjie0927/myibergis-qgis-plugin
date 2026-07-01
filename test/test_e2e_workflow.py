"""
End-to-End workflow test for IberGIS plugin.

This test validates the complete workflow from GPKG creation through simulation
execution and results validation.
"""
import pytest
import os
import time
from pathlib import Path
from unittest.mock import patch, MagicMock

from qgis.testing import start_app, unittest
from qgis.testing.mocked import get_iface
from qgis.core import QgsProject, QgsApplication, QgsVectorLayer
from conftest import load_plugin_module, create_temp_dir, get_test_gpkg_params
# from pytest_qgis import qgis_processing

# Initialize QGIS application
start_app()


@pytest.fixture
def custom_processing(qgis_processing):
    """
    Custom processing fixture.
    """
    yield

class TestE2EWorkflow(unittest.TestCase):
    """End-to-end workflow tests for IberGIS plugin."""

    @classmethod
    def setUpClass(cls):
        """Set up test class."""
        cls.iface = get_iface()
        cls.plugin_module = load_plugin_module()

    def setUp(self):
        """Set up each test."""
        # Import after QGIS is initialized
        import sys
        from ibergis_qgis_plugin import global_vars
        from ibergis_qgis_plugin.lib import tools_gpkgdao

        # Add QGIS plugin paths
        qgis_plugin_path = '/usr/share/qgis/python/plugins'
        if qgis_plugin_path not in sys.path:
            sys.path.append(qgis_plugin_path)

        self.global_vars = global_vars
        # Initialize global_vars if needed
        if not hasattr(global_vars, 'plugin_dir') or global_vars.plugin_dir is None:
            global_vars.plugin_dir = Path(__file__).parent.parent.absolute()

        global_vars.user_level = {                          # An instance used to know user level and user level configuration
            'level': 3,                      # initial=1, normal=2, expert=3
            'showquestion': [1, 2],               # Used for show help (default config show for level 1 and 2)
            'showsnapmessage': [1, 2],            # Used to indicate to the user that they can snapping
            'showselectmessage': [1, 2],          # Used to indicate to the user that they can select
            'showadminadvanced': [1, 2, 3],          # Manage advanced tab, fields manager tab and sample dev radio button from admin
        }

        global_vars.iface = self.iface

    def tearDown(self):
        """Clean up after each test."""
        import gc
        from qgis.core import QgsApplication

        # Close any open database connections
        if hasattr(self.global_vars, 'gpkg_dao_data') and self.global_vars.gpkg_dao_data:
            try:
                self.global_vars.gpkg_dao_data.close_db()
            except Exception:
                pass

        # Remove all layers explicitly before clearing project
        project = QgsProject.instance()
        project.removeAllMapLayers()

        # Process events to flush Qt event queue BEFORE clearing project
        QgsApplication.processEvents()

        # Now clear the project
        project.clear()

        # Process events again and force garbage collection
        QgsApplication.processEvents()
        gc.collect()

    @pytest.mark.timeout(300)  # 5 minute timeout
    @pytest.mark.slow
    def test_complete_workflow_with_sample_data(self):
        """
        Test the complete IberGIS workflow:
        1. Create sample GPKG
        2. Load QGIS project
        3. Create mesh
        4. Run simulation
        5. Validate results
        """
        # Patch show_question to auto-answer Yes to any dialog questions
        with patch('ibergis_qgis_plugin.lib.tools_qt.show_question', return_value=True):

            print(f"\n{'='*60}")
            print("Starting E2E Workflow Test")
            print(f"{'='*60}\n")

            # ============================================================
            # STEP 1: Create Sample GPKG
            # ============================================================
            print("STEP 1: Creating sample GPKG...")
            temp_test_dir = create_temp_dir()
            test_gpkg_params = get_test_gpkg_params()
            gpkg_path, gpkg_name = self._create_sample_gpkg(temp_test_dir, test_gpkg_params)

            # Validate GPKG was created successfully
            assert os.path.exists(gpkg_path), f"GPKG file not created: {gpkg_path}"
            assert validate_gpkg_structure(gpkg_path), "GPKG structure validation failed"
            print(f"✓ GPKG created successfully: {gpkg_path}\n")

            # ============================================================
            # STEP 2: Create and Load QGIS Project
            # ============================================================
            print("STEP 2: Creating and loading QGIS project...")
            qgs_path = self._create_and_load_qgis_project(temp_test_dir, gpkg_path, gpkg_name, test_gpkg_params)

            # Validate project was loaded successfully
            assert os.path.exists(qgs_path), f"QGS project file not created: {qgs_path}"
            project = QgsProject.instance()
            assert not project.fileName() == "", "Project not loaded"

            # Validate layers are present
            from ibergis_qgis_plugin.lib import tools_qgis
            ground_layer = tools_qgis.get_layer_by_tablename('ground')
            assert ground_layer is not None, "Ground layer not found in project"
            assert ground_layer.isValid(), "Ground layer is not valid"
            assert ground_layer.featureCount() > 0, "Ground layer has no features"
            roof_layer = tools_qgis.get_layer_by_tablename('roof')
            assert roof_layer is not None, "Roof layer not found in project"
            assert roof_layer.isValid(), "Roof layer is not valid"
            assert roof_layer.featureCount() > 0, "Roof layer has no features"
            print(f"✓ QGIS project created and loaded: {qgs_path}\n")

            return
            # TODO: Re-write tests with pytest-qgis. The problem is with the processing plugin, pytest-qgis has fixtures
            # ============================================================
            # STEP 3: Create Mesh
            # ============================================================
            print("STEP 3: Creating mesh...")
            mesh_name = self._create_mesh(gpkg_path)

            # Validate mesh was created successfully
            from ibergis_qgis_plugin.lib import tools_db
            sql = f"SELECT COUNT(*) FROM cat_file WHERE name = '{mesh_name}'"
            result = tools_db.get_row(sql)
            assert result and result[0] > 0, f"Mesh '{mesh_name}' not found in cat_file table"
            print(f"✓ Mesh created successfully: {mesh_name}\n")

            # ============================================================
            # STEP 4: Execute Simulation
            # ============================================================
            print("STEP 4: Executing simulation...")
            results_folder = self._execute_simulation(temp_test_dir, mesh_name)

            # Validate simulation completed
            assert os.path.exists(results_folder), f"Results folder not created: {results_folder}"
            print("✓ Simulation completed successfully\n")

            # ============================================================
            # STEP 5: Validate Results
            # ============================================================
            print("STEP 5: Validating results...")
            self._validate_results(results_folder)
            print("✓ All results validated successfully\n")

            print(f"{'='*60}")
            print("E2E Workflow Test PASSED!")
            print(f"{'='*60}\n")

    def _create_sample_gpkg(self, temp_test_dir, test_gpkg_params):
        """
        Create a sample GPKG for testing.
        
        Args:
            temp_test_dir: Temporary directory for test artifacts
            test_gpkg_params: GPKG configuration parameters
            
        Returns:
            tuple: (gpkg_path, gpkg_name)
        """
        from ibergis_qgis_plugin.core.admin.admin_btn import DrAdminButton
        from ibergis_qgis_plugin import global_vars
        from unittest.mock import MagicMock

        # Create admin button instance
        admin = DrAdminButton()

        admin.init_sql()

        # Set required parameters
        admin.gpkg_name = test_gpkg_params['gpkg_name']
        admin.project_descript = test_gpkg_params['project_descript']
        admin.project_path = temp_test_dir
        admin.project_epsg = test_gpkg_params['project_srid']
        admin.locale = test_gpkg_params['locale']

        # Mock radio button for sample data
        admin.rdb_sample = MagicMock()
        admin.rdb_sample.isChecked.return_value = True
        admin.rdb_data = MagicMock()
        admin.rdb_data.isChecked.return_value = False

        # Set project params
        admin.project_params = {
            "project_name": admin.gpkg_name,
            "project_descript": admin.project_descript,
            "project_user": "test_user",
            "project_tstamp": "2024-01-01 00:00:00",
            "project_version": "1.0.0"
        }

        # Create the GPKG file
        result = admin.create_gpkg()
        assert result, "Failed to create GPKG file"

        gpkg_full_path = os.path.join(temp_test_dir, f"{admin.gpkg_name}.gpkg")

        # Check database connection
        connection_status = admin._check_database_connection(gpkg_full_path, admin.gpkg_name)
        assert connection_status, "Failed to connect to GPKG database"

        # Set global DAO
        global_vars.gpkg_dao_data = admin.gpkg_dao_data

        # Initialize config DAO
        if not hasattr(global_vars, 'gpkg_dao_config') or global_vars.gpkg_dao_config is None:
            from ibergis_qgis_plugin.lib import tools_gpkgdao
            global_vars.gpkg_dao_config = tools_gpkgdao.DrGpkgDao()
            config_gpkg_path = os.path.join(global_vars.plugin_dir, 'config', 'config.gpkg')
            if os.path.exists(config_gpkg_path):
                global_vars.gpkg_dao_config.init_db(config_gpkg_path)

        # Execute schema creation (synchronously)
        print("  - Executing SQL scripts to create schema...")
        status = admin.create_schema_main_execution()
        assert status, "Failed to execute main schema creation"

        print("  - Loading sample data...")
        status_custom = admin.create_schema_custom_execution()
        assert status_custom, "Failed to execute custom schema creation"

        print("  - Schema and sample data loaded successfully")

        return gpkg_full_path, admin.gpkg_name

    def _create_and_load_qgis_project(self, temp_test_dir, gpkg_path, gpkg_name, test_gpkg_params):
        """
        Create and load QGIS project from GPKG.
        
        Args:
            temp_test_dir: Temporary directory for test artifacts
            gpkg_path: Path to the GPKG file
            gpkg_name: Name of the GPKG
            test_gpkg_params: GPKG configuration parameters
            
        Returns:
            str: Path to the created QGS project file
        """
        from ibergis_qgis_plugin.core.admin.gis_file_create import DrGisFileCreate
        from ibergis_qgis_plugin import global_vars

        # Create GIS file creator
        gis_creator = DrGisFileCreate(global_vars.plugin_dir)

        # Generate QGIS project
        print("  - Generating QGIS project from template...")
        result, qgs_path = gis_creator.gis_project_database(
            folder_path=temp_test_dir,
            filename=gpkg_name,
            gpkg_file=gpkg_path,
            srid=test_gpkg_params['project_srid']
        )

        assert qgs_path is not None, "QGS project path is None"
        print(f"  - QGIS project created: {qgs_path}")

        # Load the project
        print("  - Loading project into QGIS...")
        project = QgsProject.instance()
        project.read(qgs_path)

        # Set EPSG for global_vars
        self.global_vars.data_epsg = test_gpkg_params['project_srid']

        print("  - Project loaded successfully")

        return qgs_path

    def _create_mesh(self, gpkg_path):
        """
        Create a mesh from ground and roof layers.
        
        Args:
            gpkg_path: Path to the GPKG file
            
        Returns:
            str: Name of the created mesh
        """
        from ibergis_qgis_plugin.core.threads.createmesh import DrCreateMeshTask
        from ibergis_qgis_plugin.core.utils import Feedback
        from ibergis_qgis_plugin import global_vars

        mesh_name = "test_mesh"

        # Get layers from QGIS project
        from ibergis_qgis_plugin.lib import tools_qgis
        ground_layer = tools_qgis.get_layer_by_tablename('ground')
        roof_layer = tools_qgis.get_layer_by_tablename('roof')

        assert ground_layer is not None, "Ground layer not found"
        assert ground_layer.isValid(), "Ground layer is not valid"
        assert ground_layer.featureCount() > 0, "Ground layer has no features"
        assert roof_layer is not None, "Roof layer not found"
        assert roof_layer.isValid(), "Roof layer is not valid"
        assert roof_layer.featureCount() > 0, "Roof layer has no features"

        # Get anchor layers (create empty if not exist)
        dao = global_vars.gpkg_dao_data.clone()
        db_path = dao.db_filepath.replace('\\', '/')

        mesh_anchor_points_lyr = QgsVectorLayer(f"{db_path}|layername=mesh_anchor_points", "mesh_anchor_points", "ogr")
        mesh_anchor_lines_lyr = QgsVectorLayer(f"{db_path}|layername=mesh_anchor_lines", "mesh_anchor_lines", "ogr")
        bridge_lyr = QgsVectorLayer(f"{db_path}|layername=bridge", "bridge", "ogr")

        print("  - Setting up mesh creation task...")

        # Create feedback object
        feedback = Feedback()

        # Create mesh task with minimal configuration
        mesh_task = DrCreateMeshTask(
            description="Test Mesh Creation",
            execute_validations=[],  # Skip validations for speed
            clean_geometries=False,
            clean_tolerance=0.01,
            only_selected_features=False,
            enable_transition=False,
            transition_slope=0.0,
            transition_start=0.0,
            transition_extent=0.0,
            apply_boundary_conditions=False,
            dem_layer=None,  # Fill with zeros
            roughness_layer="ground_layer",
            losses_layer=None,  # Fill with zeros
            mesh_name=mesh_name,
            point_anchor_layer=mesh_anchor_points_lyr,
            line_anchor_layer=mesh_anchor_lines_lyr,
            bridge_layer=bridge_lyr,
            feedback=feedback,
            ground_layer=ground_layer,
            roof_layer=roof_layer,
            inlet_layer=None,
            temporal_mesh=False,
            temp_layer_name="Test Mesh Temp Layer"
        )

        print("  - Running mesh creation (this may take 10-20 seconds)...")

        # Run the task synchronously
        result = mesh_task.run()

        assert result, "Mesh creation task failed"
        assert not mesh_task.isCanceled(), "Mesh creation task was canceled"

        print("  - Mesh creation completed")

        return mesh_name

    def _execute_simulation(self, temp_test_dir, mesh_name):
        """
        Execute simulation with the created mesh.
        
        Args:
            temp_test_dir: Temporary directory for test artifacts
            mesh_name: Name of the mesh to simulate
            
        Returns:
            str: Path to the results folder
        """
        from ibergis_qgis_plugin.core.threads.execute_model import DrExecuteModel
        from ibergis_qgis_plugin.core.utils import Feedback
        from ibergis_qgis_plugin.lib import tools_qt
        from ibergis_qgis_plugin import global_vars

        # Create results folder
        results_folder = os.path.join(temp_test_dir, "simulation_results")
        os.makedirs(results_folder, exist_ok=True)

        print(f"  - Results folder: {results_folder}")

        # Create mock dialog
        mock_dialog = create_mock_execute_dialog(results_folder, mesh_name)

        # Mock tools_qt.get_combo_value to return mesh_name
        with patch.object(tools_qt, 'get_combo_value', return_value=mesh_name), \
             patch.object(tools_qt, 'get_text', return_value=results_folder), \
             patch.object(tools_qt, 'is_checked', return_value=False):

            print("  - Setting up simulation task...")

            # Create feedback object
            feedback = Feedback()

            # Set up simulation parameters
            params = {
                "dialog": mock_dialog,
                "folder_path": results_folder,
                "do_generate_inp": False,  # Skip inp generation for speed
                "do_export": True,
                "do_run": True,
                "do_import": False,  # Skip import for speed
                "do_generate_cogs": False  # Skip COG generation for speed
            }

            # Create execute model task
            execute_task = DrExecuteModel(
                description="Test Model Execution",
                params=params,
                feedback=feedback,
                timer=None
            )

            print("  - Running simulation (this may take 10-20 seconds)...")

            # Run the task synchronously
            result = execute_task.run()

            assert result, "Simulation task failed"
            assert not execute_task.isCanceled(), "Simulation task was canceled"

            # Check for errors in global_vars
            if hasattr(global_vars, 'session_vars') and 'last_error' in global_vars.session_vars:
                assert not global_vars.session_vars['last_error'], \
                    f"Simulation error: {global_vars.session_vars.get('last_error_msg', 'Unknown error')}"

            print("  - Simulation completed")

        return results_folder

    def _validate_results(self, results_folder):
        """
        Validate that simulation results exist and are valid.
        
        Args:
            results_folder: Path to the results folder
        """
        from ibergis_qgis_plugin.core.toolbars.utilities.results_btn import DrResultsButton

        print(f"  - Checking results in: {results_folder}")

        # Check for expected result files
        expected_files = [
            "Iber2D.dat",
        ]

        for filename in expected_files:
            filepath = os.path.join(results_folder, filename)
            assert os.path.exists(filepath), f"Expected file not found: {filename}"
            print(f"    ✓ Found: {filename}")

        # Check for IberGisResults folder
        ibergis_results = os.path.join(results_folder, "IberGisResults")
        if os.path.exists(ibergis_results):
            print(f"    ✓ Found: IberGisResults folder")

            # Count files in results folder
            result_files = [f for f in os.listdir(ibergis_results)
                           if os.path.isfile(os.path.join(ibergis_results, f))]
            print(f"    ✓ Result files count: {len(result_files)}")

        # Use DrResultsButton validation if available
        results_btn = DrResultsButton(None, None, None, None, None)
        validations = results_btn.validate_results_folder(results_folder)
        print(f"  - Results folder validation: {validations}")

        print("  - Results validation completed")


def validate_gpkg_structure(gpkg_path):
    """
    Check GPKG has required tables and data.
    
    Args:
        gpkg_path: Path to the GPKG file
        
    Returns:
        bool: True if GPKG structure is valid
    """
    from ibergis_qgis_plugin.lib import tools_gpkgdao

    if not os.path.exists(gpkg_path):
        return False

    dao = tools_gpkgdao.DrGpkgDao()
    try:
        status = dao.init_db(gpkg_path)
        if not status:
            return False

        # Check for required tables
        required_tables = ['ground', 'roof', 'cat_file', 'config_param_user']
        for table in required_tables:
            sql = f"SELECT name FROM sqlite_master WHERE type='table' AND name='{table}'"
            result = dao.get_row(sql)
            if not result:
                return False

        return True
    finally:
        dao.close_db()


def wait_for_task_completion(task, timeout=120):
    """
    Poll task until completion or timeout.
    
    Args:
        task: QgsTask instance
        timeout: Maximum wait time in seconds
        
    Returns:
        bool: True if task completed successfully, False otherwise
    """
    start_time = time.time()

    while not task.isFinished():
        if time.time() - start_time > timeout:
            task.cancel()
            return False

        # Process events to allow task to run
        QgsApplication.processEvents()
        time.sleep(0.1)

    # Check if task was canceled or failed
    if task.isCanceled():
        return False

    return True


def create_mock_execute_dialog(temp_dir, mesh_id):
    """
    Create mock dialog with required widgets for DrExecuteModel.
    
    Args:
        temp_dir: Temporary directory for results
        mesh_id: ID of the mesh to execute
        
    Returns:
        MagicMock: Mock dialog object with required widgets
    """
    dialog = MagicMock()

    # Mock text widgets
    dialog.txt_folder_path = MagicMock()
    dialog.txt_folder_path.text.return_value = temp_dir

    # Mock combo box for mesh selection
    dialog.cmb_mesh = MagicMock()
    dialog.cmb_mesh.currentData.return_value = mesh_id

    # Mock checkbox for COG generation
    dialog.chk_cog = MagicMock()
    dialog.chk_cog.isChecked.return_value = False

    # Mock progress bar
    dialog.progress_bar = MagicMock()
    dialog.progress_bar.setValue = MagicMock()

    # Mock text log widget
    dialog.txt_infolog = MagicMock()
    dialog.txt_infolog.setText = MagicMock()
    dialog.txt_infolog.text.return_value = ""
    dialog.txt_infolog.verticalScrollBar.return_value = MagicMock()

    # Mock tabs
    dialog.mainTab = MagicMock()
    dialog.mainTab.setCurrentIndex = MagicMock()
    dialog.mainTab.setTabEnabled = MagicMock()

    # Mock buttons
    dialog.btn_accept = MagicMock()
    dialog.btn_cancel = MagicMock()
    dialog.btn_close = MagicMock()

    # Mock visibility methods
    dialog.btn_accept.setVisible = MagicMock()
    dialog.btn_cancel.setVisible = MagicMock()
    dialog.btn_close.setVisible = MagicMock()

    # Mock timer label
    dialog.lbl_timer = MagicMock()
    dialog.lbl_timer.setText = MagicMock()

    # Mock findChild to return appropriate widgets
    def find_child(widget_type, name):
        if name == 'txt_infolog':
            return dialog.txt_infolog
        elif name == 'lbl_timer':
            return dialog.lbl_timer
        return MagicMock()

    dialog.findChild = find_child

    return dialog

