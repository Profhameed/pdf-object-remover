import math
import os
import shutil
import sys
import tempfile

import fitz
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QImage, QIntValidator, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QStyle,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class PDFView(QGraphicsView):
    resized = Signal()
    wheel_navigated = Signal(int)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    def wheelEvent(self, event):
        if self.dragMode() == QGraphicsView.DragMode.ScrollHandDrag:
            super().wheelEvent(event)
            return

        self.wheel_navigated.emit(event.angleDelta().y())
        event.accept()


class PDFImageRemover(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Object Remover")
        self.resize(1280, 850)
        self.setMinimumSize(1000, 700)
        self.setStyleSheet(
            """
            QMainWindow {
                background: #f5f7fa;
            }
            QToolBar {
                background: #ffffff;
                border: none;
                border-bottom: 1px solid #dfe3e8;
                spacing: 6px;
                padding: 8px 12px;
            }
            QToolButton {
                color: #344054;
                border: 1px solid transparent;
                border-radius: 6px;
                padding: 7px 10px;
            }
            QToolButton:hover {
                background: #f2f4f7;
                border-color: #e4e7ec;
            }
            QToolButton:pressed {
                background: #e9edf2;
            }
            QToolButton:disabled {
                color: #98a2b3;
            }
            QPushButton {
                color: #344054;
                background: #ffffff;
                border: 1px solid #d0d5dd;
                border-radius: 6px;
                padding: 6px 11px;
            }
            QPushButton:hover {
                background: #f8fafc;
                border-color: #98a2b3;
            }
            QPushButton:pressed {
                background: #eef2f6;
            }
            QPushButton:disabled {
                color: #98a2b3;
                background: #f8fafc;
            }
            QGroupBox {
                color: #344054;
                background: #ffffff;
                border: 1px solid #e0e5ec;
                border-radius: 8px;
                margin-top: 12px;
                padding: 12px 10px 10px;
                font-weight: 600;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 5px;
            }
            QCheckBox {
                color: #344054;
                spacing: 8px;
            }
            QLabel {
                color: #475467;
            }
            QLineEdit {
                color: #344054;
                background: #ffffff;
                border: 1px solid #d0d5dd;
                border-radius: 5px;
                padding: 5px;
            }
            QLineEdit:focus {
                border-color: #528bff;
            }
            QTreeWidget {
                color: #344054;
                background: #ffffff;
                alternate-background-color: #f8fafc;
                border: 1px solid #e0e5ec;
                border-radius: 5px;
                outline: 0;
            }
            QTreeWidget::item {
                padding: 5px 4px;
                border-bottom: 1px solid #edf0f3;
            }
            QTreeWidget::item:selected {
                color: #1d2939;
                background: #e8f0fe;
            }
            QHeaderView::section {
                color: #475467;
                background: #f3f5f8;
                border: none;
                border-bottom: 1px solid #dfe3e8;
                padding: 7px 6px;
                font-weight: 600;
            }
            QStatusBar {
                color: #667085;
                background: #ffffff;
                border-top: 1px solid #dfe3e8;
            }
            QSlider::groove:horizontal {
                height: 4px;
                background: #e4e7ec;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                width: 14px;
                margin: -5px 0;
                background: #528bff;
                border: 1px solid #3b73e6;
                border-radius: 7px;
            }
            """
        )

        self.doc = None
        self.filepath = None
        self.original_backup_path = None
        self.current_page_num = 0
        self.page_objects = []
        self.zoom_factor = 1.0
        self.manual_zoom = False
        self.user_zoom_level = 1.0
        self.highlight_rect_item = None
        self.page_pixmap_item = None

        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.setInterval(250)
        self.resize_timer.timeout.connect(self.render_page)

        self._create_actions()
        self._create_ui()

    def _create_actions(self):
        style = self.style()
        self.open_action = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton),
            "Open PDF",
            self,
        )
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.upload_pdf)

        self.remove_action = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_TrashIcon),
            "Remove Selected Object",
            self,
        )
        self.remove_action.triggered.connect(self.remove_object)
        self.remove_action.setEnabled(False)

        self.save_action = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
            "Save File",
            self,
        )
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self.save_file)
        self.save_action.setEnabled(False)

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(self.open_action)
        file_menu.addAction(self.save_action)
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.close, QKeySequence.StandardKey.Quit)

    def _create_ui(self):
        toolbar = QToolBar("Document")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(18, 18))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        toolbar.addAction(self.open_action)
        toolbar.addAction(self.remove_action)
        toolbar.addAction(self.save_action)
        toolbar.addSeparator()

        toolbar.addWidget(QLabel("Zoom"))
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 500)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(180)
        self.zoom_slider.setEnabled(False)
        self.zoom_slider.valueChanged.connect(self.on_zoom_slider_change)
        toolbar.addWidget(self.zoom_slider)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(45)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        toolbar.addWidget(self.zoom_label)

        self.reset_zoom_button = QPushButton("Reset")
        self.reset_zoom_button.setEnabled(False)
        self.reset_zoom_button.clicked.connect(self.reset_zoom)
        toolbar.addWidget(self.reset_zoom_button)

        central_widget = QWidget()
        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(10, 10, 10, 8)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root_layout.addWidget(splitter)

        viewer_panel = QWidget()
        viewer_layout = QVBoxLayout(viewer_panel)
        viewer_layout.setContentsMargins(0, 0, 8, 0)
        viewer_layout.setSpacing(8)

        self.scene = QGraphicsScene(self)
        self.viewer = PDFView()
        self.viewer.setScene(self.scene)
        self.viewer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewer.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.viewer.setBackgroundBrush(QColor("#edf1f5"))
        self.viewer.resized.connect(self.on_view_resized)
        self.viewer.wheel_navigated.connect(self.on_mouse_wheel)
        viewer_layout.addWidget(self.viewer, 1)

        self.empty_state_item = QGraphicsSimpleTextItem("Open a PDF to get started")
        self.empty_state_item.setBrush(self.palette().brush(self.palette().ColorRole.PlaceholderText))
        self.scene.addItem(self.empty_state_item)
        self._center_empty_state()

        navigation = QHBoxLayout()
        navigation.setContentsMargins(4, 2, 4, 2)
        self.prev_button = QPushButton("Previous")
        self.prev_button.setEnabled(False)
        self.prev_button.clicked.connect(self.prev_page)
        navigation.addWidget(self.prev_button)

        navigation.addSpacing(8)
        navigation.addWidget(QLabel("Page"))
        self.page_entry = QLineEdit("1")
        self.page_entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_entry.setFixedWidth(58)
        self.page_entry.setValidator(QIntValidator(1, 1_000_000, self))
        self.page_entry.setEnabled(False)
        self.page_entry.returnPressed.connect(self.go_to_page_from_entry)
        navigation.addWidget(self.page_entry)

        self.page_count_label = QLabel("of 0")
        navigation.addWidget(self.page_count_label)
        self.go_to_button = QPushButton("Go")
        self.go_to_button.setEnabled(False)
        self.go_to_button.clicked.connect(self.go_to_page_from_entry)
        navigation.addWidget(self.go_to_button)

        self.page_slider = QSlider(Qt.Orientation.Horizontal)
        self.page_slider.setRange(1, 1)
        self.page_slider.setEnabled(False)
        self.page_slider.valueChanged.connect(self.on_slider_change)
        navigation.addWidget(self.page_slider, 1)

        self.next_button = QPushButton("Next")
        self.next_button.setEnabled(False)
        self.next_button.clicked.connect(self.next_page)
        navigation.addWidget(self.next_button)
        viewer_layout.addLayout(navigation)
        splitter.addWidget(viewer_panel)

        side_panel = QWidget()
        side_layout = QVBoxLayout(side_panel)
        side_layout.setContentsMargins(8, 0, 0, 0)
        side_layout.setSpacing(12)

        options_group = QGroupBox("Removal options")
        options_layout = QVBoxLayout(options_group)
        self.remove_all_pages_check = QCheckBox("Apply to all pages")
        self.remove_all_pages_check.setChecked(True)
        options_layout.addWidget(self.remove_all_pages_check)
        all_pages_hint = QLabel("When off, only the current page is changed.")
        all_pages_hint.setWordWrap(True)
        options_layout.addWidget(all_pages_hint)

        self.text_by_location_check = QCheckBox("Match text by location")
        self.text_by_location_check.setChecked(True)
        options_layout.addWidget(self.text_by_location_check)
        text_hint = QLabel("When off, matching text is removed wherever it appears.")
        text_hint.setWordWrap(True)
        options_layout.addWidget(text_hint)
        side_layout.addWidget(options_group)

        objects_group = QGroupBox("Objects on this page")
        objects_layout = QVBoxLayout(objects_group)
        self.objects_tree = QTreeWidget()
        self.objects_tree.setColumnCount(2)
        self.objects_tree.setHeaderLabels(["Type", "Details"])
        self.objects_tree.setRootIsDecorated(False)
        self.objects_tree.setAlternatingRowColors(True)
        self.objects_tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.objects_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.objects_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.objects_tree.currentItemChanged.connect(self.on_object_select)
        objects_layout.addWidget(self.objects_tree)
        side_layout.addWidget(objects_group, 1)
        splitter.addWidget(side_panel)
        splitter.setSizes([850, 360])
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

        self.setCentralWidget(central_widget)
        self.statusBar().showMessage("Open a PDF to get started")

    def upload_pdf(self):
        filepath, _ = QFileDialog.getOpenFileName(
            self,
            "Open PDF",
            "",
            "PDF files (*.pdf);;All files (*)",
        )
        if not filepath:
            return

        new_doc = None
        try:
            new_doc = fitz.open(filepath)
            if not new_doc.page_count:
                new_doc.close()
                QMessageBox.critical(self, "Invalid PDF", "The selected PDF has no pages.")
                return

            if self.doc:
                self.doc.close()
            self.doc = new_doc
            self.filepath = filepath
            self.original_backup_path = None
            self.current_page_num = 0
            self.manual_zoom = False
            self.user_zoom_level = 1.0

            self.page_slider.setRange(1, self.doc.page_count)
            self.page_slider.setEnabled(True)
            self.page_entry.setEnabled(True)
            self.go_to_button.setEnabled(True)
            self.zoom_slider.setEnabled(True)
            self.reset_zoom_button.setEnabled(True)
            self.save_action.setEnabled(True)
            self.render_page()
            self.statusBar().showMessage(f"Loaded {os.path.basename(filepath)}")
        except Exception as error:
            if new_doc and new_doc is not self.doc:
                new_doc.close()
            QMessageBox.critical(self, "Open Error", f"Could not open the PDF:\n{error}")

    def render_page(self, page_num=None):
        if page_num is not None:
            self.current_page_num = page_num
        if not self.doc:
            return

        self.objects_tree.clear()
        self.page_objects = []
        self.remove_action.setEnabled(False)
        self.highlight_rect_item = None

        page = self.doc.load_page(self.current_page_num)
        page_rect = page.rect
        viewport_size = self.viewer.viewport().size()
        viewport_width = max(viewport_size.width(), 1)
        viewport_height = max(viewport_size.height(), 1)

        if self.manual_zoom:
            self.zoom_factor = self.user_zoom_level
        else:
            self.zoom_factor = min(
                viewport_width / page_rect.width,
                viewport_height / page_rect.height,
                1.0,
            )
            self.user_zoom_level = self.zoom_factor

        self.zoom_label.setText(f"{int(self.zoom_factor * 100)}%")
        if not self.manual_zoom:
            self.zoom_slider.blockSignals(True)
            self.zoom_slider.setValue(int(self.zoom_factor * 100))
            self.zoom_slider.blockSignals(False)

        self.viewer.setDragMode(
            QGraphicsView.DragMode.ScrollHandDrag
            if self.manual_zoom
            else QGraphicsView.DragMode.NoDrag
        )

        pix = page.get_pixmap(
            matrix=fitz.Matrix(self.zoom_factor, self.zoom_factor),
            alpha=False,
        )
        image = QImage(
            pix.samples,
            pix.width,
            pix.height,
            pix.stride,
            QImage.Format.Format_RGB888,
        ).copy()
        pixmap = QPixmap.fromImage(image)

        self.scene.clear()
        self.page_pixmap_item = self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(self.page_pixmap_item.boundingRect())
        self.viewer.centerOn(self.page_pixmap_item)
        self.list_page_objects()
        self.update_nav_controls()

    def _add_page_object(self, obj, kind, details):
        item = QTreeWidgetItem([kind, details])
        item.setData(0, Qt.ItemDataRole.UserRole, len(self.page_objects))
        self.page_objects.append(obj)
        self.objects_tree.addTopLevelItem(item)

    def list_page_objects(self):
        if not self.doc:
            return
        page = self.doc.load_page(self.current_page_num)

        for img_info in page.get_images(full=True):
            bbox = page.get_image_bbox(img_info)
            self._add_page_object(
                {"type": "image", "bbox": bbox, "xref": img_info[0]},
                "Image",
                f"ID {img_info[0]} - {img_info[2]} x {img_info[3]} px",
            )

        for path in page.get_drawings():
            self._add_page_object(
                {"type": "vector", "bbox": path["rect"], "path": path},
                "Vector",
                f"Type: {path['type']}",
            )

        for block in page.get_text("blocks"):
            if block[6] != 0:
                continue
            bbox = fitz.Rect(block[:4])
            text_content = block[4].strip()
            if not text_content:
                continue
            snippet = (text_content[:40] + "...") if len(text_content) > 40 else text_content
            self._add_page_object(
                {"type": "text", "bbox": bbox, "content": text_content},
                "Text",
                snippet.replace("\n", " "),
            )

    def on_object_select(self, current, previous=None):
        if not current:
            self.remove_action.setEnabled(False)
            return

        object_index = current.data(0, Qt.ItemDataRole.UserRole)
        obj = self.page_objects[object_index]
        bbox = obj["bbox"]
        if self.highlight_rect_item:
            self.scene.removeItem(self.highlight_rect_item)

        rect = fitz.Rect(
            bbox.x0 * self.zoom_factor,
            bbox.y0 * self.zoom_factor,
            bbox.x1 * self.zoom_factor,
            bbox.y1 * self.zoom_factor,
        )
        self.highlight_rect_item = QGraphicsRectItem(
            rect.x0,
            rect.y0,
            rect.width,
            rect.height,
        )
        self.highlight_rect_item.setPen(QPen(QColor("#e5484d"), 2))
        self.highlight_rect_item.setZValue(1)
        self.scene.addItem(self.highlight_rect_item)
        self.remove_action.setEnabled(obj.get("type") in {"image", "text", "vector"})

    def remove_object(self):
        item = self.objects_tree.currentItem()
        if not item:
            return
        obj = self.page_objects[item.data(0, Qt.ItemDataRole.UserRole)]

        if obj["type"] == "image":
            self.remove_image_by_xref(obj)
        elif obj["type"] == "text":
            if self.text_by_location_check.isChecked():
                self.remove_text_by_location(obj)
            else:
                self.remove_text_by_content(obj)
        elif obj["type"] == "vector":
            self.remove_vector(obj)

    def _confirm(self, title, text):
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        return QMessageBox.question(
            self,
            title,
            text,
            buttons,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _show_info(self, title, text):
        QMessageBox.information(self, title, text)

    def _show_error(self, title, text):
        QMessageBox.critical(self, title, text)

    def remove_image_by_xref(self, obj):
        target_xref = obj.get("xref")
        if not target_xref:
            return

        remove_all = self.remove_all_pages_check.isChecked()
        scope = "all pages" if remove_all else "the current page only"
        if not self._confirm(
            "Confirm Image Removal",
            f"Remove image ID {target_xref} from {scope}?",
        ):
            return

        try:
            images_deleted = 0
            if remove_all:
                for page in self.doc:
                    if page.delete_image(target_xref):
                        images_deleted += 1
            else:
                page = self.doc.load_page(self.current_page_num)
                if page.delete_image(target_xref):
                    images_deleted = 1

            self.statusBar().showMessage(
                f"Deleted {images_deleted} image instance(s). Remember to save the file."
            )
            self._show_info(
                "Success",
                f"{images_deleted} instance(s) marked for deletion. Save the file.",
            )
            self.render_page()
        except Exception as error:
            self._show_error("Removal Error", f"Could not remove the image:\n{error}")

    def remove_vector(self, obj):
        target_bbox = obj.get("bbox")
        path = obj.get("path", {})
        path_type = path.get("type", "?")
        if not target_bbox:
            return

        remove_all = self.remove_all_pages_check.isChecked()
        scope = "all pages" if remove_all else "the current page only"
        message = (
            f"Remove the vector object (type: {path_type}) from {scope}?\n\n"
            "This erases the area covered by the object."
        )
        if not self._confirm("Confirm Vector Removal", message):
            return

        try:
            removed_count = 0
            tolerance = 1.0
            pages_to_process = (
                self.doc
                if remove_all
                else [self.doc.load_page(self.current_page_num)]
            )

            for page in pages_to_process:
                matched = None
                for drawing in page.get_drawings():
                    drawing_rect = drawing["rect"]
                    if (
                        math.isclose(drawing_rect.x0, target_bbox.x0, abs_tol=tolerance)
                        and math.isclose(drawing_rect.y0, target_bbox.y0, abs_tol=tolerance)
                        and math.isclose(drawing_rect.x1, target_bbox.x1, abs_tol=tolerance)
                        and math.isclose(drawing_rect.y1, target_bbox.y1, abs_tol=tolerance)
                    ):
                        matched = drawing_rect
                        break

                if matched is not None:
                    page.add_redact_annot(matched + (-1, -1, 1, 1))
                    removed_count += 1

            if not removed_count:
                self._show_info("No Matches", "No matching vector object was found.")
                return

            for page in pages_to_process:
                page.apply_redactions(
                    images=fitz.PDF_REDACT_IMAGE_NONE,
                    graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                )

            self.statusBar().showMessage(
                f"Removed {removed_count} vector instance(s). Remember to save the file."
            )
            self._show_info(
                "Success",
                f"{removed_count} vector instance(s) removed. Save the file.",
            )
            self.render_page()
        except Exception as error:
            self._show_error("Removal Error", f"Could not remove the vector object:\n{error}")

    def remove_text_by_location(self, obj):
        target_bbox = obj.get("bbox")
        target_content = obj.get("content", "").strip()
        if not target_bbox or not target_content:
            return

        snippet = (target_content[:30] + "...") if len(target_content) > 30 else target_content
        remove_all = self.remove_all_pages_check.isChecked()
        scope = "all pages" if remove_all else "the current page only"
        message = (
            f"Remove text matching:\n\n{snippet}\n\n"
            f"At this location, from {scope}?"
        )
        if not self._confirm("Confirm Text Removal", message):
            return

        try:
            removed_count = 0
            tolerance = 2.0
            pages_to_process = (
                self.doc
                if remove_all
                else [self.doc.load_page(self.current_page_num)]
            )

            for page in pages_to_process:
                for block in page.get_text("blocks"):
                    if block[6] != 0 or block[4].strip() != target_content:
                        continue
                    current_bbox = fitz.Rect(block[:4])
                    if (
                        math.isclose(current_bbox.x0, target_bbox.x0, abs_tol=tolerance)
                        and math.isclose(current_bbox.y0, target_bbox.y0, abs_tol=tolerance)
                    ):
                        page.add_redact_annot(current_bbox)
                        removed_count += 1

            if not removed_count:
                self._show_info("No Matches", "No matching text blocks were found.")
                return

            for page in pages_to_process:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

            self.statusBar().showMessage(
                f"Removed {removed_count} text instance(s). Remember to save the file."
            )
            self._show_info(
                "Success",
                f"{removed_count} instance(s) removed. Save the file.",
            )
            self.render_page()
        except Exception as error:
            self._show_error("Removal Error", f"Could not remove the text:\n{error}")

    def remove_text_by_content(self, obj):
        target_content = obj.get("content", "").strip()
        if not target_content:
            return

        snippet = (target_content[:40] + "...") if len(target_content) > 40 else target_content
        remove_all = self.remove_all_pages_check.isChecked()
        scope = "the entire PDF" if remove_all else "the current page only"
        message = (
            f"Remove all occurrences of:\n\n{snippet}\n\n"
            f"From {scope}, regardless of location?"
        )
        if not self._confirm("Confirm Text Removal", message):
            return

        try:
            removed_count = 0
            pages_to_process = (
                self.doc
                if remove_all
                else [self.doc.load_page(self.current_page_num)]
            )

            for page in pages_to_process:
                for area in page.search_for(target_content):
                    page.add_redact_annot(area)
                    removed_count += 1

            if not removed_count:
                self._show_info("No Matches", "That text was not found.")
                return

            for page in pages_to_process:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)

            self.statusBar().showMessage(
                f"Removed {removed_count} text instance(s). Remember to save the file."
            )
            self._show_info(
                "Success",
                f"{removed_count} instance(s) of the text were removed. Save the file.",
            )
            self.render_page()
        except Exception as error:
            self._show_error("Removal Error", f"Could not remove the text:\n{error}")

    def save_file(self):
        if not self.doc or not self.filepath:
            return

        original_path = self.filepath
        backup_path = os.path.splitext(original_path)[0] + ".original.pdf"
        temp_path = None
        replace_backup = (
            os.path.exists(backup_path)
            and self.original_backup_path != backup_path
        )
        if replace_backup and not self._confirm(
            "Replace Existing Backup",
            f"{backup_path} already exists. Replace it with a backup of the current PDF?",
        ):
            return

        try:
            temp_fd, temp_path = tempfile.mkstemp(
                prefix=".pdf-object-remover-",
                suffix=".pdf",
                dir=os.path.dirname(os.path.abspath(original_path)),
            )
            os.close(temp_fd)
            self.doc.save(temp_path, garbage=4, deflate=True, clean=True)

            if not os.path.exists(backup_path) or replace_backup:
                shutil.copy2(original_path, backup_path)
            self.original_backup_path = backup_path

            self.doc.close()
            self.doc = None
            os.replace(temp_path, original_path)
            temp_path = None
            self.doc = fitz.open(original_path)
            self.statusBar().showMessage(f"File saved successfully to {original_path}")
            self._show_info(
                "Saved",
                f"Modified PDF saved to:\n{original_path}\n\n"
                f"Original PDF saved to:\n{backup_path}",
            )
        except Exception as error:
            if self.doc is None and os.path.exists(original_path):
                self.doc = fitz.open(original_path)
            self._show_error("Save Error", f"Could not save the file:\n{error}")
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError as cleanup_error:
                    self._show_error(
                        "Temporary File Cleanup",
                        f"Could not remove temporary file {temp_path}:\n{cleanup_error}",
                    )

    def next_page(self):
        if self.doc and self.current_page_num < self.doc.page_count - 1:
            self.render_page(self.current_page_num + 1)

    def prev_page(self):
        if self.doc and self.current_page_num > 0:
            self.render_page(self.current_page_num - 1)

    def go_to_page_from_entry(self):
        if not self.doc:
            return
        try:
            page_num = int(self.page_entry.text()) - 1
            if 0 <= page_num < self.doc.page_count:
                self.render_page(page_num)
            else:
                self.statusBar().showMessage(
                    f"Enter a page number from 1 to {self.doc.page_count}."
                )
                self.page_entry.setText(str(self.current_page_num + 1))
        except ValueError:
            self.statusBar().showMessage("Enter a valid page number.")
            self.page_entry.setText(str(self.current_page_num + 1))

    def on_slider_change(self, value):
        if self.doc and value - 1 != self.current_page_num:
            self.render_page(value - 1)

    def update_nav_controls(self):
        if not self.doc:
            return
        self.page_count_label.setText(f"of {self.doc.page_count}")
        self.page_entry.setText(str(self.current_page_num + 1))
        self.page_slider.blockSignals(True)
        self.page_slider.setValue(self.current_page_num + 1)
        self.page_slider.blockSignals(False)
        self.prev_button.setEnabled(self.current_page_num > 0)
        self.next_button.setEnabled(self.current_page_num < self.doc.page_count - 1)

    def on_view_resized(self):
        if not self.doc:
            self._center_empty_state()
        elif not self.manual_zoom:
            self.resize_timer.start()

    def _center_empty_state(self):
        if not hasattr(self, "empty_state_item"):
            return
        viewport = self.viewer.viewport().size()
        width = max(viewport.width(), 1)
        height = max(viewport.height(), 1)
        self.scene.setSceneRect(0, 0, width, height)
        bounds = self.empty_state_item.boundingRect()
        self.empty_state_item.setPos(
            (width - bounds.width()) / 2,
            (height - bounds.height()) / 2,
        )

    def on_zoom_slider_change(self, value):
        if not self.doc:
            return
        self.manual_zoom = True
        self.user_zoom_level = value / 100.0
        self.render_page()

    def on_mouse_wheel(self, delta):
        if delta > 0:
            self.prev_page()
        elif delta < 0:
            self.next_page()

    def reset_zoom(self):
        if not self.doc:
            return
        self.manual_zoom = False
        self.render_page()

    def closeEvent(self, event):
        if self.doc:
            self.doc.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("PDF Object Remover")
    window = PDFImageRemover()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
