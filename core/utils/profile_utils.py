"""
This file is part of IberGIS
The program is free software: you can redistribute it and/or modify it under the terms of the GNU
General Public License as published by the Free Software Foundation, either version 3 of the License,
or (at your option) any later version.

@author: Esteban Sanudo

"""
# -*- coding: utf-8 -*-
import matplotlib.pyplot as plt
from matplotlib.widgets import Slider, Button
from qgis.PyQt.QtCore import QTimer

import pandas as pd

from .profile_data_providers import ProfileDataProvider, SwmmDataProvider, GpkgDataProvider


class COLS:
    INVERT_ELEV = 'SOK'
    IN_OFFSET = 'IN_OFF'
    OUT_OFFSET = 'OUT_OFF'
    CROWN_ELEV_IN = 'BUK_IN'
    CROWN_ELEV_OFF = 'BUK_OFF'
    GROUND_ELEV = 'GOK'  # rim elevation
    STATION = 'x'
    WATER = 'water'
    FLOODING = 'flooding'
    LABEL = 'label'
    LINK_TYPE_DOWNSTREAM = 'link_type_downstream'
    LINK_OFFSET_DOWNSTREAM = 'link_offset_downstream'


class ProfilePlotter:
    def __init__(self, data_provider: ProfileDataProvider, c_inv="black", c_ground_line="brown", ground_line_style="dashed", c_crown="black", c_ground="brown", c_ground_opacity=0.5, c_water="blue", c_pipe="grey", lw=1, mh_width=0.5, offset_ymax=0.5, offsets=0, zero_node=None):
        """
        Initialize ProfilePlotter with a data provider.
        
        Args:
            data_provider: ProfileDataProvider instance (SwmmDataProvider or GpkgDataProvider)
            c_inv: Color for invert elevation line
            c_ground_line: Color for ground line
            ground_line_style: Line style for ground line
            c_crown: Color for crown elevation
            c_ground: Color for ground fill
            c_ground_opacity: Opacity for ground fill
            c_water: Color for water
            c_pipe: Color for pipe fill
            lw: Line width
            mh_width: Manhole width in plot
            offset_ymax: Y-axis offset at top
            offsets: Offset mode (0 or 1)
            zero_node: Reference node for station zero
        """
        self.data_provider = data_provider
        self.c_inv = c_inv
        self.c_ground_line = c_ground_line
        self.ground_line_style = ground_line_style
        self.c_crown = c_crown
        self.c_ground = c_ground
        self.c_ground_opacity = c_ground_opacity
        self.c_water = c_water
        self.c_pipe = c_pipe
        self.lw = lw
        self.mh_width = mh_width
        self.offset_ymax = offset_ymax
        self.offsets = offsets
        self.zero_node = zero_node

    @classmethod
    def from_swmm(cls, inp, out=None, depth_agg_func=None, **kwargs):
        """
        Create ProfilePlotter from SWMM files.
        
        Args:
            inp: SWMM input file
            out: SWMM output file (optional, for water data)
            depth_agg_func: Function to aggregate depth data
            **kwargs: Additional styling parameters
        """
        provider = SwmmDataProvider(inp, out, depth_agg_func)
        return cls(provider, **kwargs)

    @classmethod
    def from_gpkg(cls, gpkg_dao, **kwargs):
        """
        Create ProfilePlotter from GeoPackage database.
        
        Args:
            gpkg_dao: DrGpkgDao instance with active connection
            **kwargs: Additional styling parameters
        """
        provider = GpkgDataProvider(gpkg_dao)
        return cls(provider, **kwargs)

    def get_longitudinal_data(self, start_node, end_node, timestamp=None):
        """
        Get longitudinal profile data from start_node to end_node.
        
        Args:
            start_node: Starting node code
            end_node: Ending node code
            timestamp: Timestamp for water data (only used if provider has water data)
        
        Returns:
            Dictionary with profile data
        """
        offsets = self.offsets
        zero_node = self.zero_node if self.zero_node else start_node

        # Get path from data provider
        sub_list, sub_graph = self.data_provider.get_path(start_node, end_node)

        keys = [COLS.STATION, COLS.IN_OFFSET, COLS.OUT_OFFSET, COLS.INVERT_ELEV,
                COLS.CROWN_ELEV_IN, COLS.CROWN_ELEV_OFF, COLS.GROUND_ELEV,
                COLS.WATER, COLS.FLOODING, COLS.LABEL, COLS.LINK_TYPE_DOWNSTREAM, COLS.LINK_OFFSET_DOWNSTREAM]

        res = {k: [] for k in keys}

        def _update_res(*args):
            for k, v in zip(keys, args):
                res[k].append(v)

        # Get stations from data provider
        stations_ = self.data_provider.iter_stations(sub_list, sub_graph)
        stations = dict(stations_)

        profile_height = 0
        in_off = 0
        out_off = 0

        for node, x in stations_:
            # Get node data from provider
            node_data = self.data_provider.get_node_data(node)
            sok = node_data['elevation']

            # Get water data if available
            water = None
            flooding = None
            if self.data_provider.has_water_data() and timestamp is not None:
                water_data = self.data_provider.get_water_data(node, timestamp)
                if water_data:
                    water = sok + water_data['depth']
                    flooding = water_data['flooding']

            # Get connected links
            in_edges = list(sub_graph.in_edges(node))
            out_edges = list(sub_graph.out_edges(node))

            # Prior link (upstream)
            if in_edges:
                prior_link_data = sub_graph.get_edge_data(*in_edges[0])
                prior_link_code = prior_link_data['label']
                if isinstance(prior_link_code, list):
                    prior_link_code = prior_link_code[0]

                prior_link = self.data_provider.get_link_data(prior_link_code)
                profile_height = prior_link['height']

                if prior_link['link_type'] == 'CONDUIT' or prior_link['link_type'] == 'Conduit':
                    if offsets == 0:
                        offset_to_use = prior_link['offset_downstream']
                        in_off = sok + offset_to_use
                    elif offsets == 1:
                        offset_to_use = prior_link['offset_downstream']
                        in_off = offset_to_use
                elif prior_link['link_type'] in ['WEIR', 'Weir', 'ORIFICE', 'Orifice', 'OUTLET', 'Outlet', 'PUMP', 'Pump']:
                    in_off = sok
            else:
                in_off = sok

            # Ground elevation
            if node_data['node_type'] == 'OUTFALL' or node_data['node_type'] == 'Outfall':
                gok = in_off + profile_height
            else:
                gok = sok + node_data['max_depth']

            buk_in = profile_height + in_off

            following_link_type = None
            # Following link (downstream)
            if out_edges:
                following_link_data = sub_graph.get_edge_data(*out_edges[0])
                following_link_code = following_link_data['label']
                if isinstance(following_link_code, list):
                    following_link_code = following_link_code[0]

                following_link = self.data_provider.get_link_data(following_link_code)
                profile_height = following_link['height']
                following_link_type = following_link['link_type']
                following_link_offset = following_link['offset_downstream']

                if following_link['link_type'] == 'CONDUIT' or following_link['link_type'] == 'Conduit':
                    if offsets == 0:
                        # If reversed, swap upstream/downstream offsets
                        offset_to_use = following_link['offset_upstream']
                        out_off = sok + offset_to_use
                    elif offsets == 1:
                        offset_to_use = following_link['offset_upstream']
                        out_off = offset_to_use
                elif following_link['link_type'] in ['WEIR', 'Weir', 'ORIFICE', 'Orifice', 'OUTLET', 'Outlet', 'PUMP', 'Pump']:
                    out_off = sok

                buk_off = profile_height + out_off
            else:
                buk_off = buk_in
                following_link_type = None
            _update_res(x - stations[zero_node], in_off, out_off, sok, buk_in, buk_off, gok, water, flooding, node, following_link_type, following_link_offset)

        return res

    def get_node_station(self, start_node, end_node, zero_node=None):
        """Get station positions for nodes along the profile"""
        sub_list, sub_graph = self.data_provider.get_path(start_node, end_node)
        stations_ = self.data_provider.iter_stations(sub_list, sub_graph)
        stations = dict(stations_)

        if zero_node:
            return self.set_zero_node(stations, zero_node)
        return stations

    def set_zero_node(self, stations, zero_node):
        """Adjust stations relative to a zero node"""
        return {node: stations[node] - stations[zero_node] for node in stations}

    @staticmethod
    def interpolate_x_at_intersection(x1, y1a, x2, y2a, y1b, y2b):
        """
        Returns the x point where the two lines intersect.
        Line A: (x1, y1a)-(x2, y2a)
        Line B: (x1, y1b)-(x2, y2b)
        """
        dy_a = y2a - y1a
        dy_b = y2b - y1b
        dy = (y1b - y1a)  # initial difference

        # Avoid division by zero
        if dy_a == dy_b:
            return None  # líneas paralelas

        frac = dy / (dy_a - dy_b)
        x_int = x1 + frac * (x2 - x1)
        y_int = y1a + frac * (y2a - y1a)
        return x_int, y_int

    def plot_longitudinal(self, start_node, end_node, timestamp=None, ax=None, add_node_labels=False):
        """
        Plot longitudinal profile.
        
        Args:
            start_node: Starting node code
            end_node: Ending node code
            timestamp: Timestamp for water data (only used if provider has water data)
            ax: Matplotlib axes (optional)
            add_node_labels: Whether to add node labels
        
        Returns:
            Tuple of (fig, ax)
        """
        res = self.get_longitudinal_data(start_node, end_node, timestamp)
        has_water = self.data_provider.has_water_data()

        if ax is None:
            fig, ax = plt.subplots()
        else:
            fig = ax.get_figure()

        # Calculate node width dynamically
        profile_length = res[COLS.STATION][-1] - res[COLS.STATION][0]
        dynamic_mh_width = profile_length * 0.015
        mh_width_to_use = dynamic_mh_width

        ax.set_axisbelow(True)
        ax.plot(res[COLS.STATION], res[COLS.GROUND_ELEV], c=self.c_ground_line, lw=self.lw, ls=self.ground_line_style)

        for i in range(len(res[COLS.STATION]) - 1):
            x = res[COLS.STATION][i]
            invert_elev = res[COLS.INVERT_ELEV][i]
            ground_elev = res[COLS.GROUND_ELEV][i]
            link_type = res[COLS.LINK_TYPE_DOWNSTREAM][i]

            x1 = res[COLS.STATION][i]
            x2 = res[COLS.STATION][i + 1]

            if link_type in ['WEIR', 'Weir', 'ORIFICE', 'Orifice', 'OUTLET', 'Outlet']:
                # Draw non-conduit link (weir, orifice, etc) using offset values
                # Check if offset is valid
                offset = res[COLS.LINK_OFFSET_DOWNSTREAM][i]
                # Convert offset to elevation based on mode
                if self.offsets == 0:
                    # Depth mode: offset is relative to node bottom
                    y1 = res[COLS.INVERT_ELEV][i] + offset
                else:
                    # Elevation mode: offset is absolute elevation
                    y1 = offset

                # Clamp to valid range (between invert and ground)
                if y1 < res[COLS.IN_OFFSET][i]:
                    y1 = res[COLS.IN_OFFSET][i]
                elif y1 > res[COLS.GROUND_ELEV][i]:
                    y1 = res[COLS.GROUND_ELEV][i]
                y2 = res[COLS.IN_OFFSET][i + 1]   # Connect to downstream side
                ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1, y2], color="black", lw=self.lw, zorder=12)
            elif link_type == 'PUMP' or link_type == 'Pump':
                # Draw pump from the bottom of the upstream node to the bottom of the downstream node
                y1 = res[COLS.OUT_OFFSET][i]
                y2 = res[COLS.IN_OFFSET][i + 1]
                ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1, y2], color="black", lw=self.lw, zorder=12)
            else:
                # Draw conduit
                diameter = res[COLS.CROWN_ELEV_OFF][i] - res[COLS.OUT_OFFSET][i]

                # Bottom of the conduit
                y1_down = res[COLS.OUT_OFFSET][i]
                y2_down = res[COLS.IN_OFFSET][i + 1]
                ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_down, y2_down], c="black", lw=self.lw, zorder=12)

                # Top of the conduit
                y1_top = res[COLS.CROWN_ELEV_OFF][i]
                y2_top = res[COLS.CROWN_ELEV_IN][i + 1]
                ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_top, y2_top], c="black", lw=self.lw, zorder=12)

                # Fill pipe
                ax.fill_between([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_down, y2_down], [y1_top, y2_top], color=self.c_pipe, alpha=1)

                # Only plot water if available
                if has_water and res[COLS.WATER][i] is not None and res[COLS.WATER][i + 1] is not None:
                    # Water elevation (clipped to the conduit)
                    water_elev_up = res[COLS.WATER][i]
                    water_elev_down = res[COLS.WATER][i + 1]
                    if water_elev_up <= y1_down:
                        water_elev_up = y1_down
                    if water_elev_down <= y2_down:
                        water_elev_down = y2_down
                    if water_elev_up >= y1_top:
                        water_elev_up = y1_top
                    if water_elev_down >= y2_top:
                        water_elev_down = y2_top

                    y1_w = water_elev_up
                    y2_w = water_elev_down

                    # Water line
                    ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_w, y2_w], c=self.c_water, lw=self.lw)

                    # Energy line (for surcharged conditions)
                    if res[COLS.WATER][i] >= y1_top or res[COLS.WATER][i + 1] >= y2_top:
                        y1_energy = res[COLS.WATER][i]
                        y2_energy = res[COLS.WATER][i + 1]
                        ax.plot([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_energy, y2_energy], c=self.c_water, lw=self.lw)

                        # Do they cross?
                        cross = (y1_energy - y1_top) * (y2_energy - y2_top) < 0

                        if cross:
                            # If they cross, find the intersection point
                            x_int, y_int = self.interpolate_x_at_intersection(
                                x1, y1_energy, x2, y2_energy, y1_top, y2_top
                            )

                            # Left subsegment
                            if y1_energy > y1_top:
                                ax.fill_between([x1 + (mh_width_to_use / 2), x_int - (mh_width_to_use / 2)], [y1_down, y_int - diameter], [y1_top, y_int], color=self.c_water, alpha=1, zorder=10)
                            else:
                                ax.fill_between([x1 + (mh_width_to_use / 2), x_int - (mh_width_to_use / 2)], [y1_down, y_int - diameter], [y1_energy, y_int], color=self.c_water, alpha=1, zorder=10)

                            # Right subsegment
                            if y2_energy < y2_top:
                                ax.fill_between([x_int + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y_int - diameter, y2_energy], [y_int, y2_energy], color=self.c_water, alpha=1, zorder=10)
                            else:
                                ax.fill_between([x_int + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y_int, y2_down], [y_int, y2_top], color=self.c_water, alpha=1, zorder=10)

                    # Fill water
                    ax.fill_between([x1 + (mh_width_to_use / 2), x2 - (mh_width_to_use / 2)], [y1_w, y2_w], [y1_down, y2_down], color=self.c_water, alpha=1)

            bottom = ax.get_ylim()[0]

        # Draw manholes at all nodes
        for i in range(len(res[COLS.STATION])):
            x = res[COLS.STATION][i]
            invert_elev = res[COLS.INVERT_ELEV][i]
            ground_elev = res[COLS.GROUND_ELEV][i]

            altura_total = ground_elev - invert_elev
            rect = plt.Rectangle((x - mh_width_to_use / 2, invert_elev), mh_width_to_use, altura_total,
                                    edgecolor='black', facecolor=self.c_pipe, lw=self.lw, alpha=1, zorder=14)
            ax.add_patch(rect)

            # Only draw water in manhole if water data available
            if has_water and res[COLS.WATER][i] is not None:
                water_elev = res[COLS.WATER][i]
                io_flooding = res[COLS.FLOODING][i]

                rect_water = plt.Rectangle((x - mh_width_to_use / 2, invert_elev), mh_width_to_use, water_elev - invert_elev,
                                            edgecolor='black', facecolor=self.c_water, alpha=1, zorder=14)
                ax.add_patch(rect_water)

                # Add flooding text
                if io_flooding is not None:
                    ax.text(x, ground_elev + 0.1, f"{io_flooding:.2f}",
                            ha='center', va='bottom', fontsize=8, rotation=0, color='red', zorder=15)

        ax.fill_between(res[COLS.STATION], bottom, res[COLS.GROUND_ELEV], color=self.c_ground, alpha=self.c_ground_opacity, zorder=0)

        ax.grid(True, zorder=-10)

        margin = 0.015
        plot_length = res[COLS.STATION][-1] - res[COLS.STATION][0]
        ax.set_xlim(res[COLS.STATION][0] - plot_length * margin, res[COLS.STATION][-1] + plot_length * margin)
        ax.set_ylim(bottom=bottom, top=(max(res[COLS.GROUND_ELEV]) + self.offset_ymax))

        secax = ax.secondary_xaxis('top')
        secax.set_xticks(res[COLS.STATION], minor=False)
        secax.set_xticklabels(res[COLS.LABEL], rotation=90, minor=False)
        secax.grid(axis='x', ls=':', color='grey', which='major')

        # Title varies based on whether water data is available
        title = f"Start node: {start_node}, End node: {end_node}"
        if has_water and timestamp is not None:
            title += f"\nTimestamp: {timestamp} (Wet Profile)"
        else:
            title += "\n(Dry Profile)"
        ax.set_title(title)

        for x in res[COLS.STATION]:
            ax.axvline(x, color='black', linestyle=':', linewidth=1, zorder=15)

        return fig, ax

    def show_with_slider(self, start_node, end_node, write_time_step, custom_start, custom_end):
        """
        Show animated profile with time slider (only for wet profiles with water data).
        
        Args:
            start_node: Starting node code
            end_node: Ending node code
            write_time_step: Time step frequency
            custom_start: Start datetime
            custom_end: End datetime
        
        Raises:
            ValueError: If data provider doesn't have water data
        """
        if not self.data_provider.has_water_data():
            raise ValueError("Slider animation only available for profiles with water data (SWMM output files)")

        timestamp_range = pd.date_range(start=custom_start, end=custom_end, freq=write_time_step)
        fig, ax = plt.subplots()
        plt.subplots_adjust(bottom=0.3)
        self.plot_longitudinal(start_node, end_node, timestamp_range[0], ax=ax)
        slider_ax = fig.add_axes((0.15, 0.1, 0.7, 0.03))
        slider = Slider(slider_ax, 'Timestep', 0, len(timestamp_range) - 1, valinit=0, valstep=1)

        play_ax = fig.add_axes((0.45, 0.02, 0.1, 0.05))
        play_button = Button(play_ax, 'Play')
        is_playing = {'value': False}

        timer = QTimer()
        timer.setInterval(200)  # ms

        def update(val):
            ax.clear()
            self.plot_longitudinal(start_node, end_node, timestamp_range[int(slider.val)], ax=ax)
            fig.canvas.draw_idle()

        slider.on_changed(update)

        def play(event):
            if not is_playing['value']:
                is_playing['value'] = True
                play_button.label.set_text('Pause')
                timer.start()
            else:
                is_playing['value'] = False
                play_button.label.set_text('Play')
                timer.stop()

        def advance():
            current = int(slider.val)
            if current < len(timestamp_range) - 1:
                slider.set_val(current + 1)
            else:
                is_playing['value'] = False
                play_button.label.set_text('Play')
                timer.stop()

        play_button.on_clicked(play)
        timer.timeout.connect(advance)
        plt.tight_layout()
        plt.subplots_adjust(bottom=0.2)
        plt.show()
