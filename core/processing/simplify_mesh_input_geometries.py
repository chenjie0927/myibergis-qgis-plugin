"""
This file is part of IberGIS
The program is free software: you can redistribute it and/or modify it under the terms of the GNU
General Public License as published by the Free Software Foundation, either version 3 of the License,
or (at your option) any later version.
"""
# -*- coding: utf-8 -*-

from qgis.core import (
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterVectorLayer,
    QgsProject,
    QgsVectorLayer,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDistance,
    QgsCoordinateReferenceSystem,
    QgsWkbTypes,
    QgsFeatureSink,
    QgsProcessingParameterFeatureSink,
    QgsFeature
)
from qgis.PyQt.QtCore import QCoreApplication
from ...lib import tools_qgis
from ...core.utils import Feedback, tools_dr
from ...core.threads import validatemesh
from ... import global_vars
from typing import Optional
from qgis import processing


class SimplifyMeshInputGeometries(QgsProcessingAlgorithm):
    """
    Class to simplify mesh input geometries.
    """
    GROUND_LAYER = 'GROUND_LAYER'
    ROOF_LAYER = 'ROOF_LAYER'
    TOLERANCE = 'TOLERANCE'
    PRESERVE_BOUNDARY = 'PRESERVE_BOUNDARY'
    SIMPLIFIED_ROOF_LAYER = 'SIMPLIFIED_ROOF_LAYER'
    SIMPLIFIED_GROUND_LAYER = 'SIMPLIFIED_GROUND_LAYER'

    preserve_boundary: bool = False
    tolerance: float = 1.0
    simplified_layer: QgsVectorLayer = None
    file_source: Optional[QgsVectorLayer] = None
    roof_layer: Optional[QgsVectorLayer] = None
    ground_layer: Optional[QgsVectorLayer] = None
    validation_layer_intersect: Optional[QgsVectorLayer] = None
    validation_layer_vert_edge: Optional[QgsVectorLayer] = None
    validation_layer_coverage: Optional[QgsVectorLayer] = None

    def initAlgorithm(self, config):
        """
        inputs and output of the algorithm
        """
        ground_layer_param = None
        try:
            ground_layer_param = tools_qgis.get_layer_by_tablename('ground')
        except Exception:
            pass
        roof_layer_param = None
        try:
            roof_layer_param = tools_qgis.get_layer_by_tablename('roof')
        except Exception:
            pass

        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.GROUND_LAYER,
                self.tr('Ground layer'),
                optional=False,
                types=[QgsProcessing.SourceType.VectorPolygon],
                defaultValue=ground_layer_param
            )
        )
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.ROOF_LAYER,
                self.tr('Roof layer'),
                optional=False,
                types=[QgsProcessing.SourceType.VectorPolygon],
                defaultValue=roof_layer_param
            )
        )
        self.addParameter(
            QgsProcessingParameterDistance(
                self.TOLERANCE,
                self.tr('Tolerance'),
                defaultValue=1.0,
                optional=False,
                minValue=0,
                maxValue=10000000.0
            )
        )
        boundary_param = QgsProcessingParameterBoolean(
            self.PRESERVE_BOUNDARY,
            self.tr('Preserve boundary'),
            defaultValue=False
        )
        boundary_param.setHelp(self.tr('When enabled the outside edges of the coverage will be preserved without simplification.'))
        self.addParameter(boundary_param)
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.SIMPLIFIED_GROUND_LAYER,
                self.tr('Simplified ground layer'),
                type=QgsProcessing.SourceType.TypeVectorPolygon
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.SIMPLIFIED_ROOF_LAYER,
                self.tr('Simplified roof layer'),
                type=QgsProcessing.SourceType.TypeVectorPolygon
            )
        )

    def processAlgorithm(self, parameters, context, feedback: Feedback):
        """
        main process algorithm of this tool
        """
        self.file_source = None
        self.roof_layer = None
        self.ground_layer = None
        self.bool_selected_features = False
        self.preserve_boundary = False
        self.tolerance = 1.0
        self.simplified_layer = None
        self.validation_layer_intersect = None
        self.validation_layer_vert_edge = None
        self.validation_layer_coverage = None

        # reading geodata
        feedback.setProgressText(self.tr('Merging roof and ground layers...'))
        feedback.setProgress(1)

        self.ground_layer = self.parameterAsVectorLayer(parameters, self.GROUND_LAYER, context)
        self.roof_layer = self.parameterAsVectorLayer(parameters, self.ROOF_LAYER, context)

        if self.ground_layer is None or self.roof_layer is None:
            feedback.pushWarning(self.tr('Error getting source layers.'))
            return {}

        # Merge roof and ground layers
        input_layer = processing.run("native:mergevectorlayers",
                                     {
                                         'LAYERS': [
                                             self.ground_layer,
                                             self.roof_layer
                                            ],
                                         'CRS': QgsCoordinateReferenceSystem('EPSG:' + str(global_vars.data_epsg)), 'OUTPUT': 'memory:'})
        self.file_source = input_layer['OUTPUT']

        if self.file_source is None:
            feedback.pushWarning(self.tr('Error merging roof and ground layers.'))
            return {}

        feedback.setProgress(12)

        self.preserve_boundary: bool = self.parameterAsBoolean(parameters, self.PRESERVE_BOUNDARY, context)
        self.tolerance: float = self.parameterAsDouble(parameters, self.TOLERANCE, context)

        feedback.setProgressText(self.tr('Simplifying geometries...'))

        # Simplify geometries
        try:
            result = processing.run("native:coveragesimplify", {
                    'INPUT': self.file_source,
                    'TOLERANCE': self.tolerance, 'PRESERVE_BOUNDARY': self.preserve_boundary, 'OUTPUT': 'memory:'})
            self.simplified_layer: QgsVectorLayer = result['OUTPUT']
        except Exception as e:
            feedback.pushWarning(self.tr(f'Error simplifying geometries. {e}'))
            self._validate_input_layers(feedback)
            return {}

        feedback.setProgress(50)

        # Create feature sinks for roof and ground layers
        (roof_sink, roof_dest_id) = self.parameterAsSink(
            parameters,
            self.SIMPLIFIED_ROOF_LAYER,
            context,
            self.roof_layer.fields(),
            QgsWkbTypes.Type.Polygon,
            self.simplified_layer.crs()
        )

        (ground_sink, ground_dest_id) = self.parameterAsSink(
            parameters,
            self.SIMPLIFIED_GROUND_LAYER,
            context,
            self.ground_layer.fields(),
            QgsWkbTypes.Type.Polygon,
            self.simplified_layer.crs()
        )

        if roof_sink is None or ground_sink is None:
            feedback.pushWarning(self.tr('Error creating feature sinks.'))
            return {}

        # Create dictionaries to store features by code
        roof_features = {}
        ground_features = {}
        for feature in self.roof_layer.getFeatures():
            roof_features[feature['code']] = feature
        for feature in self.ground_layer.getFeatures():
            ground_features[feature['code']] = feature

        # Process features and add to appropriate sink
        total = self.simplified_layer.featureCount()
        for i, feature in enumerate(self.simplified_layer.getFeatures()):
            if feedback.isCanceled():
                break

            if feature['layer'] == self.roof_layer.name():
                new_feature = QgsFeature(self.roof_layer.fields())
                new_feature.setGeometry(feature.geometry())
                new_feature.setAttributes(roof_features[feature['code']].attributes())
                roof_sink.addFeature(new_feature, QgsFeatureSink.Flag.FastInsert)
            elif feature['layer'] == self.ground_layer.name():
                new_feature = QgsFeature(self.ground_layer.fields())
                new_feature.setAttributes(ground_features[feature['code']].attributes())
                new_feature.setGeometry(feature.geometry())
                ground_sink.addFeature(new_feature, QgsFeatureSink.Flag.FastInsert)

            feedback.setProgress(tools_dr.lerp_progress(i / total * 100, 50, 99))

        feedback.setProgress(100)
        outputs = {
            self.SIMPLIFIED_ROOF_LAYER: roof_dest_id,
            self.SIMPLIFIED_GROUND_LAYER: ground_dest_id
        }
        return outputs

    def postProcessAlgorithm(self, context, feedback: Feedback):
        """ Add validation layers to project """

        # Find group
        group_name = "TEMPORAL"
        group = tools_qgis.find_toc_group(QgsProject.instance().layerTreeRoot(), group_name)
        if group is None:
            QgsProject.instance().layerTreeRoot().addGroup(group_name)
            group = QgsProject.instance().layerTreeRoot().findGroup(group_name)

        # Remove only previous validation layers
        project = QgsProject.instance()
        layer_ids = (x.id() for x in project.mapLayersByName("Intersection Errors") + project.mapLayersByName("Missing Vertex Errors"))
        project.removeMapLayers(layer_ids)

        if self.validation_layer_intersect is not None and self.validation_layer_intersect.featureCount() > 0:
            # Add validation layer
            QgsProject.instance().addMapLayer(self.validation_layer_intersect, False)
            group.addLayer(self.validation_layer_intersect)
            feedback.pushWarning(self.tr('Intersection errors found'))
        elif self.validation_layer_vert_edge is not None and self.validation_layer_vert_edge.featureCount() > 0:
            # Add validation layer
            QgsProject.instance().addMapLayer(self.validation_layer_vert_edge, False)
            group.addLayer(self.validation_layer_vert_edge)
            feedback.pushWarning(self.tr('Missing vertex errors found'))
        elif self.validation_layer_coverage is not None and self.validation_layer_coverage.featureCount() > 0:
            # Add validation layer
            # QgsProject.instance().addMapLayer(self.validation_layer_coverage, False)
            # group.addLayer(self.validation_layer_coverage)
            # feedback.pushWarning(self.tr('Coverage errors found'))
            feedback.pushWarning(self.tr('Coverage errors found. Merge "ground" and "roof" layers and use Validate Coverage processing to identify the errors.'))

        return {}

    def _validate_input_layers(self, feedback: Feedback):
        """ Validate input layers """
        feedback.setProgressText(self.tr('Validating input layers...'))

        # Validate intersection
        self.validation_layer_intersect = validatemesh.validate_intersect_v2(
            {
                "ground": self.ground_layer,
                "roof": self.roof_layer
            },
            feedback,
            True
        )
        if self.validation_layer_intersect is None:
            feedback.pushWarning("Intersection validation layer not found")

        if self.validation_layer_intersect is not None and self.validation_layer_intersect.featureCount() > 0:
            return

        # Validate missing vertex
        self.validation_layer_vert_edge = validatemesh.validate_vert_edge_v2(
            {
                "ground": self.ground_layer,
                "roof": self.roof_layer
            },
            feedback,
            True,
            tools_dr.get_tolerance_options()
        )
        if self.validation_layer_vert_edge is None:
            feedback.pushWarning("Missing vertex validation layer not found")

        if self.validation_layer_intersect is None and self.validation_layer_vert_edge is None:
            # Validate coverage
            result = processing.run("native:coveragevalidate", {'INPUT': self.file_source, 'GAP_WIDTH': 0, 'INVALID_EDGES': 'TEMPORARY_OUTPUT'})
            self.validation_layer_coverage = result['OUTPUT']  # TODO: Process returns a string instead of a layer
            if self.validation_layer_coverage is None and not result['IS_VALID']:
                feedback.pushWarning("Invalid Coverage. Use Validate Coverage processing to identify the errors.")
                return
            elif result['IS_VALID']:
                self.validation_layer_coverage = None

    def get_layer_type(self, layer: QgsVectorLayer) -> Optional[str]:
        for feature in layer.getFeatures():
            return feature['layer']
        return None

    def shortHelpString(self):
        return self.tr("""This algorithm simplifies polygon geometries in the ground and roof layers by reducing the number of vertices.

                        The tool uses a tolerance parameter to control the level of simplification while optionally preserving topology to maintain spatial relationships between features.

                        Outputs separate simplified layers for ground and roof features, reducing data complexity for faster mesh generation and processing.""")

    def helpUrl(self):
        return "https://github.com/drain-iber"

    def name(self):
        return 'SimplifyMeshInputGeometries'

    def displayName(self):
        return self.tr('Simplify Mesh Input Geometries')

    def tr(self, string: str):
        return QCoreApplication.translate('Processing', string)

    def createInstance(self):
        return SimplifyMeshInputGeometries()