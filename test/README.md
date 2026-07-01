# IberGIS Plugin Testing

This directory contains tests for the IberGIS QGIS plugin.

## Test Types

### Unit Tests
- **test_plugin_load.py**: Basic plugin loading and initialization tests

### Integration Tests (E2E)
- **test_e2e_workflow.py**: End-to-end workflow test covering the complete plugin workflow from GPKG creation to simulation execution

## Running Tests

### Prerequisites
- QGIS 3.x installed
- pytest and pytest-timeout installed
- Plugin dependencies installed

### Local Testing

#### Run all tests:
```bash
pytest test/
```

#### Run specific test file:
```bash
pytest test/test_plugin_load.py
pytest test/test_e2e_workflow.py
```

#### Run only fast tests (skip slow E2E tests):
```bash
pytest test/ -m "not slow"
```

#### Run only slow/integration tests:
```bash
pytest test/ -m "slow"
```

#### Run with verbose output:
```bash
pytest test/ -v
```

#### Run with print statements visible:
```bash
pytest test/ -s
```

### Docker Testing (CI Environment)

The tests are configured to run in Docker containers with QGIS installed:

```bash
cd .docker
docker-compose -f docker-compose.yml run qgis /usr/src/ibergis_qgis_plugin/.docker/run-docker-tests.sh
```

## Test Configuration

### Pytest Markers
- `@pytest.mark.slow`: Marks tests that take longer to run (> 30 seconds)
- `@pytest.mark.timeout(N)`: Sets a timeout of N seconds for the test

### Fixtures

Available fixtures in `conftest.py`:
- `temp_test_dir`: Provides a temporary directory that is automatically cleaned up
- `mock_dialogs`: Mocks Qt dialog boxes to prevent blocking
- `test_gpkg_params`: Default parameters for test GPKG creation

## E2E Workflow Test

The `test_e2e_workflow.py` test validates the complete IberGIS workflow:

1. **Create Sample GPKG**: Creates a geopackage with sample data
2. **Load QGIS Project**: Generates and loads a QGIS project from the GPKG
3. **Create Mesh**: Creates a computational mesh from ground/roof layers
4. **Execute Simulation**: Runs a hydraulic simulation
5. **Validate Results**: Checks that results are generated correctly

### Expected Duration
- **Full E2E test**: 1-2 minutes
- **GPKG Creation**: ~10-15 seconds
- **Mesh Creation**: ~10-20 seconds
- **Simulation**: ~10-20 seconds

### Test Outputs

All test artifacts are created in temporary directories and cleaned up automatically:
- Sample GPKG files
- QGIS project files (.qgs)
- Mesh data
- Simulation results

## CI/CD Integration

Tests run automatically on GitHub Actions for:
- Push to: `dev`, `master`, `release/**`, `feature/**`
- Pull requests to: `dev`, `master`, `release/**`, `feature/**`

The CI pipeline runs tests against multiple QGIS versions:
- latest
- ltr (Long Term Release)
- stable

## Troubleshooting

### Test Timeout
If E2E tests timeout, increase the timeout value:
```python
@pytest.mark.timeout(600)  # 10 minutes
```

### QGIS Not Found
Ensure QGIS is in your PATH or set QGIS_PREFIX_PATH:
```bash
export QGIS_PREFIX_PATH=/usr/lib/qgis
```

### Import Errors
The plugin uses dynamic module loading. If you see import errors, ensure:
1. The plugin directory structure is correct
2. All `__init__.py` files exist
3. Dependencies are installed

### Database Errors
If you see database connection errors:
1. Check that the `dbmodel/` directory exists
2. Verify SQL files are present in `dbmodel/` subdirectories
3. Ensure `config/config.gpkg` exists

## Writing New Tests

### Test Structure
```python
import pytest
from qgis.testing import start_app, unittest

start_app()

class TestMyFeature(unittest.TestCase):
    @pytest.mark.timeout(60)
    def test_something(self, temp_test_dir, mock_dialogs):
        # Your test code here
        pass
```

### Best Practices
1. Use fixtures for setup/teardown
2. Clean up resources (database connections, files)
3. Use descriptive test names
4. Add timeout markers for long-running tests
5. Mock UI interactions to prevent blocking
6. Use temporary directories for test artifacts

## Additional Resources

- [QGIS Testing Documentation](https://docs.qgis.org/testing/)
- [Pytest Documentation](https://docs.pytest.org/)
- [Plugin Development Guide](../README.md)
