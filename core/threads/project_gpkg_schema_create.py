"""
This file is part of IberGIS
The program is free software: you can redistribute it and/or modify it under the terms of the GNU
General Public License as published by the Free Software Foundation, either version 3 of the License,
or (at your option) any later version.
"""
# -*- coding: utf-8 -*-
from qgis.PyQt.QtCore import pyqtSignal

import os

from .task import DrTask
from ..utils import tools_dr
from ...lib import tools_qt, tools_log
from ... import global_vars


class DrGpkgCreateSchemaTask(DrTask):

    task_finished = pyqtSignal(list)

    def __init__(self, admin, description, params, timer=None):

        super().__init__(description)
        self.admin = admin
        self.params = params
        self.dict_folders_process = {}
        self.db_exception = (None, None, None)  # error, sql, filepath
        self.timer = timer
        self.config_dao = None

        # # Manage buttons & other dlg-related widgets
        # # Disable dlg_readsql_create_project buttons
        # self.admin.dlg_readsql_create_project.btn_cancel_task.show()
        # self.admin.dlg_readsql_create_project.btn_accept.hide()
        # self.admin.dlg_readsql_create_project.btn_close.setEnabled(False)
        # try:
        #     self.admin.dlg_readsql_create_project.key_escape.disconnect()
        # except TypeError:
        #     pass

        # # Disable red 'X' from dlg_readsql_create_project
        # self.admin.dlg_readsql_create_project.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        # self.admin.dlg_readsql_create_project.show()
        # # Disable dlg_readsql buttons
        # self.admin.dlg_readsql.btn_close.setEnabled(False)

    def run(self):

        super().run()
        self.finish_execution = {'import_data': False}
        self.dict_folders_process = {}
        self.admin.total_sql_files = 0
        self.admin.current_sql_file = 0
        self.config_dao = global_vars.gpkg_dao_config.clone()
        msg = "Create schema: Executing function '{0}'"
        msg_params = ("main_execution",)
        tools_log.log_info(msg, msg_params=msg_params)
        status = self.main_execution()
        if not status:
            msg = "Function '{0}' returned {1}"
            msg_params = ("main_execution", "False",)
            tools_log.log_info(msg, msg_params=msg_params)
            return False
        return True

    def finished(self, result):

        super().finished(result)
        # # Enable dlg_readsql_create_project buttons
        # self.admin.dlg_readsql_create_project.btn_cancel_task.hide()
        # self.admin.dlg_readsql_create_project.btn_accept.show()
        # self.admin.dlg_readsql_create_project.btn_close.setEnabled(True)
        # # Enable red 'X' from dlg_readsql_create_project
        # self.admin.dlg_readsql_create_project.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, True)
        # self.admin.dlg_readsql_create_project.show()
        # # Disable dlg_readsql buttons
        # self.admin.dlg_readsql.btn_close.setEnabled(True)

        if self.isCanceled():
            if self.timer:
                self.timer.stop()
            self.setProgress(100)
            # Handle db exception
            if self.db_exception != (None, None, None):
                error, sql, filepath = self.db_exception
                tools_qt.manage_exception_db(error, sql, filepath=filepath)
            return

        # Handle exception
        if self.exception is not None:
            msg = f"<b>{tools_qt.tr('Key')}: </b>{self.exception}<br>"
            msg += f"<b>{tools_qt.tr('key container')}: </b>'body/data/ <br>"
            msg += f"<b>{tools_qt.tr('Python file')}: </b>{__name__} <br>"
            msg += f"<b>{tools_qt.tr('Python function')}:</b> {self.__class__.__name__} <br>"
            title = "Key on returned json from ddbb is missed."
            tools_qt.show_exception_message(msg, title)

        if self.timer:
            self.timer.stop()

        self.admin.manage_process_result()
        self.setProgress(100)

    def main_execution(self) -> bool:
        """ Main common execution """

        msg = "Creating GPKG '{0}'"
        msg_params = (self.admin.gpkg_name,)
        tools_log.log_info(msg, msg_params=msg_params)

        msg = "Create schema: Executing function '{0}'"
        msg_params = ("create_gpkg",)
        tools_log.log_info(msg, msg_params=msg_params)
        create_gpkg_status = self.admin.create_gpkg()
        if not create_gpkg_status:
            return False

        msg = "Create schema: Executing function '{0}'"
        msg_params = ("_check_database_connection",)
        tools_log.log_info(msg, msg_params=msg_params)
        connection_status = self.admin._check_database_connection(self.admin.gpkg_full_path, self.admin.gpkg_name)
        global_vars.gpkg_dao_data = self.admin.gpkg_dao_data
        if not connection_status:
            msg = "Function '{0}' returned False"
            msg_params = ("_check_database_connection",)
            tools_log.log_info(msg, msg_params=msg_params)
            return False

        msg = "Create schema: Executing function '{0}'"
        msg_params = ("main_execution",)
        tools_log.log_info(msg, msg_params=msg_params)
        status = self.admin.create_schema_main_execution()
        if not status:
            msg = "Function '{0}' returned {1}"
            msg_params = ("main_execution", "False",)
            tools_log.log_info(msg, msg_params=msg_params)
            return False 

        msg = "Create schema: Executing function '{0}'"
        msg_params = ("custom_execution",)
        tools_log.log_info(msg, msg_params=msg_params)
        status_custom = self.admin.create_schema_custom_execution(self.config_dao)
        if not status_custom:
            msg = "Function '{0}' returned {1}"
            msg_params = ("custom_execution", "False",)
            tools_log.log_info(msg, msg_params=msg_params)
            return False

        return True

    def custom_execution(self):
        """ Custom execution """

        example_data = self.params['example_data']
        msg = "Execute '{0}'"
        msg_params = ("custom_execution",)
        tools_log.log_info(msg, msg_params=msg_params)
        if self.admin.rdb_sample.isChecked() and example_data:
            tools_dr.set_config_parser('btn_admin', 'create_schema_type', 'rdb_sample', prefix=False)
            self.admin.load_sample_data()
        elif self.admin.rdb_data.isChecked():
            tools_dr.set_config_parser('btn_admin', 'create_schema_type', 'rdb_data', prefix=False)

    def calculate_number_of_files(self):
        """ Calculate total number of SQL to execute """

        total_sql_files = 0
        dict_process = {}
        list_process = ['load_base']

        for process_name in list_process:
            msg = "Create schema: Executing function '{0}'"
            msg_params = (f"get_number_of_files_process('{process_name}')",)
            tools_log.log_info(msg, msg_params=msg_params)
            dict_folders, total = self.get_number_of_files_process(process_name)
            total_sql_files += total
            msg = "Number of SQL files '{0}': {1}"
            msg_params = (process_name, total,)
            tools_log.log_info(msg, msg_params=msg_params)
            dict_process[process_name] = total
            self.dict_folders_process[process_name] = dict_folders

        return total_sql_files

    def get_number_of_files_process(self, process_name: str):
        """ Calculate number of files of all folders of selected @process_name """

        msg = "Create schema: Executing function '{0}'"
        msg_params = (f"get_folders_process('{process_name}')",)
        tools_log.log_info(msg, msg_params=msg_params)
        dict_folders = self.get_folders_process(process_name)
        if dict_folders is None:
            return dict_folders, 0

        number_of_files = 0
        for folder in dict_folders.keys():
            file_count = sum(len(files) for _, _, files in os.walk(folder))
            number_of_files += file_count
            dict_folders[folder] = file_count

        return dict_folders, number_of_files

    def get_folders_process(self, process_name):
        """ Get list of folders related with this @process_name """

        dict_folders = {}
        if process_name == 'load_base':
            dict_folders[os.path.join(self.admin.folder_software, self.admin.file_pattern_sys_gpkg)] = 0
            dict_folders[os.path.join(self.admin.folder_software, self.admin.file_pattern_ddl)] = 0
            dict_folders[os.path.join(self.admin.folder_software, self.admin.file_pattern_dml)] = 0
            dict_folders[os.path.join(self.admin.folder_software, self.admin.file_pattern_rtree)] = 0
            dict_folders[os.path.join(self.admin.folder_software, self.admin.file_pattern_trg)] = 0

        return dict_folders
