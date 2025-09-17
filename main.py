import sys
import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from PIL import Image, ImageQt, ImageDraw
from PySide6 import QtCore, QtGui, QtWidgets


@dataclass
class FrameData:
    image: Image.Image            # current (possibly edited) frame (RGBA)
    offset: QtCore.QPoint         # user-adjustable offset (dx, dy) into the export canvas
    bbox: Optional[Tuple[int,int,int,int]]  # alpha bounding box (left, top, right, bottom)
    original: Image.Image = None  # original unmodified frame


def pil_load_rgba(path: str) -> Image.Image:
    img = Image.open(path)
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    return img


def pil_alpha_bbox(im: Image.Image) -> Optional[Tuple[int,int,int,int]]:
    # Returns minimal box containing non-zero alpha pixels
    # Convert alpha channel to mask and get bbox
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    alpha = im.split()[-1]
    bbox = alpha.getbbox()  # returns None if fully transparent
    return bbox


def pil_center_offset(cell_w: int, cell_h: int, bbox: Optional[Tuple[int,int,int,int]]) -> QtCore.QPoint:
    """
    Compute dx,dy so that bbox center is placed at the center of (cell_w, cell_h).
    Offsets are applied when pasting the whole frame into the export canvas.
    """
    if bbox is None:
        return QtCore.QPoint(0, 0)
    l, t, r, b = bbox
    bx = (l + r) / 2.0
    by = (t + b) / 2.0
    cx = cell_w / 2.0
    cy = cell_h / 2.0
    dx = int(round(cx - bx))
    dy = int(round(cy - by))
    return QtCore.QPoint(dx, dy)


