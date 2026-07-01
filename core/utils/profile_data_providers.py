"""
This file is part of IberGIS
The program is free software: you can redistribute it and/or modify it under the terms of the GNU
General Public License as published by the Free Software Foundation, either version 3 of the License,
or (at your option) any later version.

Data provider abstraction layer for profile plotting
"""
# -*- coding: utf-8 -*-
from abc import ABC, abstractmethod
from typing import Dict, List, Tuple, Optional
import networkx as nx

from swmm_api.input_file.macros.collection import nodes_dict, links_dict
from swmm_api.input_file.macros.graph import get_path_subgraph
from swmm_api.input_file.sections import Junction, Storage, Conduit, Weir, Orifice, Outlet
from swmm_api.output_file import OBJECTS, VARIABLES


class ProfileDataProvider(ABC):
    """Abstract base class for profile data providers"""

    @abstractmethod
    def get_node_data(self, node_name: str) -> Dict:
        """
        Get node data for a specific node.
        
        Returns:
            dict with keys: elevation, max_depth, node_type
        """
        pass

    @abstractmethod
    def get_link_data(self, link_name: str) -> Dict:
        """
        Get link/arc data for a specific link.
        
        Returns:
            dict with keys: length, height, offset_upstream, offset_downstream, 
                           link_type, shape (optional)
        """
        pass

    @abstractmethod
    def get_path(self, start_node: str, end_node: str) -> Tuple[List[str], nx.DiGraph]:
        """
        Get the path from start_node to end_node.
        
        Returns:
            Tuple of (node_list, graph)
        """
        pass

    @abstractmethod
    def get_water_data(self, node_name: str, timestamp) -> Optional[Dict]:
        """
        Get water elevation data for a node at a specific timestamp.
        
        Returns:
            dict with keys: depth, flooding
            or None if no water data available (dry profile)
        """
        pass

    @abstractmethod
    def has_water_data(self) -> bool:
        """Returns True if this provider has water data (wet profile), False otherwise"""
        pass

    @abstractmethod
    def iter_stations(self, node_list: List[str], graph: nx.DiGraph) -> List[Tuple[str, float]]:
        """
        Iterate over nodes and calculate station (x-coordinate) for each.
        
        Returns:
            List of (node_name, station) tuples
        """
        pass


class SwmmDataProvider(ProfileDataProvider):
    """Data provider for SWMM inp/out files - supports wet profiles"""

    def __init__(self, inp, out=None, depth_agg_func=None):
        """
        Initialize SWMM data provider.
        
        Args:
            inp: SWMM input file object
            out: SWMM output file object (optional, for water data)
            depth_agg_func: Function to aggregate depth data (default: mean)
        """
        self.inp = inp
        self.out = out
        self.depth_agg_func = depth_agg_func

        # Cache for node and link dictionaries
        self._nodes = None
        self._links = None

    @property
    def nodes(self):
        if self._nodes is None:
            self._nodes = nodes_dict(self.inp)
        return self._nodes

    @property
    def links(self):
        if self._links is None:
            self._links = links_dict(self.inp)
        return self._links

    def get_node_data(self, node_name: str) -> Dict:
        """Get node data from SWMM inp"""
        n = self.nodes[node_name]

        elevation = n.elevation
        max_depth = 0
        node_type = type(n).__name__

        if isinstance(n, (Storage, Junction)):
            max_depth = n.depth_max

        return {
            'elevation': elevation,
            'max_depth': max_depth,
            'node_type': node_type
        }

    def get_link_data(self, link_name: str) -> Dict:
        """Get link data from SWMM inp"""
        link = self.links[link_name]

        height = 0
        if isinstance(link, Conduit):
            if link.name in self.inp.XSECTIONS:
                height = self.inp.XSECTIONS[link.name].height

            return {
                'length': link.length,
                'height': height,
                'offset_upstream': link.offset_upstream,
                'offset_downstream': link.offset_downstream,
                'link_type': 'Conduit'
            }
        elif isinstance(link, Weir):
            return {
                'length': 0,
                'height': 0,
                'offset_upstream': link.height_crest,
                'offset_downstream': link.height_crest,
                'link_type': 'Weir'
            }
        elif isinstance(link, Orifice):
            return {
                'length': 0,
                'height': 0,
                'offset_upstream': link.offset,
                'offset_downstream': link.offset,
                'link_type': 'Orifice'
            }
        elif isinstance(link, Outlet):
            return {
                'length': 0,
                'height': 0,
                'offset_upstream': link.offset,
                'offset_downstream': link.offset,
                'link_type': 'Orifice'
            }

        return {
            'length': 0,
            'height': 0,
            'offset_upstream': 0,
            'offset_downstream': 0,
            'link_type': type(link).__name__
        }

    def get_path(self, start_node: str, end_node: str) -> Tuple[List[str], nx.DiGraph]:
        """Get path using SWMM graph functions"""
        try:
            sub_list, sub_graph = get_path_subgraph(self.inp, start=start_node, end=end_node)
        except IndexError:
            raise ValueError(f"No path found between {start_node} and {end_node}")
        except Exception as e:
            raise ValueError(f"Error getting path between {start_node} and {end_node}: {e}")
        return sub_list, sub_graph

    def get_water_data(self, node_name: str, timestamp) -> Optional[Dict]:
        """Get water data from SWMM out file"""
        if self.out is None:
            return None

        try:
            nodes_depth_dic = self.out.get_part(OBJECTS.NODE, None, VARIABLES.NODE.DEPTH).to_dict()
            nodes_flooding_dic = self.out.get_part(OBJECTS.NODE, None, VARIABLES.NODE.FLOODING).to_dict()

            if node_name in nodes_depth_dic:
                node_depth = nodes_depth_dic[node_name]
                node_flooding = nodes_flooding_dic[node_name]

                if timestamp in node_depth:
                    return {
                        'depth': node_depth[timestamp],
                        'flooding': node_flooding[timestamp]
                    }
        except Exception:
            pass

        return None

    def has_water_data(self) -> bool:
        """SWMM provider has water data if out file is provided"""
        return self.out is not None

    def iter_stations(self, node_list: List[str], graph: nx.DiGraph) -> List[Tuple[str, float]]:
        """Calculate stations based on conduit lengths"""
        x = 0
        stations = []

        for node in node_list:
            stations.append((node, x))

            # Get following link
            out_edges = list(graph.out_edges(node))
            if out_edges:
                following_link_label = graph.get_edge_data(*out_edges[0])['label']
                if isinstance(following_link_label, list):
                    following_link_label = following_link_label[0]

                following_link = self.links[following_link_label]
                if isinstance(following_link, Conduit):
                    # Always add positive length (station increases along profile)
                    x += following_link.length
                else:
                    x += 1.5

        return stations


