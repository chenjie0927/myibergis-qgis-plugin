"""
This file is part of IberGIS
The program is free software: you can redistribute it and/or modify it under the terms of the GNU
General Public License as published by the Free Software Foundation, either version 3 of the License,
or (at your option) any later version.
"""
# -*- coding: utf-8 -*-
import os

from qgis.PyQt import QtCore
from qgis.PyQt.QtWidgets import QMainWindow, QSizePolicy
from qgis.PyQt.QtGui import QIcon

from qgis.gui import QgsMessageBar

from ... import global_vars


class DrMainWindow(QMainWindow):

    dlg_closed = QtCore.pyqtSignal()
    key_escape = QtCore.pyqtSignal()
    key_enter = QtCore.pyqtSignal()

    def __init__(self, parent=None):

        super().__init__(parent or global_vars.iface.mainWindow())
        self.setupUi(self)
        # Create message bar
        try:
            self._messageBar = QgsMessageBar()
            self.messageBar().setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            for idx in range(self.centralWidget().layout().count(), 0, -1):
                item = self.centralWidget().layout().itemAt(idx - 1)
                row, column, rowSpan, columnSpan = self.centralWidget().layout().getItemPosition(idx - 1)
                if item is not None:
                    self.centralWidget().layout().removeItem(item)
                    if item.widget() is not None:
                        self.centralWidget().layout().addWidget(item.widget(), row + 1, column, rowSpan, columnSpan)
                    elif item.layout() is not None:
                        self.centralWidget().layout().addLayout(item.layout(), row + 1, column, rowSpan, columnSpan)
            self.centralWidget().layout().addWidget(self.messageBar(), 0, 0, 1, -1)
        except Exception:
            self._messageBar = global_vars.iface.messageBar()

        # Set window icon
        icon_folder = f"{global_vars.plugin_dir}{os.sep}icons"
        icon_path = f"{icon_folder}{os.sep}dialogs{os.sep}102.png"
        ibergis_icon = QIcon(icon_path)
        self.setWindowIcon(ibergis_icon)

    def closeEvent(self, event):

        try:
            self.dlg_closed.emit()
            return super().closeEvent(event)
        except RuntimeError:
            # This exception jumps, for example, when closing the mincut dialog when it is in docker
            # RuntimeError: wrapped C/C++ object of type Mincut has been deleted
            pass

    def keyPressEvent(self, event):

        try:
            if event.key() == QtCore.Qt.Key.Key_Escape:
                self.key_escape.emit()
                return super().keyPressEvent(event)
            if event.key() == QtCore.Qt.Key.Key_Return or event.key() == QtCore.Qt.Key.Key_Enter:
                self.key_enter.emit()
                return super().keyPressEvent(event)
        except RuntimeError:
            # Multiples signals are emited when we use key_scape in order to close dialog
            pass

    def messageBar(self):
        return self._messageBar
