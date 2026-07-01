-- check_project
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_check_project_arc_duplicate', '0.10');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_check_project_node_duplicate', '0.10');
-- validatemesh
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_intersect_min_overlap_area', '0.0000001');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_v2_nearby_buffer', '0.1');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_v2_polygon_proximity', '0.000001');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_v2_vertex_buffer', '0.000001');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_v2_vertex_proximity', '0.000001');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_neighbor_buffer', '1');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_poly_distance', '0.1');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_vert_edge_vert_distance', '0.1');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_validate_mesh_distance_default', '0.00001');
-- createmesh
INSERT INTO config_param_user
(parameter, value) -- 522
VALUES ('edit_tol_create_mesh_line_anchor_buffer', '0.01');
INSERT INTO config_param_user
(parameter, value) -- 862
VALUES ('edit_tol_create_mesh_bridge_buffer', '0.01');
-- review_inp
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_review_conduit', '0.1');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_review_weir', '0.01');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_review_pump', '0.01');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_review_orifice', '0.01');
INSERT INTO config_param_user
(parameter, value)
VALUES ('edit_tol_review_outlet', '0.01');


-- sys_message
UPDATE sys_message
SET "text" = 'Items duplicated with a tolerance of {0} ({1})'
WHERE id = 4;
UPDATE sys_message
SET "text" = 'No items duplicated with a tolerance of {0}'
WHERE id = 8;


-- config_form_fields
UPDATE config_form_fields
SET widgetcontrols = '{"setMultiline": false,"valueRelation": {"activated": true, "layer": "cat_landuses", "nullValue": true, "keyColumn": "idval", "valueColumn": "idval", "filterExpression": null}}'
WHERE formname = 'ground' AND formtype = 'form_feature' AND tabname = 'tabdata' AND columnname = 'landuse';
DELETE FROM config_form_fields
WHERE formname = 'inp_weir' AND formtype = 'form_feature' AND tabname = 'tabdata' AND columnname = 'offsetval';
UPDATE config_form_fields
SET "label" = 'offsetval'
WHERE formname = 'inp_weir' AND formtype = 'form_feature' AND tabname = 'tabdata' AND columnname = 'crest_height';

DELETE FROM config_form_fields WHERE (formname = 'inp_dwf' OR formname = 'inp_inflow') AND formtype = 'form_feature' AND tabname = 'tabdata' AND columnname = 'custom_code';
UPDATE config_form_fields SET iseditable = 1 WHERE (formname = 'inp_dwf' OR formname = 'inp_inflow') AND columnname = 'code' AND formtype = 'form_feature';
UPDATE config_form_fields SET layoutorder = layoutorder - 1 WHERE (formname = 'inp_dwf' OR formname = 'inp_inflow') AND formtype = 'form_feature' AND layoutorder >= 4;
UPDATE config_form_fields SET iseditable = 1 WHERE formtype = 'form_feature' AND columnname = 'custom_code';