class GpkgDataProvider(ProfileDataProvider):
    """Data provider for GeoPackage database - supports only dry profiles"""

    def __init__(self, gpkg_dao):
        """
        Initialize GPKG data provider.
        
        Args:
            gpkg_dao: DrGpkgDao instance with active connection
        """
        self.dao = gpkg_dao

        # Cache for network graph
        self._graph = None

    def _get_node_info(self, node_code: str) -> Optional[Dict]:
        """Query node table to get table_name and table_fid"""
        sql = f"SELECT table_name, table_fid FROM node WHERE code = '{node_code}'"
        row = self.dao.get_row(sql)

        if row:
            return {
                'table_name': row['table_name'],
                'table_fid': row['table_fid']
            }
        return None

    def _get_arc_info(self, arc_code: str) -> Optional[Dict]:
        """Query arc table to get table_name and table_fid"""
        sql = f"SELECT table_name, table_fid FROM arc WHERE code = '{arc_code}'"
        row = self.dao.get_row(sql)

        if row:
            return {
                'table_name': row['table_name'],
                'table_fid': row['table_fid']
            }
        return None

    def get_node_data(self, node_name: str) -> Dict:
        """Get node data from GPKG"""
        node_info = self._get_node_info(node_name)

        if not node_info:
            return {
                'elevation': 0,
                'max_depth': 0,
                'node_type': 'Unknown'
            }

        table_name = node_info['table_name']

        # Query the specific node table
        if table_name == 'inp_outfall':
            sql = f"SELECT code, elev FROM {table_name} WHERE code = '{node_name}'"
        else:
            sql = f"SELECT code, elev, ymax FROM {table_name} WHERE code = '{node_name}'"
        row = self.dao.get_row(sql)

        if row:
            return {
                'elevation': row['elev'] if row['elev'] is not None else 0,
                'max_depth': row['ymax'] if table_name != 'inp_outfall' and row['ymax'] is not None else 0,
                'node_type': table_name.replace('inp_', '').upper()
            }

        return {
            'elevation': 0,
            'max_depth': 0,
            'node_type': table_name.replace('inp_', '').upper()
        }

    def get_link_data(self, link_name: str) -> Dict:
        """Get link data from GPKG"""
        arc_info = self._get_arc_info(link_name)

        if not arc_info:
            return {
                'length': 0,
                'height': 0,
                'offset_upstream': 0,
                'offset_downstream': 0,
                'link_type': 'Unknown'
            }

        table_name = arc_info['table_name']

        if table_name == 'inp_conduit':
            sql = f"""
                SELECT code, length, shape, geom1, z1, z2 
                FROM {table_name} 
                WHERE code = '{link_name}'
            """
            row = self.dao.get_row(sql)

            if row:
                # For conduits, geom1 is typically the diameter/height
                height = row['geom1'] if row['geom1'] is not None else 0

                return {
                    'length': row['length'] if row['length'] is not None else 0,
                    'height': height,
                    'offset_upstream': row['z1'] if row['z1'] is not None else 0,
                    'offset_downstream': row['z2'] if row['z2'] is not None else 0,
                    'link_type': 'CONDUIT',
                    'shape': row['shape']
                }

        elif table_name == 'inp_weir':
            sql = f"SELECT code, crest_height, geom1 FROM {table_name} WHERE code = '{link_name}'"
            row = self.dao.get_row(sql)

            if row:
                offset = row['crest_height'] if row['crest_height'] is not None else 0
                return {
                    'length': 0,
                    'height': 0,
                    'offset_upstream': offset,
                    'offset_downstream': offset,
                    'link_type': 'WEIR'
                }

        elif table_name == 'inp_orifice':
            sql = f"SELECT code, offsetval, geom1 FROM {table_name} WHERE code = '{link_name}'"
            row = self.dao.get_row(sql)

            if row:
                offset = row['offsetval'] if row['offsetval'] is not None else 0
                return {
                    'length': 0,
                    'height': 0,
                    'offset_upstream': offset,
                    'offset_downstream': offset,
                    'link_type': 'ORIFICE'
                }

        elif table_name == 'inp_outlet':
            sql = f"SELECT code, offsetval FROM {table_name} WHERE code = '{link_name}'"
            row = self.dao.get_row(sql)

            if row:
                offset = row['offsetval'] if row['offsetval'] is not None else 0
                return {
                    'length': 0,
                    'height': 0,
                    'offset_upstream': offset,
                    'offset_downstream': offset,
                    'link_type': 'OUTLET'
                }

        return {
            'length': 0,
            'height': 0,
            'offset_upstream': 0,
            'offset_downstream': 0,
            'link_type': table_name.replace('inp_', '').upper()
        }

    def _build_network_graph(self) -> nx.DiGraph:
        """Build network graph from GPKG database"""
        if self._graph is not None:
            return self._graph

        G = nx.DiGraph()

        # Query all nodes
        sql = "SELECT code FROM node"
        nodes = self.dao.get_rows(sql)
        if nodes:
            for row in nodes:
                G.add_node(row['code'])

        # Query all arcs (conduits, weirs, etc.)
        arc_tables = ['inp_conduit', 'inp_weir', 'inp_orifice', 'inp_pump', 'inp_outlet']

        for table in arc_tables:
            sql = f"SELECT code, node_1, node_2 FROM {table}"
            arcs = self.dao.get_rows(sql)
            if arcs:
                for row in arcs:
                    if row['node_1'] and row['node_2']:
                        G.add_edge(row['node_1'], row['node_2'], label=row['code'])

        self._graph = G
        return G

    def get_path(self, start_node: str, end_node: str) -> Tuple[List[str], nx.DiGraph]:
        """Get path from start to end node using networkx"""
        G = self._build_network_graph()

        try:
            # Find shortest path
            path = nx.shortest_path(G, start_node, end_node)

            # Create subgraph with only the path
            subgraph = G.subgraph(path).copy()

            return path, subgraph
        except nx.NetworkXNoPath:
            raise ValueError(f"No path found between {start_node} and {end_node}")
        except nx.NodeNotFound as e:
            raise ValueError(f"Node not found: {e}")
        except Exception as e:
            raise ValueError(f"Error getting path between {start_node} and {end_node}: {e}")

    def get_water_data(self, node_name: str, timestamp) -> Optional[Dict]:
        """GPKG provider does not have water data (dry profile)"""
        return None

    def has_water_data(self) -> bool:
        """GPKG provider does not have water data"""
        return False

    def iter_stations(self, node_list: List[str], graph: nx.DiGraph) -> List[Tuple[str, float]]:
        """Calculate stations based on conduit lengths from GPKG"""
        x = 0
        stations = []

        for node in node_list:
            stations.append((node, x))

            # Get following link
            out_edges = list(graph.out_edges(node))
            if out_edges:
                edge_data = graph.get_edge_data(*out_edges[0])
                link_code = edge_data['label']

                # Get link length
                link_data = self.get_link_data(link_code)
                if link_data['link_type'] == 'CONDUIT':
                    # Always add positive length (station increases along profile)
                    x += link_data['length']
                else:
                    x += 1.5

        return stations