class ImageView(QtWidgets.QGraphicsView):
    """
    Simple zoomable view with a scene that shows:
      - the export canvas rectangle
      - the current frame composited at its offset
      - crosshair at center
      - optional bbox overlay
    """
    offsetDragged = QtCore.Signal(int, int)  # dx, dy
    eraseAt = QtCore.Signal(float, float)    # scene x, y

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHint(QtGui.QPainter.Antialiasing, True)
        self.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
        self.setDragMode(QtWidgets.QGraphicsView.ScrollHandDrag)
        self._scene = QtWidgets.QGraphicsScene(self)
        self.setScene(self._scene)
        self._pix_item = QtWidgets.QGraphicsPixmapItem()
        self._scene.addItem(self._pix_item)

        self._overlay = QtWidgets.QGraphicsItemGroup()
        self._scene.addItem(self._overlay)

        self._canvas_rect_item = self._scene.addRect(0, 0, 64, 64, pen=QtGui.QPen(QtGui.QColor(0,0,0,180), 1, QtCore.Qt.DashLine))
        self._cross_v = self._scene.addLine(0, 0, 0, 64, pen=QtGui.QPen(QtGui.QColor(0,0,0,120), 1))
        self._cross_h = self._scene.addLine(0, 0, 64, 0, pen=QtGui.QPen(QtGui.QColor(0,0,0,120), 1))

        # Checkerboard background
        self.setBackgroundBrush(self._make_checker())

        self._dragging = False
        self._drag_start = None
        self._erasing = False

    def _make_checker(self) -> QtGui.QBrush:
        size = 16
        img = QtGui.QImage(size, size, QtGui.QImage.Format_RGB32)
        c1 = QtGui.QColor(200, 200, 200)
        c2 = QtGui.QColor(230, 230, 230)
        for y in range(size):
            for x in range(size):
                if ((x // 8) + (y // 8)) % 2 == 0:
                    img.setPixelColor(x, y, c1)
                else:
                    img.setPixelColor(x, y, c2)
        return QtGui.QBrush(QtGui.QPixmap.fromImage(img))

    def set_canvas_size(self, w: int, h: int):
        self._canvas_rect_item.setRect(0, 0, w, h)
        self._cross_v.setLine(w/2, 0, w/2, h)
        self._cross_h.setLine(0, h/2, w, h/2)
        self._scene.setSceneRect(-w, -h, 3*w, 3*h)

    def show_frame_composite(self, canvas_img: Image.Image, bbox: Optional[Tuple[int,int,int,int]] = None):
        qimg = ImageQt.ImageQt(canvas_img)
        pix = QtGui.QPixmap.fromImage(qimg)
        self._pix_item.setPixmap(pix)
        self._pix_item.setOffset(0, 0)

        # remove old bbox overlays
        for item in self._overlay.childItems():
            self._scene.removeItem(item)

        if bbox:
            l, t, r, b = bbox
            rect = QtCore.QRectF(l, t, r - l, b - t)
            pen = QtGui.QPen(QtGui.QColor(255, 0, 0, 180), 1, QtCore.Qt.DashLine)
            self._scene.addRect(rect, pen, brush=QtGui.QBrush(QtCore.Qt.NoBrush))
        self.fitInView(self._canvas_rect_item.rect(), QtCore.Qt.KeepAspectRatio)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.RightButton:
            self._dragging = True
            self._drag_start = event.pos()
            event.accept()
        elif event.button() == QtCore.Qt.MiddleButton:
            self._erasing = True
            scene_pos = self.mapToScene(event.pos())
            self.eraseAt.emit(scene_pos.x(), scene_pos.y())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and self._drag_start is not None:
            delta = event.pos() - self._drag_start
            dx, dy = delta.x(), delta.y()
            # Map view delta to scene delta (handle zoom)
            scene_delta = self.mapToScene(event.pos()) - self.mapToScene(self._drag_start)
            sdx, sdy = int(round(scene_delta.x())), int(round(scene_delta.y()))
            if sdx != 0 or sdy != 0:
                self.offsetDragged.emit(sdx, sdy)
                self._drag_start = event.pos()
            event.accept()
        elif self._erasing:
            scene_pos = self.mapToScene(event.pos())
            self.eraseAt.emit(scene_pos.x(), scene_pos.y())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.RightButton:
            self._dragging = False
            self._drag_start = None
            event.accept()
        elif event.button() == QtCore.Qt.MiddleButton:
            self._erasing = False
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class SpriteAligner(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sprite Aligner • quick & easy")
        self.resize(1100, 720)

        self.sheet: Optional[Image.Image] = None
        self.frames: List[FrameData] = []
        self.frame_w = 64
        self.frame_h = 64
        self.rows = None
        self.cols = None
        self.current_index = 0
        self.export_canvas_w = 64
        self.export_canvas_h = 64
        self.playing = False
        self.fps = 10

        self._build_ui()
        self.view.offsetDragged.connect(self._handle_offset_drag)
        self.view.eraseAt.connect(self._handle_erase_at)
        self._set_status("Ready")

    # ---------- UI ----------
    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QHBoxLayout(central)

        # Left: preview
        left = QtWidgets.QVBoxLayout()
        layout.addLayout(left, 2)
        self.view = ImageView()
        left.addWidget(self.view)

        controls = QtWidgets.QHBoxLayout()
        left.addLayout(controls)

        self.btn_prev = QtWidgets.QPushButton("◀ Prev")
        self.btn_next = QtWidgets.QPushButton("Next ▶")
        self.btn_play = QtWidgets.QPushButton("▶ Play")
        self.spin_fps = QtWidgets.QSpinBox()
        self.spin_fps.setRange(1, 120)
        self.spin_fps.setValue(self.fps)
        self.spin_fps.setPrefix("FPS ")
        controls.addWidget(self.btn_prev)
        controls.addWidget(self.btn_play)
        controls.addWidget(self.btn_next)
        controls.addStretch()
        controls.addWidget(self.spin_fps)

        # Right: parameters
        right = QtWidgets.QFormLayout()
        layout.addLayout(right, 1)

        self.in_rows = QtWidgets.QSpinBox()
        self.in_cols = QtWidgets.QSpinBox()
        self.in_rows.setRange(1, 1024)
        self.in_cols.setRange(1, 1024)
        self.in_rows.setValue(1)
        self.in_cols.setValue(1)

        self.btn_slice = QtWidgets.QPushButton("Slice")

        self.canvas_w = QtWidgets.QSpinBox()
        self.canvas_h = QtWidgets.QSpinBox()
        for s in (self.canvas_w, self.canvas_h):
            s.setRange(1, 8192)
        self.canvas_w.setValue(64)
        self.canvas_h.setValue(64)

        self.lab_idx = QtWidgets.QLabel("Frame: 0 / 0")
        self.off_x = QtWidgets.QSpinBox()
        self.off_y = QtWidgets.QSpinBox()
        self.off_x.setRange(-4096, 4096)
        self.off_y.setRange(-4096, 4096)

        self.btn_center_xy = QtWidgets.QPushButton("Center (this)")
        self.btn_autocenter = QtWidgets.QPushButton("Auto-Center (this)")
        self.btn_autocenter_all = QtWidgets.QPushButton("Auto-Center (all)")
        self.btn_reset_frame = QtWidgets.QPushButton("Reset Frame")  # <-- Add button

        self.chk_show_bbox = QtWidgets.QCheckBox("Show alpha bbox")
        self.chk_loop = QtWidgets.QCheckBox("Loop preview")
        self.chk_loop.setChecked(True)

        self.btn_export = QtWidgets.QPushButton("Export…")
        self.chk_export_frames = QtWidgets.QCheckBox("Also export individual frames")

        # Add custom resolution controls for frame export
        self.export_frame_w = QtWidgets.QSpinBox()
        self.export_frame_h = QtWidgets.QSpinBox()
        for s in (self.export_frame_w, self.export_frame_h):
            s.setRange(1, 4096)
        self.export_frame_w.setValue(32)
        self.export_frame_h.setValue(32)
        self.chk_custom_frame_res = QtWidgets.QCheckBox("Custom frame resolution")
        self.chk_custom_frame_res.setChecked(False)

        right.addRow(self._bold("Source slicing"))
        right.addRow("Rows", self.in_rows)
        right.addRow("Cols", self.in_cols)
        right.addRow(self.btn_slice)
        right.addRow(self._bold("Export canvas"))
        right.addRow("Canvas Width", self.canvas_w)
        right.addRow("Canvas Height", self.canvas_h)
        right.addRow(self._bold("Per-frame"))
        right.addRow(self.lab_idx)
        right.addRow("Offset X", self.off_x)
        right.addRow("Offset Y", self.off_y)
        right.addRow(self.btn_center_xy)
        right.addRow(self.btn_autocenter)
        right.addRow(self.btn_autocenter_all)
        right.addRow(self.btn_reset_frame)  # <-- Add to UI
        right.addRow(self.chk_show_bbox)
        right.addRow(self.chk_loop)
        right.addRow(self._bold("Output"))
        right.addRow(self.chk_export_frames)
        right.addRow(self.chk_custom_frame_res)
        right.addRow("Frame Width", self.export_frame_w)
        right.addRow("Frame Height", self.export_frame_h)
        right.addRow(self.btn_export)

        # Menus
        open_act = QtGui.QAction("Open Spritesheet…", self)
        open_act.setShortcut("Ctrl+O")
        open_act.triggered.connect(self.act_open)
        export_act = QtGui.QAction("Export…", self)
        export_act.setShortcut("Ctrl+E")
        export_act.triggered.connect(self.export_aligned)

        m_file = self.menuBar().addMenu("&File")
        m_file.addAction(open_act)
        m_file.addAction(export_act)

        # Signals
        self.btn_slice.clicked.connect(self.slice_sheet)
        self.canvas_w.valueChanged.connect(self.update_canvas_size)
        self.canvas_h.valueChanged.connect(self.update_canvas_size)
        self.off_x.valueChanged.connect(self.apply_offset_from_spin)
        self.off_y.valueChanged.connect(self.apply_offset_from_spin)
        self.btn_center_xy.clicked.connect(self.center_this)
        self.btn_autocenter.clicked.connect(self.autocenter_this)
        self.btn_autocenter_all.clicked.connect(self.autocenter_all)
        self.btn_prev.clicked.connect(self.prev_frame)
        self.btn_next.clicked.connect(self.next_frame)
        self.btn_play.clicked.connect(self.toggle_play)
        self.spin_fps.valueChanged.connect(self.update_fps)
        self.btn_export.clicked.connect(self.export_aligned)
        self.btn_reset_frame.clicked.connect(self.reset_current_frame)

        # Timer for preview
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._advance_preview)

        self.update_canvas_size()
        self._refresh_preview()

        # Optionally disable spinboxes if not checked
        def _toggle_custom_res(checked):
            self.export_frame_w.setEnabled(checked)
            self.export_frame_h.setEnabled(checked)
        self.chk_custom_frame_res.toggled.connect(_toggle_custom_res)
        _toggle_custom_res(self.chk_custom_frame_res.isChecked())

    def _bold(self, text: str) -> QtWidgets.QLabel:
        lab = QtWidgets.QLabel(f"<b>{text}</b>")
        lab.setTextFormat(QtCore.Qt.RichText)
        return lab

    # ---------- File actions ----------
    def act_open(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open Spritesheet", "", "Images (*.png *.webp *.jpg *.jpeg *.bmp)")
        if not path:
            return
        try:
            self.sheet = pil_load_rgba(path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", f"Failed to open image:\n{e}")
            return

        # Only set rows/cols, remove frame size logic
        self.in_rows.setValue(1)
        self.in_cols.setValue(1)
        self.canvas_w.setValue(self.sheet.width)
        self.canvas_h.setValue(self.sheet.height)
        self.frames = []
        self.current_index = 0
        self._set_status(f"Loaded {path} ({self.sheet.width}×{self.sheet.height})")
        self._refresh_preview()

    # ---------- Slicing ----------
    def slice_sheet(self):
        if self.sheet is None:
            return
        W, H = self.sheet.size
        rows = self.in_rows.value()
        cols = self.in_cols.value()

        # Always use rows/cols to determine frame size
        fw = W // max(1, cols)
        fh = H // max(1, rows)

        self.frame_w, self.frame_h = fw, fh
        self.rows, self.cols = rows, cols

        new_frames: List[FrameData] = []
        for r in range(rows):
            for c in range(cols):
                x = c * fw
                y = r * fh
                crop = self.sheet.crop((x, y, x + fw, y + fh))
                bbox = pil_alpha_bbox(crop)
                # Store original image for reset
                new_frames.append(FrameData(image=crop.copy(), offset=QtCore.QPoint(0, 0), bbox=bbox, original=crop.copy()))

        self.frames = new_frames
        self.current_index = 0

        # Suggest export canvas as the max of all bboxes extents or equal to frame size
        bb_w = fw
        bb_h = fh
        for fr in self.frames:
            if fr.bbox:
                l, t, r, b = fr.bbox
                bb_w = max(bb_w, r - l)
                bb_h = max(bb_h, b - t)
        self.canvas_w.setValue(bb_w)
        self.canvas_h.setValue(bb_h)
        self.update_canvas_size()

        self._set_status(f"Sliced: {rows}×{cols} = {len(self.frames)} frames of {fw}×{fh}")
        self._refresh_preview()

    # ---------- Offsets & centering ----------
    def apply_offset_from_spin(self):
        if not self.frames:
            return
        fr = self.frames[self.current_index]
        fr.offset = QtCore.QPoint(self.off_x.value(), self.off_y.value())
        self._refresh_preview()

    def center_this(self):
        if not self.frames:
            return
        w = self.canvas_w.value()
        h = self.canvas_h.value()
        # Center the WHOLE frame rectangle in canvas (ignores alpha)
        dx = int(round(w/2 - self.frame_w/2))
        dy = int(round(h/2 - self.frame_h/2))
        self.frames[self.current_index].offset = QtCore.QPoint(dx, dy)
        self._sync_offset_spins()
        self._refresh_preview()

    def autocenter_this(self):
        if not self.frames:
            return
        w = self.canvas_w.value()
        h = self.canvas_h.value()
        fr = self.frames[self.current_index]
        fr.offset = pil_center_offset(w, h, fr.bbox)
        self._sync_offset_spins()
        self._refresh_preview()

    def autocenter_all(self):
        if not self.frames:
            return
        w = self.canvas_w.value()
        h = self.canvas_h.value()
        for fr in self.frames:
            fr.offset = pil_center_offset(w, h, fr.bbox)
        self._sync_offset_spins()
        self._refresh_preview()

    # ---------- Navigation ----------
    def prev_frame(self):
        if not self.frames:
            return
        self.current_index = (self.current_index - 1) % len(self.frames)
        self._sync_offset_spins()
        self._refresh_preview()

    def next_frame(self):
        if not self.frames:
            return
        self.current_index = (self.current_index + 1) % len(self.frames)
        self._sync_offset_spins()
        self._refresh_preview()

    def keyPressEvent(self, e: QtGui.QKeyEvent):
        if not self.frames:
            return super().keyPressEvent(e)

        step = 1
        if e.modifiers() & QtCore.Qt.ShiftModifier:
            step = 5
        if e.modifiers() & QtCore.Qt.ControlModifier:
            step = 10

        fr = self.frames[self.current_index]
        if e.key() in (QtCore.Qt.Key_Left,):
            fr.offset -= QtCore.QPoint(step, 0)
        elif e.key() in (QtCore.Qt.Key_Right,):
            fr.offset += QtCore.QPoint(step, 0)
        elif e.key() in (QtCore.Qt.Key_Up,):
            fr.offset -= QtCore.QPoint(0, step)
        elif e.key() in (QtCore.Qt.Key_Down,):
            fr.offset += QtCore.QPoint(0, step)
        elif e.key() in (QtCore.Qt.Key_Space,):
            self.toggle_play()
            return
        elif e.key() in (QtCore.Qt.Key_A,):
            self.prev_frame(); return
        elif e.key() in (QtCore.Qt.Key_D,):
            self.next_frame(); return
        else:
            return super().keyPressEvent(e)

        self._sync_offset_spins()
        self._refresh_preview()

    # ---------- Preview & export ----------
    def update_canvas_size(self):
        self.export_canvas_w = self.canvas_w.value()
        self.export_canvas_h = self.canvas_h.value()
        self.view.set_canvas_size(self.export_canvas_w, self.export_canvas_h)
        self._refresh_preview()

    def _compose_frame(self, fr: FrameData) -> Image.Image:
        # compose current frame into a canvas with checkerboard transparency
        canvas = Image.new("RGBA", (self.export_canvas_w, self.export_canvas_h), (0,0,0,0))
        canvas.alpha_composite(fr.image, (fr.offset.x(), fr.offset.y()))
        return canvas

    def _refresh_preview(self):
        if not self.frames:
            # Empty canvas
            canvas = Image.new("RGBA", (self.export_canvas_w, self.export_canvas_h), (0,0,0,0))
            self.view.show_frame_composite(canvas, None)
            self.lab_idx.setText("Frame: 0 / 0")
            self.off_x.setValue(0); self.off_y.setValue(0)
            return

        fr = self.frames[self.current_index]
        canvas = self._compose_frame(fr)
        bbox = fr.bbox if self.chk_show_bbox.isChecked() else None
        self.view.show_frame_composite(canvas, bbox)
        self.lab_idx.setText(f"Frame: {self.current_index+1} / {len(self.frames)}")
        self._set_status(f"Offset: ({fr.offset.x()}, {fr.offset.y()})")

    def toggle_play(self):
        if not self.frames:
            return
        self.playing = not self.playing
        self.btn_play.setText("⏸ Pause" if self.playing else "▶ Play")
        if self.playing:
            self.timer.start(int(1000 / max(1, self.fps)))
        else:
            self.timer.stop()

    def _advance_preview(self):
        if not self.frames:
            return
        self.next_frame()
        if not self.chk_loop.isChecked() and self.current_index == len(self.frames) - 1:
            self.toggle_play()

    def update_fps(self, v: int):
        self.fps = v
        if self.playing:
            self.timer.start(int(1000 / max(1, self.fps)))

    def _sync_offset_spins(self):
        if not self.frames:
            return
        fr = self.frames[self.current_index]
        # block signals to avoid feedback
        self.off_x.blockSignals(True); self.off_y.blockSignals(True)
        self.off_x.setValue(fr.offset.x())
        self.off_y.setValue(fr.offset.y())
        self.off_x.blockSignals(False); self.off_y.blockSignals(False)

    def export_aligned(self):
        if not self.frames:
            QtWidgets.QMessageBox.information(self, "Nothing to export", "Load and slice a spritesheet first.")
            return
        out_path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Aligned Spritesheet", "aligned.png", "PNG (*.png)")
        if not out_path:
            return

        cw, ch = self.export_canvas_w, self.export_canvas_h
        n = len(self.frames)

        # Choose a nice sheet layout (nearly square)
        cols = int(math.ceil(math.sqrt(n)))
        rows = int(math.ceil(n / cols))

        sheet = Image.new("RGBA", (cols*cw, rows*ch), (0,0,0,0))
        for i, fr in enumerate(self.frames):
            r = i // cols
            c = i % cols
            cell_x = c * cw
            cell_y = r * ch
            # paste composed canvas
            canvas = Image.new("RGBA", (cw, ch), (0,0,0,0))
            canvas.alpha_composite(fr.image, (fr.offset.x(), fr.offset.y()))
            sheet.alpha_composite(canvas, (cell_x, cell_y))

        try:
            sheet.save(out_path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Export failed", str(e))
            return

        # Optional: export individuals
        if self.chk_export_frames.isChecked():
            base = out_path.rsplit(".", 1)[0]
            use_custom_res = self.chk_custom_frame_res.isChecked()
            custom_w = self.export_frame_w.value()
            custom_h = self.export_frame_h.value()
            for i, fr in enumerate(self.frames):
                canvas = Image.new("RGBA", (cw, ch), (0,0,0,0))
                canvas.alpha_composite(fr.image, (fr.offset.x(), fr.offset.y()))
                if use_custom_res:
                    canvas = canvas.resize((custom_w, custom_h), resample=Image.Resampling.LANCZOS)
                canvas.save(f"{base}_{i:03d}.png")

        QtWidgets.QMessageBox.information(self, "Done", f"Exported:\n{out_path}")
        self._set_status(f"Exported {n} frames to {out_path}")

    def _set_status(self, msg: str):
        self.statusBar().showMessage(msg)

    def _handle_offset_drag(self, dx, dy):
        if not self.frames:
            return
        fr = self.frames[self.current_index]
        fr.offset += QtCore.QPoint(dx, dy)
        self._sync_offset_spins()
        self._refresh_preview()

    def _handle_erase_at(self, x, y):
        if not self.frames:
            return
        fr = self.frames[self.current_index]
        # Erase in frame coordinates
        # scene x/y are relative to canvas, offset is applied when compositing
        px = int(round(x - fr.offset.x()))
        py = int(round(y - fr.offset.y()))
        if 0 <= px < fr.image.width and 0 <= py < fr.image.height:
            # Erase with a circular brush
            brush_radius = 8
            mask = Image.new("L", fr.image.size, 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((px-brush_radius, py-brush_radius, px+brush_radius, py+brush_radius), fill=255)
            # Set alpha to 0 where mask is 255
            arr = fr.image.getchannel("A")
            arr.paste(0, mask)
            fr.image.putalpha(arr)
            # Update bbox
            fr.bbox = pil_alpha_bbox(fr.image)
            self._refresh_preview()

    def reset_current_frame(self):
        if not self.frames:
            return
        fr = self.frames[self.current_index]
        if fr.original is not None:
            fr.image = fr.original.copy()
            fr.bbox = pil_alpha_bbox(fr.image)
            self._refresh_preview()


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Sprite Aligner")
    w = SpriteAligner()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

