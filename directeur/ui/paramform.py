"""Formulário de parâmetros gerado a partir da declaração do efeito ou plugin.

Todo efeito — nativo, frei0r, LADSPA ou LV2 — usa este formulário, então todos seguem o
mesmo padrão visual e se adaptam do micro ao ultra: em larguras estreitas os rótulos
passam para cima dos controles."""
from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QColor
from ..qt.QtWidgets import (QWidget, QFormLayout, QHBoxLayout, QSlider, QDoubleSpinBox, QSpinBox,
                            QCheckBox, QComboBox, QPushButton, QColorDialog, QLabel, QSizePolicy)

from .tokens import T

WRAP_BELOW = 300   # px: abaixo disso o rótulo vai para cima do controle


def responsive_form(form, width):
    form.setRowWrapPolicy(QFormLayout.WrapAllRows if width < WRAP_BELOW else QFormLayout.DontWrapRows)
    form.setHorizontalSpacing(T["space"])
    form.setVerticalSpacing(max(2, T["space"] // 2))


class ParamForm(QWidget):
    changed = pyqtSignal(str, object)     # chave, valor

    def __init__(self, spec, values, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.values = dict(spec.defaults())
        self.values.update(values or {})
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.widgets = {}
        self._loading = True
        for p in spec.params:
            w = self._make(p)
            lab = QLabel(p.label + (f" ({p.unit})" if p.unit else ""))
            lab.setWordWrap(True)
            self.form.addRow(lab, w)
        if not spec.params:
            self.form.addRow(QLabel("Sem parâmetros."))
        self._loading = False
        responsive_form(self.form, self.width())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        responsive_form(self.form, self.width())

    def _emit(self, key, val):
        self.values[key] = val
        if not self._loading:
            self.changed.emit(key, val)

    def _make(self, p):
        v = self.values.get(p.key, p.default)
        if p.type == "bool":
            w = QCheckBox()
            w.setChecked(bool(v))
            w.toggled.connect(lambda on, k=p.key: self._emit(k, bool(on)))
            return w
        if p.type == "choice":
            w = QComboBox()
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(6)
            for val, label in p.choices:
                w.addItem(label, val)
            i = w.findData(v)
            w.setCurrentIndex(max(0, i))
            w.activated.connect(lambda i, k=p.key, w=w: self._emit(k, w.itemData(i)))
            return w
        if p.type == "color":
            w = QPushButton(str(v))
            w.setStyleSheet(f"background:{v};")

            def pick(_=False, k=p.key, w=w):
                c = QColorDialog.getColor(QColor(self.values.get(k, "#ffffff")), self)
                if c.isValid():
                    w.setText(c.name())
                    w.setStyleSheet(f"background:{c.name()};")
                    self._emit(k, c.name())
            w.clicked.connect(pick)
            return w
        # float / int: deslizante + campo numérico
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T["space"])
        sl = QSlider(Qt.Horizontal)
        sl.setMinimumWidth(40)
        sl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if p.type == "int":
            sp = QSpinBox()
            sp.setRange(int(p.lo), int(p.hi))
            sl.setRange(int(p.lo), int(p.hi))
            sp.setValue(int(v))
            sl.setValue(int(v))
            sl.valueChanged.connect(sp.setValue)
            sp.valueChanged.connect(lambda x, k=p.key, sl=sl: (sl.blockSignals(True), sl.setValue(x),
                                                               sl.blockSignals(False), self._emit(k, int(x))))
        else:
            sp = QDoubleSpinBox()
            span = max(1e-9, p.hi - p.lo)
            dec = 0 if span >= 1000 else (1 if span >= 100 else (2 if span >= 2 else 3))
            sp.setDecimals(dec)
            sp.setRange(p.lo, p.hi)
            sp.setSingleStep(p.step or span / 100)
            sp.setValue(float(v))
            steps = 1000
            sl.setRange(0, steps)
            sl.setValue(int(round((float(v) - p.lo) / span * steps)))
            sl.valueChanged.connect(lambda i, sp=sp, lo=p.lo, span=span: sp.setValue(lo + i / steps * span))
            sp.valueChanged.connect(lambda x, k=p.key, sl=sl, lo=p.lo, span=span: (
                sl.blockSignals(True), sl.setValue(int(round((x - lo) / span * steps))), sl.blockSignals(False),
                self._emit(k, float(x))))
        sp.setKeyboardTracking(False)
        sp.setMinimumWidth(56)
        h.addWidget(sl, 1)
        h.addWidget(sp)
        return box
