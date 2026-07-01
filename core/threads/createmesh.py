import traceback

from geopandas import gpd
from qgis.core import (
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsProcessingFeatureSourceDefinition,
)
from qgis.gui import QgisInterface
from qgis.utils import iface  # type: ignore
iface: QgisInterface

import shapely

from ..threads.savetomesh import apply_boundary_conditions_to_mesh

from . import createmesh_core as core
from .validatemesh import validate_input_layers, validate_inlets_in_triangles
from .task import DrTask
from ..utils import mesh_parser
from ..utils.meshing_process import triangulate_custom, create_temp_mesh_layer, layer_to_gdf
from ..utils.feedback import Feedback
from ... import global_vars
from ...lib import tools_qgis, tools_qt, tools_log
from ..utils import tools_dr
from ...lib.tools_gpkgdao import DrGpkgDao

from typing import Union, Literal, Optional
import time
import numpy as np
import pandas as pd
from qgis import processing
import bisect
from datetime import datetime
from dataclasses import dataclass


@dataclass
class TriangulationLayers:
    ground: QgsVectorLayer
    roof: QgsVectorLayer

    anchor_point: QgsVectorLayer
    anchor_line: QgsVectorLayer

    bridge: QgsVectorLayer
    inlet: QgsVectorLayer
    dem: QgsRasterLayer | None
    roughness: QgsRasterLayer | Literal["ground_layer"] | None
    losses: QgsRasterLayer | Literal["ground_layer"] | None


@dataclass
class TransitionOptions:
    enable: bool
    slope: float
    start: float
    extent: float


