# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [v1.1.0] - 2025-12-19

### Added

- Version updater for migrating older projects.
- Parameterized tolerance settings.
- Dry profile
- Roof triangulation with gmsh

### Changed

- Improved the overall profiling system.
- Refactor plugin to support Qt6 while maintaining compatibility with Qt5

## [v1.0.0] - 2025-10-17

### Added

- 'Time series graph' button.
- Number of elements and date of creation in mesh manager.
- Button to export mesh (QGIS or Iber format).
- Option to generate Cloud Optimized Geotiff (COG) results rasters.
- Widget to set raster result frame extent.
- Layer 'Inlet to Junction' to project.
- Option to manage different raster visualization modes.

### Changed

- Ensure snapping is enabled on project load.
- Improved 'Check project' with additional error and warning checks.
- Reordered options in 'Config' dialog.

### Fixed

- Profile: All types of nodes are selectable, ensure timestamps align with results.
- Various bug fixes and improvements.

### Improved

- Ordered columns properly across all project layers and configured valueRelations.
- Limited all dialogs to only have one open at a time.
- Read and import rasters for all results.

### Removed

- Option to mesh with roughness set to zero.

## [v0.4.0] - 2025-08-14

### Added

- Support for Linux.
- CI linting tests on repository.
- Results button.

### Changed

- Improve raster results management.

## [v0.3.2] - 2025-08-04

### Fixed

- Process to set outlets to roofs.
- Process to import raster results.
- Nonvisual combos and copy/paste management.
- Tmax update.
- Convert asc to netcdf script.
- Process to fix intersections.

## [v0.3.1] - 2025-07-30

### Changed

- Improve mesh load performance.

### Fixed

- Validations for simplify process.
- Mesh validations.

### Removed

- rpt tables from tables_nogeom.

## [v0.3.0] - 2025-07-28

### Added

- "IberGIS" context menu.
- Many processes to help create a mesh.

### Changed

- Plugin name to "ibergis".
- Updated IberPlus executable (20250716).

### Fixed

- Boundary condition of type "INLET TOTAL DISCHARGE (SUB)CRITICAL".
- Bridge mesh & values writing.

## [v0.2.0] - 2025-07-07

### Added

- Temporal Mesh creation outside geopackage.
- QGIS Processing Algorithms related to Mesh.
- Button to create and edit Bridges.
- Profile button.

## [v0.1.005] - 2025-04-24

## [v0.1.004] - 2025-01-16

### Changed

- Removed roof cellsize validation.

### Fixed

- Mesh creation.
- Loading of project raster layers.

## [v0.1.003] - 2024-06-21

### Added

- Column 'custom_code' to customize a row_id for each feature.
- Views vi_roof2junction and vi_inlet2junction.

### Changed

- Remove not null constraints to ease functionality.
- Improve check project: check NULL attributes of some layers.

### Fixed

- Geometries of roof and ground.

## [v0.1.002] - 2024-04-11

### Added

- Save & load user's values in create mesh dialog.
- Make layers fields configurable via config_form_fields.

### Changed

- Refactor "Iber Options" tab.
- Mesh validator: Only check vertex-edge and intersect for ground layer.
- Improve IBER execution (more accurate percentage, create simulation folder if it doesn't exist, etc.).

### Fixed

- INP importer & exporter.
- IBER exporter (export rainfall raster, add option to use NO LOSSES, options_simulation_details, etc.).

[unreleased]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v1.0.0...main
[v1.0.0]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.4.0...v1.0.0
[v0.4.0]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.3.2...v0.4.0
[v0.3.2]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.3.1...v0.3.2
[v0.3.1]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.3.0...v0.3.1
[v0.3.0]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.2.0...v0.3.0
[v0.2.0]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.1.005...v0.2.0
[v0.1.005]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.1.004...v0.1.005
[v0.1.004]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.1.003...v0.1.004
[v0.1.003]: https://github.com/ibergis/ibergis_qgis_plugin/compare/v0.1.002...v0.1.003
[v0.1.002]: https://github.com/ibergis/ibergis_qgis_plugin/releases/tag/v0.1.002
