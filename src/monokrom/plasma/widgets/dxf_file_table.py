"""DXF-aware file table for the common overlay file chooser."""
from __future__ import annotations

import os

from PySide6.QtCore import Signal, Slot
from PySide6.QtCore import QFileInfo
from qtpyvcp.utilities.logger import getLogger
from qtpyvcp.widgets.dialogs import hideActiveDialog

from monokrom.common.widgets.file_list_view import MkFileTableView

LOG = getLogger(__name__)


class MkDxfFileTableView(MkFileTableView):
    """File browser restricted to DXF files.

    Unlike MkFileTableView this view does not load the selected file as a
    LinuxCNC NC program; it emits ``fileSelected`` for the DXF workspace.
    """

    fileSelected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model.setNameFilters(["*.dxf", "*.DXF"])
        default_dir = os.path.expanduser("~/Documents")
        if not os.path.isdir(default_dir):
            default_dir = os.path.expanduser("~")
        self.setRootPath(default_dir)

    @Slot()
    def setCurrentDirectory(self, directory: str) -> None:
        if directory and os.path.isdir(directory):
            self.setRootPath(directory)

    @Slot()
    def openSelectedItem(self, index=None):
        if index is None or index is False:
            selection = self.getSelection()
            if selection is None:
                return
            index = selection[0]

        absolute_path = self.model.filePath(index)
        file_info = QFileInfo(absolute_path)
        if file_info.isDir():
            self.model.setRootPath(absolute_path)
            self.setRootIndex(self.model.index(absolute_path))
            self.rootChanged.emit(absolute_path)
        elif file_info.isFile():
            if file_info.suffix().lower() != "dxf":
                LOG.warn("Unsupported DXF file type: %s", file_info.suffix())
                return
            hideActiveDialog()
            self.fileSelected.emit(absolute_path)
