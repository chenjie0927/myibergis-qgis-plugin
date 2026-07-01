-- inp_weir
DROP VIEW IF EXISTS vi_xsections;
DROP VIEW IF EXISTS vi_weirs;
DROP TRIGGER IF EXISTS "trg_ins_code_inp_weir";
DROP TRIGGER IF EXISTS trg_ins_inp_weir;
DROP TRIGGER IF EXISTS trg_upd_code_inp_weir;
DROP TRIGGER IF EXISTS trg_del_inp_weir;

ALTER TABLE inp_weir RENAME TO inp_weir_;

CREATE TABLE inp_weir (
    fid integer primary key,
    code text unique check (typeof(code) = 'text' or code = null),
    custom_code text unique check (typeof(custom_code) = 'text' or custom_code = null),
    descript text check (typeof(descript) = 'text' or descript = null),
    node_1 text check (typeof(node_1) = 'text' or node_1 = null),
    node_2 text check (typeof(node_2) = 'text' or node_2 = null),
    weir_type text check (typeof(weir_type) in ('text', null) and weir_type in ('ROADWAY', 'SIDEFLOW', 'TRANSVERSE', 'TRAPEZOIDAL', 'V-NOTCH')),
    geom1 real check (typeof(geom1) = 'real' or geom1 = null),
    geom2 real check (typeof(geom2) = 'real' or geom2 = null)  DEFAULT 0.00,
    geom3 real check (typeof(geom3) = 'real' or geom3 = null)  DEFAULT 0.00,
    geom4 real check (typeof(geom4) = 'real' or geom4 = null),
    elev real check (typeof(elev) = 'real' or elev = null),
    cd real check (typeof(cd) = 'real' or cd = null),
    cd2 real check (typeof(cd2) = 'real' or cd2 = null),
    flap text check (typeof(flap) in ('text', null) and flap in ('YES', 'NO')),
    ec integer check (typeof(ec) = 'integer' or ec = null),
    surcharge text check (typeof(surcharge) = 'text' or surcharge = null),
    road_width real check (typeof(road_width) = 'real' or road_width = null),
    road_surf text check (typeof(road_surf) in ('text', null) and road_surf in ('PAVED', 'GRAVEL')),
    curve text check (typeof(curve) = 'text' or curve = null),
    crest_height real check (typeof(crest_height)='real' or crest_height = null),
    annotation text check (typeof(annotation) = 'text' or annotation = null),
    geom geometry,
    FOREIGN KEY (curve) references cat_curve(idval) on update cascade on delete restrict,
    FOREIGN KEY (node_1) REFERENCES node (code) on update cascade on delete restrict,
    FOREIGN KEY (node_2) REFERENCES node (code) on update cascade on delete restrict
);

INSERT INTO inp_weir (fid, code, custom_code, descript, node_1, node_2, weir_type, geom1, geom2, geom3, geom4, elev, cd, cd2, flap, ec, surcharge, road_width, road_surf, curve, crest_height, annotation, geom)
SELECT fid, code, custom_code, descript, node_1, node_2, weir_type, geom1, geom2, geom3, geom4, elev, cd, cd2, flap, ec, surcharge, road_width, road_surf, curve, crest_height, annotation, geom FROM inp_weir_;

DROP TABLE IF EXISTS inp_weir_;

create view if not exists vi_xsections as
    select code as Link, shape as Shape, geom1 as Geom1, curve_transect as Geom2, 0 as Geom3, 0 as Geom4, barrels, culvert from inp_conduit where shape ='CUSTOM' union
    select code as Link, shape as Shape, curve_transect as Geom1, 0 as Geom2, 0 as Geom3, 0 as Geom4 , barrels, culvert from inp_conduit where shape='IRREGULAR'union
    select code as Link, shape as Shape, geom1 as Geom1, geom2 as Geom2, geom3 as Geom3 , geom4 as Geom4, barrels, culvert from inp_conduit where shape not in ('CUSTOM', 'IRREGULAR') union
    select code as Link, shape as Shape, geom1 as Geom1, geom2 as Geom2, null as Geom3, null as Geom4, null as barrels, null as culvert from inp_orifice union
    select code as Link, weir_type as Shape, geom1 as Geom1, geom2 as Geom2, null as Geom3, null as Geom4, null as barrels, null as culvert from inp_weir;

create view if not exists vi_weirs as
    select
    code as Name,
    node_1 as FromNode,
    node_2 as ToNode,
    weir_type as Type,
    crest_height as CrestHeigh,
    cd as Qcoeff,
    cd2 as EndCoeff,
    flap as FlapGate,
    ec as EndContrac,
    surcharge as Surcharge,
    road_width as RoadWidth,
    road_surf as RoadSurf,
    curve as CoeffCurve,
    annotation as Annotation,
    geom1 as Height,
    geom2 as Length,
    geom3 as SideSlope,
    geom
    from inp_weir;

