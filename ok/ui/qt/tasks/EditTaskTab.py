from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QTextFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ok.ui.qt.kit.theme import theme
class LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.code_editor = editor

    def sizeHint(self):
        return QSize(self.code_editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self.code_editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    """A Python editor with a line number gutter and 4-space (de)indentation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("codeEditor")
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.line_number_area = LineNumberArea(self)
        self.error_line_number = -1

        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        theme.changed.connect(self.line_number_area.update)

        self.update_line_number_area_width(0)

    def line_number_area_width(self):
        digits = len(str(max(1, self.blockCount())))
        return 20 + self.fontMetrics().horizontalAdvance('9') * max(digits, 3)

    def update_line_number_area_width(self, new_block_count):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect, dy):
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event):
        painter = QPainter(self.line_number_area)
        painter.setFont(self.font())

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        current = self.textCursor().blockNumber()
        font_metrics = self.fontMetrics()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                if (block_number + 1) == self.error_line_number:
                    painter.setPen(theme.color("danger"))
                elif block_number == current:
                    painter.setPen(theme.color("text_secondary"))
                else:
                    painter.setPen(theme.color("text_disabled"))
                painter.drawText(0, int(top), self.line_number_area.width() - 12, int(font_metrics.height()),
                                 Qt.AlignRight, str(block_number + 1))

            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1

    def set_error_line(self, line_number):
        self.error_line_number = line_number
        self.line_number_area.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Tab:
            cursor = self.textCursor()
            if cursor.hasSelection():
                start_block = self.document().findBlock(cursor.selectionStart()).blockNumber()
                end_block = self.document().findBlock(cursor.selectionEnd()).blockNumber()

                cursor.beginEditBlock()
                for i in range(start_block, end_block + 1):
                    block = self.document().findBlockByNumber(i)
                    block_cursor = self.textCursor()
                    block_cursor.setPosition(block.position())
                    block_cursor.insertText("    ")
                cursor.endEditBlock()
                return
            else:
                cursor.insertText("    ")
                return
        elif event.key() == Qt.Key_Backtab:
            cursor = self.textCursor()
            start_block = self.document().findBlock(cursor.selectionStart()).blockNumber()
            end_block = self.document().findBlock(cursor.selectionEnd()).blockNumber()

            cursor.beginEditBlock()
            for i in range(start_block, end_block + 1):
                block = self.document().findBlockByNumber(i)
                block_cursor = self.textCursor()
                block_cursor.setPosition(block.position())

                line_text = block.text()
                spaces = 0
                for c in line_text:
                    if c == ' ' and spaces < 4:
                        spaces += 1
                    else:
                        break
                if spaces > 0:
                    block_cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, spaces)
                    block_cursor.removeSelectedText()
            cursor.endEditBlock()
            return

        super().keyPressEvent(event)
        # Repaint the gutter so the current line number follows the cursor.
        self.line_number_area.update()


def _form_row(dialog, label, widget):
    dialog.body.addWidget(Label(label, "strong", dialog.panel))
    dialog.body.addWidget(widget)