class DrCreateMeshTask(DrTask):
    def __init__(
        self,
        description,
        validations_list: list[str],
        clean_geometries: bool,
        clean_tolerance: float,
        only_selected_features: bool,
        enable_transition: bool,
        transition_slope: float,
        transition_start: float,
        transition_extent: float,
        apply_boundary_conditions: bool,
        dem_layer: Union[QgsRasterLayer, None],
        roughness_layer: Union[QgsRasterLayer, Literal["ground_layer"], None],
        losses_layer: Union[QgsRasterLayer, Literal["ground_layer"], None],
        mesh_name: str,
        point_anchor_layer: QgsVectorLayer,
        line_anchor_layer: QgsVectorLayer,
        bridge_layer: QgsVectorLayer,
        feedback: Feedback,
        ground_layer: QgsVectorLayer,
        roof_layer: QgsVectorLayer,
        inlet_layer: QgsVectorLayer,
        temporal_mesh: bool,
        temp_layer_name: str
    ):
        super().__init__(description)

        # Process output
        self.temp_layer: Optional[QgsVectorLayer] = None
        self.error_layers: list[QgsVectorLayer] = []
        self.warning_layers: list[QgsVectorLayer] = []

        # Input parameters
        self.validation_list = validations_list
        self.clean_geometries = clean_geometries
        self.clean_tolerance = clean_tolerance
        self.only_selected_features = only_selected_features
        self.apply_boundary_conditions = apply_boundary_conditions
        self.mesh_name = mesh_name
        self.feedback = feedback
        self.temporal_mesh = temporal_mesh
        self.temp_layer_name = temp_layer_name

        self.transition = TransitionOptions(
            enable=enable_transition,
            slope=transition_slope,
            start=transition_start,
            extent=transition_extent,
        )

        self.layers = TriangulationLayers(
            ground=ground_layer,
            roof=roof_layer,
            anchor_point=point_anchor_layer,
            anchor_line=line_anchor_layer,
            bridge=bridge_layer,
            inlet=inlet_layer,
            dem=dem_layer,
            roughness=roughness_layer,
            losses=losses_layer,
        )

        # Class state
        self.roughness_from_raster = False
        self.losses_from_raster = False

    def cancel(self):
        super().cancel()
        self.feedback.cancel()

    def run(self) -> bool:
        super().run()
        try:
            self.feedback.setProgressText("Starting process!")
            self.temp_layer = None

            dao = global_vars.gpkg_dao_data.clone()
            self.tolerance_options = tools_dr.get_tolerance_options(dao)

            self._setup_project()

            if not self._validate_roughness_data(dao):
                return False

            if not self._validate_losses_data(dao):
                return False

            self.feedback.setProgress(5)

            if not self._validate_inputs():
                return False

            point_anchors_gdf, line_anchors_gdf, bridge_layer = self._manage_selection()
            line_anchors_gdf = self._complete_line_anchors_with_bridges(dao, line_anchors_gdf, bridge_layer)

            ground_triangulation_result = self._create_ground_mesh(dao, point_anchors_gdf, line_anchors_gdf)
            if ground_triangulation_result is None:
                return False

            ground_triangles_df, ground_vertices_df = ground_triangulation_result

            roof_triangulation_result = self._create_roof_mesh()
            if roof_triangulation_result is None:
                return False

            roof_vertices_df, roof_triangles_df = roof_triangulation_result

            vertices_df, triangles_df = self._combine_roof_ground_mesh(ground_vertices_df, ground_triangles_df, roof_vertices_df, roof_triangles_df)

            roofs_df = self._create_roofs_dataframe(dao)
            bridges_df = self._create_bridges_dataframe(dao, triangles_df, vertices_df, bridge_layer)
            losses_data = self._process_ground_losses(dao)

            mesh = mesh_parser.Mesh(
                polygons=triangles_df,
                vertices=vertices_df,
                roofs=roofs_df,
                losses=losses_data,
                boundary_conditions={},
                bridges=bridges_df
            )

            if not self._apply_boundary_conditions(dao, mesh):
                return False

            temp_layer = self._finalize_mesh(dao, mesh)
            if temp_layer is None:
                return False

            # Set the temporal layer as the ouput of the process
            self.temp_layer = temp_layer

            if not self._validate_inlets(temp_layer):
                return False

            self.message = "Process finished!!!"
            if not self.temporal_mesh:
                self.feedback.setProgress(100)
            return True

        except Exception:
            self.exception = traceback.format_exc()
            self.message = (
                "Task failed. See the Log Messages Panel for more information."
            )
            self.temp_layer = None
            return False

    def _setup_project(self):
        """Setup project by removing previous temp layers if not temporal mesh."""
        if not self.temporal_mesh:
            # Remove previous temp layers
            project = QgsProject.instance()
            assert project is not None
            layer_ids = [x.id() for x in project.mapLayersByName("Mesh Temp Layer")]
            project.removeMapLayers(layer_ids)
            group_name = "MESH INPUTS ERRORS & WARNINGS"
            temp_group = tools_qgis.find_toc_group(project.layerTreeRoot(), group_name)
            if temp_group is not None:
                project.removeMapLayers(temp_group.findLayerIds())

    def _validate_roughness_data(self, dao: DrGpkgDao) -> bool:
        """Validate roughness data based on roughness layer type."""
        roughness_layer = self.layers.roughness

        if roughness_layer is None:
            # If fill with zeros, no validation needed
            return True

        elif isinstance(roughness_layer, QgsRasterLayer):
            # Validate that ground layer bbox is inside landuse bbox
            lu_extent = roughness_layer.extent()
            gr_extent = self.layers.ground.extent()
            if not lu_extent.contains(gr_extent):
                self.message = "The selected landuse layer does not contains the area of Ground layer."
                return False

        elif roughness_layer == "ground_layer":
            # Validate missing roughness values in ground layer
            rows = dao.get_rows(
                "SELECT fid FROM ground WHERE landuse IS NULL AND custom_roughness IS NULL"
            )
            if rows is not None and len(rows) > 0:
                self.message = "Roughness information missing in following objects in Ground layer: "
                self.message += ", ".join(str(row["fid"]) for row in rows)
                self.message += ". Review your data and try again."
                return False

            # Validate landuses roughness values
            print("Validating landuses... ", end="")
            start = time.time()

            rows = dao.get_rows("SELECT id, idval, manning FROM cat_landuses")
            landuses_df = pd.DataFrame(
                rows, columns=["id", "idval", "manning"]  # type: ignore
            ).set_index("id")

            rows = dao.get_rows(
                "SELECT DISTINCT landuse FROM ground WHERE landuse IS NOT NULL AND custom_roughness IS NULL"
            )
            used_landuses = [] if rows is None else [row[0] for row in rows]

            missing_roughness = [
                landuse
                for landuse in used_landuses
                if (
                    landuse not in landuses_df["idval"].values
                    or landuses_df[landuses_df["idval"] == landuse]["manning"]
                        .isna()
                        .any()
                )
            ]

            print(f"Done! {time.time() - start}s")

            if len(missing_roughness) > 0:
                self.message = "The following landuses are used, but don't have a value for roughness: "
                self.message += f"{', '.join(missing_roughness)}. "
                self.message += (
                    "Please, verify the 'cat_landuses' table and try again."
                )
                return False
        return True

    def _validate_losses_data(self, dao: DrGpkgDao) -> bool:
        """Validate losses data based on losses layer type."""
        losses_layer = self.layers.losses

        # Validate missing ground losses values
        if losses_layer == "ground_layer":
            rows = dao.get_rows(
                "SELECT fid FROM ground WHERE scs_cn IS NULL"
            )
            assert rows is not None
            if len(rows):
                self.message = "Losses information ('scs_cn' column) missing in following objects in Ground layer: "
                self.message += ", ".join(str(row["fid"]) for row in rows)
                self.message += ". Review your data and try again."
                return False

        # Validate that ground layer bbox is inside landuse bbox
        elif isinstance(losses_layer, QgsRasterLayer):
            ll_extent = losses_layer.extent()
            gr_extent = self.layers.ground.extent()
            if not ll_extent.contains(gr_extent):
                self.message = "The selected losses layer does not contains the area of Ground layer."
                return False
        return True

    def _validate_inputs(self) -> bool:
        """Validate input layers if validations are enabled."""

        if len(self.validation_list) == 0:
            return True

        self.feedback.setProgressText("Validating inputs...")

        layers = {
            "ground": self.layers.ground,
            "roof": self.layers.roof,
            "inlet": self.layers.inlet,
            "dem": self.layers.dem,
        }

        validation_layers = validate_input_layers(
            layers,
            self.validation_list,
            self.feedback,
            self.tolerance_options,
        )

        if self.feedback.isCanceled() or validation_layers is None:
            self.message = "Task canceled."
            return False

        self.error_layers, self.warning_layers = validation_layers

        if self.error_layers:
            self.message = "There are errors in input data. Please, check the error layers."
            self.feedback.setProgress(100)
            return False
        return True

    def _manage_selection(self) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, QgsVectorLayer]:
        """Return the anchor GeoDataFrames and bridge_layer based on selection."""
        point_anchors = None
        line_anchors = None
        bridge_layer = self.layers.bridge

        # Create anchor GeoDataFrames
        print("Creating anchor GeoDataFrames... ", end="")
        start = time.time()

        point_anchor_layer = self.layers.anchor_point
        line_anchor_layer = self.layers.anchor_line

        if self.only_selected_features:
            point_anchor_layer_partial = processing.run(
                "native:intersection",
                {
                    'INPUT': point_anchor_layer,
                    'OVERLAY': QgsProcessingFeatureSourceDefinition(
                        self.layers.ground.source(),
                        selectedFeaturesOnly=True,
                    ),
                    'OUTPUT': 'TEMPORARY_OUTPUT',
                }
            )
            if point_anchor_layer_partial is None:
                raise RuntimeError("Error processing point anchors intersection.")

            point_anchor_layer = point_anchor_layer_partial['OUTPUT']

            line_anchor_layer_partial = processing.run(
                "native:intersection",
                {
                    'INPUT': line_anchor_layer,
                    'OVERLAY': QgsProcessingFeatureSourceDefinition(
                        self.layers.ground.source(),
                        selectedFeaturesOnly=True,
                    ),
                    'OUTPUT': 'TEMPORARY_OUTPUT',
                }
            )
            if line_anchor_layer_partial is None:
                raise RuntimeError("Error processing line anchors intersection.")

            line_anchor_layer = line_anchor_layer_partial['OUTPUT']

            bridge_layer_partial = processing.run(
                "native:intersection",
                {
                    'INPUT': bridge_layer,
                    'OVERLAY': QgsProcessingFeatureSourceDefinition(
                        self.layers.ground.source(),
                        selectedFeaturesOnly=True,
                    ),
                    'OUTPUT': 'TEMPORARY_OUTPUT',
                }
            )
            if bridge_layer_partial is None:
                raise RuntimeError("Error processing bridge layer intersection.")

            bridge_layer = bridge_layer_partial['OUTPUT']

        point_anchors = layer_to_gdf(
            point_anchor_layer,
            ["cellsize", "z_value"],
        )

        line_anchors = layer_to_gdf(
            line_anchor_layer,
            ["cellsize"],
        )

        print(f"Done! {time.time() - start}s")

        return point_anchors, line_anchors, bridge_layer

    def _create_ground_mesh(self, dao: DrGpkgDao, anchor_points: gpd.GeoDataFrame, anchor_lines: gpd.GeoDataFrame) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        """Create ground mesh triangulation."""
        self.feedback.setProgressText("Creating ground mesh...")
        self.feedback.setProgress(15)
        gt_feedback = Feedback()

        def gt_progress(x):
            return self.feedback.setProgress(x / 100 * (30 - 15) + 15)

        gt_feedback.progressChanged.connect(gt_progress)

        triangulation_result = triangulate_custom(
            self.layers.ground,
            ["custom_roughness", "landuse", "scs_cn"],
            point_anchors=anchor_points,
            line_anchors=anchor_lines,
            do_clean_up=self.clean_geometries,
            only_selected_features=self.only_selected_features,
            clean_tolerance=self.clean_tolerance,
            enable_transition=self.transition.enable,
            transition_slope=self.transition.slope,
            transition_start=self.transition.start,
            transition_extent=self.transition.extent,
            feedback=gt_feedback,
        )
        if self.feedback.isCanceled() or triangulation_result is None:
            self.message = "Task canceled."
            return None

        triangles, vertices, extra_data = triangulation_result

        triangles_df = pd.DataFrame(triangles, columns=["v1", "v2", "v3"], dtype=np.uint32)  # type: ignore
        triangles_df["v4"] = triangles_df["v1"]
        triangles_df["category"] = "ground"
        triangles_df["landuse"] = extra_data["landuse"]
        triangles_df["custom_roughness"] = extra_data["custom_roughness"]
        triangles_df["scs_cn"] = extra_data["scs_cn"]
        triangles_df = self._process_ground_roughness(dao, triangles_df)

        vertices_df = pd.DataFrame(vertices, columns=["x", "y"])  # type: ignore
        vertices_df["category"] = "ground"
        vertices_df = self._set_vertices_z_value(vertices_df)
        vertices_df = self._apply_z_values_from_anchors(vertices_df, anchor_points, anchor_lines)

        return triangles_df, vertices_df

    def _process_ground_roughness(self, dao: DrGpkgDao, ground_triangles_df: pd.DataFrame) -> pd.DataFrame:
        """Process ground roughness values."""
        if self.layers.roughness is None:  # Fill with zeros
            ground_triangles_df["roughness"] = 0
        elif self.layers.roughness == "ground_layer":  # From ground layer
            print("Getting roughness from ground layer... ", end="")
            start = time.time()

            rows = dao.get_rows("SELECT id, idval, manning FROM cat_landuses")
            landuses_df = pd.DataFrame(
                rows, columns=["id", "idval", "manning"]  # type: ignore
            ).set_index("id")

            def get_roughness(row):
                custom_roughness = row["custom_roughness"]
                if custom_roughness is None or np.isnan(custom_roughness):
                    return landuses_df.loc[landuses_df['idval'] == row["landuse"], 'manning'].values[0]
                else:
                    return row["custom_roughness"]

            ground_triangles_df["roughness"] = ground_triangles_df.apply(get_roughness, axis=1)
            print(f"Done! {time.time() - start}s")
        else:
            # From raster layer so we need the mesh layer to compute
            ground_triangles_df["roughness"] = np.nan
            self.roughness_from_raster = True

        ground_triangles_df = ground_triangles_df.drop(columns=["landuse", "custom_roughness"])
        return ground_triangles_df

    def _process_ground_losses(self, dao: DrGpkgDao) -> dict:
        """Process ground losses configuration."""
        losses_data = {}
        if self.layers.losses is None:
            losses_data = {"method": 0}
        else:
            rows = dao.get_rows("""
                SELECT parameter, value 
                FROM config_param_user 
                WHERE parameter IN [
                    'options_losses_method',
                    'options_losses_scs_cn_multiplier',
                    'options_losses_scs_ia_coefficient',
                    'options_losses_starttime'
                ]
            """)
            params = {}
            if rows is not None:
                params = {row["parameter"]: row["value"] for row in rows}

            cn_mult = params.get("options_losses_scs_cn_multiplier") or -9999
            ia_coef = params.get("options_losses_scs_ia_coefficient") or -9999
            new_var = params.get("options_losses_starttime") or -9999
            losses_data = {
                "method": 2,
                "cn_multiplier": cn_mult,
                "ia_coefficient": ia_coef,
                "start_time": new_var,
            }

            # TODO: What is going on here?
            if self.layers.losses == "ground_layer":  # From ground layer
                pass  # already calculated
            else:  # From raster layer
                self.losses_from_raster = True

        return losses_data

    def _set_vertices_z_value(self, ground_vertices_df: pd.DataFrame) -> pd.DataFrame:
        """Process z-values from DEM."""
        dem_layer = self.layers.dem
        if dem_layer is None:
            ground_vertices_df["z"] = 0
        else:
            print("Getting z-values from DEM... ", end="")
            start = time.time()

            ground_crs = self.layers.ground.crs()
            dem_crs = dem_layer.crs()
            qct = QgsCoordinateTransform(ground_crs, dem_crs, QgsProject.instance())

            def get_z(x, y):
                point = qct.transform(QgsPointXY(x, y))
                val, res = dem_layer.dataProvider().sample(point, 1)
                return val if res else 0

            ground_vertices_df["z"] = ground_vertices_df.apply(lambda row: get_z(row["x"], row["y"]), axis=1)

            print(f"Done! {time.time() - start}s")

        return ground_vertices_df

    def _apply_z_values_from_anchors(
        self,
        ground_vertices_df: pd.DataFrame,
        point_anchors: gpd.GeoDataFrame,
        line_anchors: gpd.GeoDataFrame,
    ) -> pd.DataFrame:
        """Process z-values from anchors."""
        print("Setting z-values from anchors... ", end="")
        start = time.time()

        tolerance = 0.01
        try:
            tolerance = self.tolerance_options["edit_tol_create_mesh_line_anchor_buffer"]
        except Exception:
            msg = "Error getting tolerance parameter from database for line anchor buffer. Using default tolerance value."
            tools_log.log_warning(msg)

        # Get z-values from point anchors
        for _, anchor in point_anchors.iterrows():
            x, y = anchor.geometry.x, anchor.geometry.y
            mask = (ground_vertices_df["x"] == x) & (ground_vertices_df["y"] == y)
            ground_vertices_df.loc[mask, "z"] = anchor["z_value"]

        # Get z-values from line anchors
        for _, line in line_anchors.iterrows():
            if not line.geometry.has_z:
                continue

            line_geom = line.geometry.buffer(tolerance)  # Buffer to avoid precision issues with the intersect
            ground_vertices_geom = gpd.GeoSeries(
                [shapely.Point(xy) for xy in zip(ground_vertices_df["x"], ground_vertices_df["y"])],
                crs=line_anchors.crs
            )
            mask = ground_vertices_geom.intersects(line_geom)
            points = ground_vertices_df[mask]  # Get points inside the line anchor
            points = gpd.GeoDataFrame(points, geometry=ground_vertices_geom[mask], crs=line_anchors.crs)

            # Ignoring the z value, get the distance along the line, then interpolate the z value
            line_2d = shapely.force_2d(line.geometry)

            def interpolate_z(row):
                p = row["geometry"]
                dist = line_2d.project(p)
                anchor_z = line.geometry.interpolate(dist).z
                if anchor_z != 0:
                    return anchor_z
                else:
                    return row["z"]

            z_values = points.apply(interpolate_z, axis=1)

            ground_vertices_df.loc[points.index, "z"] = z_values
        print(f"Done! {time.time() - start}s")

        return ground_vertices_df

    def _create_roof_mesh(self) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        """Create roof mesh triangulation."""
        print("Triangulating Roofs... ", end="")
        start = time.time()

        # Check if the roof layer has no features
        roof_layer = self.layers.roof
        if roof_layer is None or roof_layer.featureCount() == 0:
            empty_vertices = pd.DataFrame()
            empty_triangles = pd.DataFrame()
            print(f"Roof layer is empty. Skipping roof mesh triangulation. {time.time() - start}s")
            return empty_vertices, empty_triangles

        roof_triangulation_result = triangulate_custom(
            self.layers.roof,
            ["fid", "roughness"],
            do_clean_up=self.clean_geometries,
            only_selected_features=self.only_selected_features,
            clean_tolerance=self.clean_tolerance,
            enable_transition=False,
            feedback=self.feedback,
        )
        if self.feedback.isCanceled() or roof_triangulation_result is None:
            self.message = "Task canceled."
            return None

        triangles, vertices, extra_data = roof_triangulation_result

        triangles_df = pd.DataFrame(triangles, columns=["v1", "v2", "v3"], dtype=np.uint32)  # type: ignore
        triangles_df["roof_id"] = extra_data["fid"]
        triangles_df["roughness"] = extra_data["roughness"]
        triangles_df["category"] = "roof"
        triangles_df["v4"] = triangles_df["v1"]

        vertices_df = pd.DataFrame(vertices, columns=["x", "y"])  # type: ignore
        vertices_df["category"] = "roof"
        vertices_df["z"] = 0

        print(f"Done! {time.time() - start}s")
        return vertices_df, triangles_df

    def _combine_roof_ground_mesh(self, ground_vertices_df: pd.DataFrame, ground_triangles_df: pd.DataFrame,
                          roof_vertices_df: pd.DataFrame, roof_triangles_df: pd.DataFrame) -> tuple:
        """Combine ground and roof mesh data."""
        # To avoid changing the type of the column when concatenating,
        # if not, the nan's change the datatype of the column to object
        ground_triangles_df["roof_id"] = -1

        # Adjust roof triangle vertex indices
        if not roof_vertices_df.empty and not roof_triangles_df.empty:
            roof_triangles_df["v1"] += len(ground_vertices_df)
            roof_triangles_df["v2"] += len(ground_vertices_df)
            roof_triangles_df["v3"] += len(ground_vertices_df)
            roof_triangles_df["v4"] += len(ground_vertices_df)

        vertices_df = pd.concat([ground_vertices_df, roof_vertices_df], ignore_index=True)
        triangles_df = pd.concat([ground_triangles_df, roof_triangles_df], ignore_index=True)

        vertices_df.index += 1
        triangles_df.index += 1
        triangles_df["v1"] += 1
        triangles_df["v2"] += 1
        triangles_df["v3"] += 1
        triangles_df["v4"] += 1

        triangles_df["v2"], triangles_df["v3"] = triangles_df["v3"], triangles_df["v2"]

        return vertices_df, triangles_df

    def _create_roofs_dataframe(self, dao: DrGpkgDao) -> pd.DataFrame:
        """Create roofs DataFrame from database."""
        print("Creating roofs DataFrame... ", end="")
        start = time.time()

        self.feedback.setProgressText("Getting roof data...")
        rows = dao.get_rows("""
            SELECT 
                code, fid, slope, width, roughness, isconnected,
                outlet_code, outlet_vol, street_vol, infiltr_vol
            FROM roof
        """)

        roofs_df = pd.DataFrame(rows, columns=[
            "code", "fid", "slope", "width", "roughness", "isconnected",
            "outlet_code", "outlet_vol", "street_vol", "infiltr_vol"
        ])  # type: ignore
        if not roofs_df.empty:
            roofs_df["name"] = roofs_df["code"].combine_first(roofs_df["fid"])
            roofs_df.index = roofs_df["fid"]  # type: ignore

        print(f"Done! {time.time() - start}s")
        return roofs_df

    def _create_bridges_dataframe(self, dao: DrGpkgDao, polygons_df: pd.DataFrame, vertices_df: pd.DataFrame, bridge_layer) -> pd.DataFrame:
        """Create bridges DataFrame."""
        if bridge_layer is None:
            return pd.DataFrame()

        print("Creating bridges DataFrame... ", end="")
        start = time.time()

        bridges = layer_to_gdf(
            bridge_layer,
            ["code", "freeflow_cd", "deck_cd", "sumergeflow_cd", "fid"],
        )
        bridges_values_dict = self.get_bridges_values_dict(dao)

        tolerance = 0.01
        try:
            tolerance = self.tolerance_options["edit_tol_create_mesh_bridge_buffer"]
        except Exception:
            msg = "Error getting tolerance parameter from database for bridges buffer. Using default tolerance value."
            tools_log.log_warning(msg)

        # Create a DataFrame with the tiangles and its vertices position (optimized_df)
        polygons_df = polygons_df[polygons_df["category"] == "ground"].copy()

        c1 = vertices_df.loc[polygons_df["v1"], ['x', 'y', 'z']]
        c2 = vertices_df.loc[polygons_df["v2"], ['x', 'y', 'z']]
        c3 = vertices_df.loc[polygons_df["v3"], ['x', 'y', 'z']]

        c1.columns = ["x1", "y1", "z1"]
        c2.columns = ["x2", "y2", "z2"]
        c3.columns = ["x3", "y3", "z3"]

        c1.index = polygons_df.index
        c2.index = polygons_df.index
        c3.index = polygons_df.index

        optimized_df = pd.concat([polygons_df, c1, c2, c3], axis=1)

        # We create a DataFrame with the geometry of the triangles simplified to only the vertices (optimized_gdf)
        # This will be used to check intersections with the bridges
        coords = optimized_df[['x1', 'y1', 'x2', 'y2', 'x3', 'y3']].to_numpy()
        vertices_geom = shapely.multipoints(coords.reshape(-1, 3, 2))

        # We explode the MultiPoint geometries to create a GeoDataFrame with individual points
        # index_parts=True ensures that we know the order of the points in the original triangles
        # The index will have two levels: the triangle index and the point index (0, 1, 2)
        optimized_gdf = gpd.GeoDataFrame(
            optimized_df,
            geometry=vertices_geom
        ).explode(index_parts=True)

        # Now we can check for intersections with the bridges
        bridge_list = []  # Here we will store the bridge features
        for bridge in bridges.itertuples():
            bridge_geom: shapely.LineString = bridge.geometry

            bridge_geom_buf = bridge_geom.buffer(tolerance)
            touching = optimized_gdf[
                optimized_gdf.intersects(bridge_geom_buf)
            ]

            # Segment the bridge geometry into straight segments so that only with the segments
            # we can check for touching edge only by knowing which vertices are touching
            segments = map(shapely.LineString, zip(bridge_geom.coords[:-1], bridge_geom.coords[1:]))
            for segment_geom in segments:

                mask = touching.intersects(segment_geom.buffer(tolerance))
                segment_touching = touching[mask]

                for idx, group in segment_touching.groupby(level=0):
                    side = -1
                    if len(group) == 2:
                        verts = group.index.get_level_values(1).to_list()
                        # verts.sort()  # Sorting should not be necessary, as the order is already defined by the index
                        if verts == [0, 1]:
                            side = 1
                        elif verts == [1, 2]:
                            side = 2
                        elif verts == [0, 2]:
                            side = 3
                    else:
                        if len(group) > 2:
                            raise ValueError(f"Found more than 2 vertices in group {group.index}. This is unexpected.")

                        continue

                    assert side != -1, f"Side not found for group {group.index}"

                    # Get the relative distance along the bridge segment
                    # We will get the middle point of the edge to calculate the distance
                    v1 = group.iloc[0].geometry
                    v2 = group.iloc[1].geometry
                    mid_point = shapely.Point(
                        (v1.x + v2.x) / 2,
                        (v1.y + v2.y) / 2
                    )

                    # Get the absolute distance along the line to the point
                    relative_distance = bridge_geom.project(mid_point, normalized=True)

                    # Get bridge values based on code and distance
                    bridge_values = None
                    if bridge.code in bridges_values_dict:
                        values = bridges_values_dict[bridge.code]
                        # Extract the distances for bisect
                        distances = [v["distance"] for v in values]
                        index = bisect.bisect_right(distances, relative_distance)
                        bridge_values = values[index - 1] if index > 0 else None
                        bridge_next_value = values[index] if index < len(values) else None
                    else:
                        bridge_values = None
                        bridge_next_value = None

                    # Set values from bridge_values if found, otherwise use defaults
                    lowerdeckelev = (bridge_values["lowelev"] + bridge_next_value["lowelev"]) / 2 if bridge_values and bridge_next_value else None
                    bridgeopeningpercent = (bridge_values["openingval"]) if bridge_values else None
                    topelevn = (bridge_values["topelev"] + bridge_next_value["topelev"]) / 2 if bridge_values and bridge_next_value else None

                    freepressureflowcd = bridge.freeflow_cd
                    deckcd = bridge.deck_cd
                    sumergeflowcd = bridge.sumergeflow_cd
                    gaugenumber = bridge.fid

                    feature_list = [
                        idx,
                        side,
                        1,
                        -999,
                        lowerdeckelev,
                        bridgeopeningpercent,
                        freepressureflowcd,
                        topelevn,
                        100,
                        deckcd,
                        sumergeflowcd,
                        gaugenumber,
                        0,
                        0,
                        0,
                        0,
                        0
                    ]
                    bridge_list.append(feature_list)

        bridges_df = pd.DataFrame(bridge_list, columns=["element_id", "side", "num1", "num2", "lowerdeckelev", "bridgeopeningpercent", "freepressureflowcd", "topelevn", "num3", "deckcd", "sumergeflowcd", "gaugenumber", "num4", "num5", "num6", "num7", "num8"])

        print(f"Done! {time.time() - start}s")
        return bridges_df

    def _apply_boundary_conditions(self, dao: DrGpkgDao, mesh: mesh_parser.Mesh) -> bool:

        if not self.apply_boundary_conditions:
            return True

        self.feedback.setProgressText("Applying boundary conditions...")

        start = time.time()
        print("Applying boundary conditions... ", end="")

        row = dao.get_rows("SELECT idval FROM cat_bscenario WHERE active = 1")
        if row is None or len(row) == 0:
            self.message = "No active boundary scenario found. Please, define one and try again."
            return False
        if len(row) > 1:
            self.message = "More than one active boundary scenario found. Please, check your data and try again."
            return False

        bscenario = row[0][0]

        self.feedback.setProgressText(f"Using bscenario '{bscenario}'...")

        apply_boundary_conditions_to_mesh(mesh, bscenario, dao)

        print(f"Done! {time.time() - start}s")
        return True

    def _finalize_mesh(self, dao: DrGpkgDao, mesh: mesh_parser.Mesh) -> QgsVectorLayer | None:
        """Finalize mesh creation and processing."""
        self.feedback.setProgressText("Creating temp layer for visualization...")
        start = time.time()
        print("Creating temp layer... ", end="")
        temp_layer = create_temp_mesh_layer(mesh, layer_name=self.temp_layer_name)
        print(f"Done! {time.time() - start}s")

        # Process raster-based data if needed
        if self.roughness_from_raster:
            if not self._process_roughness_from_raster(temp_layer, mesh.polygons):
                return None

        if self.losses_from_raster:
            if not self._process_losses_from_raster(temp_layer, mesh.polygons):
                return None

        # Refresh temp layer if raster data was processed to have the new values in the layer
        if self.losses_from_raster or self.roughness_from_raster:
            self.feedback.setProgressText("Refreshing temp layer...")
            start = time.time()
            print("Recreating temp layer... ", end="")
            temp_layer = create_temp_mesh_layer(mesh, layer_name=self.temp_layer_name)
            print(f"Done! {time.time() - start}s")

        if not self.temporal_mesh:
            if not self._save_mesh_to_gpkg(dao, mesh):
                return None

        self.feedback.setProgress(80)
        return temp_layer

    def _process_roughness_from_raster(self, temp_layer, triangles_df: pd.DataFrame) -> bool:
        """Process roughness values from raster layer."""
        self.feedback.setProgressText("Getting ground roughness from raster...")
        print("Getting ground roughness from raster... ", end="")
        start = time.time()

        fids, roughness = core.execute_ground_zonal_statistics(temp_layer, self.layers.roughness)
        triangles_df.loc[fids, "roughness"] = roughness

        print(f"Done! {time.time() - start}s")
        return True

    def _process_losses_from_raster(self, temp_layer, triangles_df: pd.DataFrame) -> bool:
        """Process losses values from raster layer."""
        self.feedback.setProgressText("Getting ground losses from raster...")
        print("Getting ground losses from raster... ", end="")
        start = time.time()

        fids, scs_cn = core.execute_ground_zonal_statistics(temp_layer, self.layers.losses)
        triangles_df.loc[fids, "scs_cn"] = scs_cn

        print(f"Done! {time.time() - start}s")
        return True

    def _save_mesh_to_gpkg(self, dao: DrGpkgDao, mesh: mesh_parser.Mesh) -> bool:
        """Save mesh data to GPKG file."""
        self.feedback.setProgressText("Saving mesh to GPKG file...")
        dao.execute_sql(f"""
            DELETE FROM cat_file
            WHERE name = '{self.mesh_name}'
        """)

        print("Dumping mesh data... ", end="")
        start = time.time()
        mesh_str, roof_str, losses_str, bridges_str = mesh_parser.dumps(mesh)
        print(f"Done! {time.time() - start}s")

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dao.execute_sql(f"""
            INSERT INTO cat_file (name, iber2d, roof, losses, bridge, timestamp, elements)
            VALUES (
                '{self.mesh_name}',
                '{mesh_str}',
                '{roof_str}',
                '{losses_str}',
                '{bridges_str}',
                '{timestamp}',
                {int(len(mesh.polygons))}
            )
        """)
        return True

    def _validate_inlets(self, temp_layer: QgsVectorLayer) -> bool:
        """Validate inlets in triangles."""
        if self.layers.inlet is not None:
            # Check for triangles with more than one inlet
            inlet_warning = validate_inlets_in_triangles(temp_layer, self.layers.inlet)
            if inlet_warning.hasFeatures():
                project = QgsProject.instance()
                group_name = "MESH INPUTS ERRORS & WARNINGS"
                tools_qt.add_layer_to_toc(inlet_warning, group_name, create_groups=True)
                project.layerTreeRoot().removeChildrenGroupWithoutLayers()
                iface.layerTreeView().model().sourceModel().modelReset.emit()

            # Refresh TOC
            iface.layerTreeView().model().sourceModel().modelReset.emit()
        return True

    def _complete_line_anchors_with_bridges(self, dao: DrGpkgDao, line_anchors: gpd.GeoDataFrame, bridge_layer: QgsVectorLayer) -> gpd.GeoDataFrame:
        """Add bridges to line anchors."""

        line_anchors = line_anchors.copy()
        line_anchors["geometry"] = line_anchors["geometry"].force_2d()

        if bridge_layer is None:
            return line_anchors

        bridges = layer_to_gdf(
            bridge_layer,
            ["code"],
            do_normalize=False
        )

        if len(bridges) == 0:
            print("No bridges found in the bridge layer.")
            return line_anchors

        rows = dao.get_rows("""
            SELECT bridge_code, distance
            FROM bridge_value
            ORDER BY distance
        """)
        distances = pd.DataFrame(rows, columns=["bridge_code", "distance"])  # type: ignore
        # Normalize distances by bridge length
        for value in distances.itertuples():
            bridge = dao.get_row(f"SELECT length FROM bridge WHERE code = '{value.bridge_code}'")
            if bridge is not None:
                distances.loc[value.Index, "distance"] = round(value.distance / bridge[0], 3)
        distances = distances.set_index("bridge_code")
        distances = distances.groupby("bridge_code")["distance"].apply(list)

        bridges.set_index("code", inplace=True)

        bridges["distance"] = bridges.index.map(distances)

        def make_bridge(row):
            line: shapely.LineString = row["geometry"]
            total_length = line.length

            distances = set()

            db_distances = row["distance"]
            if isinstance(db_distances, list):
                distances.update(db_distances)

            for vert in line.coords:
                dist = line.project(shapely.Point(vert)) / total_length
                distances.add(dist)

            points = []
            for distance in sorted(distances):
                point = line.interpolate(distance, normalized=True)
                points.append(point)

            geom = shapely.LineString(points)
            return geom

        bridges["geometry"] = bridges.apply(make_bridge, axis=1)
        bridges = bridges.drop(columns=["distance"])

        bridges["cellsize"] = np.inf  # Infinity so that it will not affect the triangulation (keeps the minimum cell size)

        return pd.concat([line_anchors, bridges], ignore_index=True)  # type: ignore

    def get_bridges_values_dict(self, dao: DrGpkgDao) -> dict:
        bridge_values_dict = {}
        rows = dao.get_rows("SELECT * FROM bridge_value ORDER BY bridge_code, distance ASC")
        assert rows is not None

        for value in rows:
            bridge = dao.get_row(f"SELECT length FROM bridge WHERE code = '{value['bridge_code']}'")
            if bridge is not None:
                length = bridge[0]
            else:
                continue

            if value["bridge_code"] not in bridge_values_dict.keys():
                bridge_values_dict[value["bridge_code"]] = []
            bridge_values_dict[value["bridge_code"]].append({
                "distance": round(value["distance"] / length, 3),
                "topelev": value["topelev"],
                "lowelev": value["lowelev"],
                "openingval": value["openingval"]
            })
        return bridge_values_dict