create trigger "trg_ins_code_inp_weir" AFTER INSERT on "inp_weir" FOR EACH ROW BEGIN update inp_weir set code = 'W'||fid;END;
CREATE TRIGGER trg_ins_inp_weir AFTER INSERT ON inp_weir FOR EACH ROW BEGIN INSERT INTO arc (table_fid, code, geom, table_name) VALUES (NEW.fid, NEW.code, NEW.geom, 'inp_weir'); END;
CREATE TRIGGER trg_upd_code_inp_weir AFTER UPDATE of code, geom on inp_weir FOR EACH ROW BEGIN update arc set code = NEW.code, geom = NEW.geom where table_fid = NEW.fid and table_name = 'inp_weir'; END;
CREATE TRIGGER trg_del_inp_weir AFTER DELETE on inp_weir FOR EACH ROW BEGIN delete from arc where code = OLD.code and table_name = 'inp_weir'; END;




-- DELETE TRIGGERS
DROP TRIGGER IF EXISTS trg_ins_nodes_inp_conduit;
DROP TRIGGER IF EXISTS trg_upd_nodes_inp_conduit;
DROP TRIGGER IF EXISTS trg_ins_nodes_inp_weir;
DROP TRIGGER IF EXISTS trg_upd_nodes_inp_weir;
DROP TRIGGER IF EXISTS trg_ins_nodes_inp_pump;
DROP TRIGGER IF EXISTS trg_upd_nodes_inp_pump;
DROP TRIGGER IF EXISTS trg_ins_nodes_inp_orifice;
DROP TRIGGER IF EXISTS trg_upd_nodes_inp_orifice;
DROP TRIGGER IF EXISTS trg_ins_nodes_inp_outlet;
DROP TRIGGER IF EXISTS trg_upd_nodes_inp_outlet;


-- CREATE TRIGGERS
---- inp_conduit
CREATE TRIGGER trg_ins_nodes_inp_conduit AFTER INSERT ON inp_conduit FOR EACH ROW
BEGIN
    UPDATE inp_conduit SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_conduit'),
                0.1)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_conduit'),
                0.1)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE fid = NEW.fid;
END;

CREATE TRIGGER trg_upd_nodes_inp_conduit AFTER UPDATE OF geom ON inp_conduit FOR EACH ROW
BEGIN
    UPDATE inp_conduit SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_conduit'),
                0.1)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_conduit'),
                0.1)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE geom = NEW.geom;
END;


---- inp_weir
CREATE TRIGGER trg_ins_nodes_inp_weir AFTER INSERT ON inp_weir FOR EACH ROW
BEGIN
    UPDATE inp_weir SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_weir'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_weir'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE fid = NEW.fid;
END;

CREATE TRIGGER trg_upd_nodes_inp_weir AFTER UPDATE OF geom ON inp_weir FOR EACH ROW
BEGIN
    UPDATE inp_weir SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_weir'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_weir'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE geom = NEW.geom;
END;


---- inp_pump
CREATE TRIGGER trg_ins_nodes_inp_pump AFTER INSERT ON inp_pump FOR EACH ROW
BEGIN

    UPDATE inp_pump SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_pump'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_pump'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE fid = NEW.fid;
END;

CREATE TRIGGER trg_upd_nodes_inp_pump AFTER UPDATE OF geom ON inp_pump FOR EACH ROW
BEGIN
    UPDATE inp_pump SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_pump'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_pump'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE geom = NEW.geom;
END;


---- inp_orifice
CREATE TRIGGER trg_ins_nodes_inp_orifice AFTER INSERT ON inp_orifice FOR EACH ROW
BEGIN
    UPDATE inp_orifice SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_orifice'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_orifice'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE fid = NEW.fid;
END;

CREATE TRIGGER trg_upd_nodes_inp_orifice AFTER UPDATE OF geom ON inp_orifice FOR EACH ROW
BEGIN
    UPDATE inp_orifice SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_orifice'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_orifice'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE geom = NEW.geom;
END;


---- inp_outlet
CREATE TRIGGER trg_ins_nodes_inp_outlet AFTER INSERT ON inp_outlet FOR EACH ROW
BEGIN
    UPDATE inp_outlet SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_outlet'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_outlet'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE fid = NEW.fid;
END;

CREATE TRIGGER trg_upd_nodes_inp_outlet AFTER UPDATE OF geom ON inp_outlet FOR EACH ROW
BEGIN
    UPDATE inp_outlet SET
        node_2 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_outlet'),
                0.01)
        ), ST_EndPoint(NEW.geom)) LIMIT 1),
        node_1 = (SELECT node.code FROM node WHERE ST_Intersects(ST_Buffer(node.geom,
            COALESCE(
                (SELECT CAST(value AS REAL)
                FROM config_param_user
                WHERE parameter = 'edit_tol_review_outlet'),
                0.01)
        ), ST_StartPoint(NEW.geom)) LIMIT 1)
    WHERE geom = NEW.geom;
END;


-- INP_DWF AND INP_INFLOW
DROP VIEW IF EXISTS vi_dwf;
ALTER TABLE inp_dwf RENAME TO inp_dwf_;

CREATE TABLE inp_dwf (
    fid integer primary key,
    code text unique check (typeof(code) = 'text' or code = null),
    descript text check (typeof(descript) = 'text' or descript = null),
    format text check (typeof(format) = 'text' or format=null) default 'FLOW',
    avg_value real check (typeof(avg_value)='real' or avg_value = null) DEFAULT 0.0001,
    pattern1 text check (typeof(pattern1) = 'text' or pattern1 = null),
    pattern2 text check (typeof(pattern2) = 'text' or pattern2 = null),
    pattern3 text check (typeof(pattern3) = 'text' or pattern3 = null),
    pattern4 text check (typeof(pattern4) = 'text' or pattern4 = null),
    annotation text check (typeof(annotation) = 'text' or annotation = null),
    FOREIGN KEY (pattern1) REFERENCES cat_pattern(idval) on update cascade on delete restrict
    FOREIGN KEY (pattern2) REFERENCES cat_pattern(idval) on update cascade on delete restrict
    FOREIGN KEY (pattern3) REFERENCES cat_pattern(idval) on update cascade on delete restrict
    FOREIGN KEY (pattern4) REFERENCES cat_pattern(idval) on update cascade on delete restrict
);

INSERT INTO inp_dwf (fid, code, descript, format, avg_value, pattern1, pattern2, pattern3, pattern4, annotation)
SELECT fid, code, descript, format, avg_value, pattern1, pattern2, pattern3, pattern4, annotation FROM inp_dwf_;

DROP TABLE IF EXISTS inp_dwf_;

create view if not exists vi_dwf as
    select
    code as Name,
    format as Constituent,
    avg_value as Average_Value,
    pattern1 as Time_Pattern1,
    pattern2 as Time_Pattern2,
    pattern3 as Time_Pattern3,
    pattern4 as Time_Pattern4
    from inp_dwf;

-- inp_inflow
DROP VIEW IF EXISTS vi_inflows;
ALTER TABLE inp_inflow RENAME TO inp_inflow_;

CREATE TABLE inp_inflow (
    fid integer primary key,
    code text unique check (typeof(code) = 'text' or code = null),
    descript text check (typeof(descript) = 'text' or descript = null),
    timeseries text check (typeof(timeseries) = 'text' or timeseries = null),
    format text check (typeof(format) = 'text' or format =null) default 'FLOW',
    mfactor real check (typeof(mfactor) = 'real' or mfactor=null) default 1,
    sfactor real check (typeof(sfactor)='real' or sfactor=null) default 1,
    ufactor real check (typeof(ufactor)='real' or ufactor=null) default 1,
    base real check (typeof(base)='real' or base=null) default 0,
    pattern text check (typeof(pattern) = 'integer' or pattern=null),
    type text check(typeof(type)='text' or type=null),
    FOREIGN KEY (pattern) REFERENCES cat_pattern(idval) on update cascade on delete restrict
    FOREIGN KEY (timeseries) REFERENCES cat_timeseries(idval) on update cascade on delete restrict
);

INSERT INTO inp_inflow (fid, code, descript, timeseries, format, mfactor, sfactor, ufactor, base, pattern, type)
SELECT fid, code, descript, timeseries, format, mfactor, sfactor, ufactor, base, pattern, type FROM inp_inflow_;

DROP TABLE IF EXISTS inp_inflow_;

create view if not exists vi_inflows as
    select
    code as Name,
    format as Constituent,
    base as Baseline,
    pattern as Baseline_Pattern,
    timeseries as Time_Series,
    mfactor as Units_Factor,
    sfactor as Scale_Factor,
    type as Type
    from inp_inflow;

CREATE TRIGGER trg_validate_node_inp_dwf_ins BEFORE INSERT ON inp_dwf FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Unknown node code. Cannot insert into inp_dwf.')
    WHERE NEW.code IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM node WHERE code = NEW.code);
END;

CREATE TRIGGER trg_validate_node_inp_dwf_upd BEFORE UPDATE OF code ON inp_dwf FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Unknown node code. Cannot update inp_dwf.')
    WHERE NEW.code IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM node WHERE code = NEW.code);
END;

-- inp_inflow validation triggers
CREATE TRIGGER trg_validate_node_inp_inflow_ins BEFORE INSERT ON inp_inflow FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Unknown node code. Cannot insert into inp_inflow.')
    WHERE NEW.code IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM node WHERE code = NEW.code);
END;

CREATE TRIGGER trg_validate_node_inp_inflow_upd BEFORE UPDATE OF code ON inp_inflow FOR EACH ROW
BEGIN
    SELECT RAISE(ABORT, 'Unknown node code. Cannot update inp_inflow.')
    WHERE NEW.code IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM node WHERE code = NEW.code);
END;

-- Add cellsize to roof table
ALTER TABLE roof ADD COLUMN cellsize real CHECK (typeof(cellsize)='real' OR cellsize = NULL) DEFAULT 30.0;
