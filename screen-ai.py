"""
ScreenAI - Invisible AI Screen Overlay
Drag over anything on screen, get instant AI answers.
Hotkey: Ctrl+Alt+C to capture, Ctrl+Alt+Q to quit
"""
import os, sys, io, threading, logging
from PIL import ImageGrab, Image
import pytesseract
from openai import OpenAI

# Try PyQt6 first, fall back to PyQt5
try:
    from PyQt6.QtWidgets import (QApplication, QWidget, QTextEdit, QVBoxLayout,
                                  QLabel, QPushButton, QHBoxLayout, QLineEdit)
    from PyQt6.QtCore import Qt, QRect, QPoint, pyqtSignal, QTimer
    from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QCursor
    PYQT6 = True
except ImportError:
    from PyQt5.QtWidgets import (QApplication, QWidget, QTextEdit, QVBoxLayout,
                                  QLabel, QPushButton, QHBoxLayout, QLineEdit)
    from PyQt5.QtCore import Qt, QRect, QPoint, pyqtSignal, QTimer
    from PyQt5.QtGui import QPainter, QColor, QPen, QFont, QCursor
    PYQT6 = False

import keyboard

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
log = logging.getLogger(__name__)

# ===== Config =====
API_KEY = os.getenv('OPENROUTER_API_KEY', '')
MODEL = 'google/gemini-2.5-flash'
CAPTURE_HOTKEY = 'ctrl+alt+c'
QUIT_HOTKEY = 'ctrl+alt+q'

if not API_KEY:
    print("ERROR: Set OPENROUTER_API_KEY environment variable first!")
    print('  $env:OPENROUTER_API_KEY="sk-or-v1-your-key-here"')
    sys.exit(1)

client = OpenAI(base_url='https://openrouter.ai/api/v1', api_key=API_KEY)


def ocr_image(img):
    """Extract text from PIL Image using Tesseract"""
    try:
        text = pytesseract.image_to_string(img)
        return text.strip()
    except Exception as e:
        log.error(f"OCR failed: {e}")
        return ""


def ask_ai(question, screen_text=""):
    """Send question + screen context to AI"""
    try:
        messages = []
        if screen_text:
            messages.append({
                "role": "system",
                "content": f"The user captured this text from their screen:\n\n{screen_text}\n\nHelp them with whatever they ask about it. Be concise and direct."
            })
        messages.append({"role": "user", "content": question})
        
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            max_tokens=1024,
            temperature=0.3
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"AI Error: {e}"


class SelectionOverlay(QWidget):
    """Fullscreen transparent overlay for drag-selecting a region"""
    region_selected = pyqtSignal(QRect)
    
    def __init__(self):
        super().__init__()
        if PYQT6:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.Tool
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        else:
            self.setWindowFlags(
                Qt.FramelessWindowHint |
                Qt.WindowStaysOnTopHint |
                Qt.Tool
            )
            self.setAttribute(Qt.WA_TranslucentBackground)
        
        screen = QApplication.primaryScreen().geometry()
        self.setGeometry(screen)
        self.start_pos = None
        self.end_pos = None
        self.selecting = False
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor if PYQT6 else Qt.CrossCursor))
    
    def mousePressEvent(self, event):
        btn = Qt.MouseButton.LeftButton if PYQT6 else Qt.LeftButton
        if event.button() == btn:
            self.start_pos = event.pos()
            self.end_pos = event.pos()
            self.selecting = True
            self.update()
    
    def mouseMoveEvent(self, event):
        if self.selecting:
            self.end_pos = event.pos()
            self.update()
    
    def mouseReleaseEvent(self, event):
        btn = Qt.MouseButton.LeftButton if PYQT6 else Qt.LeftButton
        if event.button() == btn and self.selecting:
            self.selecting = False
            self.end_pos = event.pos()
            if self.start_pos and self.end_pos:
                rect = QRect(self.start_pos, self.end_pos).normalized()
                if rect.width() > 10 and rect.height() > 10:
                    self.region_selected.emit(rect)
            self.hide()
    
    def paintEvent(self, event):
        painter = QPainter(self)
        # Dim background
        painter.fillRect(self.rect(), QColor(0, 0, 0, 80))
        
        if self.start_pos and self.end_pos and self.selecting:
            rect = QRect(self.start_pos, self.end_pos).normalized()
            # Clear selected area
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear if PYQT6 
                                       else QPainter.CompositionMode_Clear)
            painter.fillRect(rect, QColor(0, 0, 0, 0))
            # Draw border
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver if PYQT6
                                       else QPainter.CompositionMode_SourceOver)
            pen = QPen(QColor(139, 92, 246), 2)
            painter.setPen(pen)
            painter.drawRect(rect)
        painter.end()
    
    def keyPressEvent(self, event):
        key = Qt.Key.Key_Escape if PYQT6 else Qt.Key_Escape
        if event.key() == key:
            self.hide()


class ResultOverlay(QWidget):
    """Floating result window"""
    
    def __init__(self):
        super().__init__()
        if PYQT6:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint |
                Qt.WindowType.WindowStaysOnTopHint |
                Qt.WindowType.Tool
            )
        else:
            self.setWindowFlags(
                Qt.FramelessWindowHint |
                Qt.WindowStaysOnTopHint |
                Qt.Tool
            )
        
        self.setFixedWidth(420)
        self.setMinimumHeight(200)
        self.setMaximumHeight(500)
        self.setStyleSheet("""
            QWidget {
                background-color: #1a1a2e;
                border: 1px solid rgba(139, 92, 246, 0.3);
                border-radius: 12px;
                color: #f1f1f7;
                font-family: 'Segoe UI', sans-serif;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        
        # Header
        header = QHBoxLayout()
        title = QLabel("🔮 ScreenAI")
        title.setStyleSheet("font-size: 14px; font-weight: bold; color: #a78bfa; border: none;")
        header.addWidget(title)
        
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(24, 24)
        close_btn.setStyleSheet("""
            QPushButton {
                background: rgba(248,113,113,0.2);
                border: none;
                border-radius: 12px;
                color: #f87171;
                font-size: 14px;
            }
            QPushButton:hover { background: rgba(248,113,113,0.4); }
        """)
        close_btn.clicked.connect(self.hide)
        header.addWidget(close_btn)
        layout.addLayout(header)
        
        # Screen text preview
        self.screen_label = QLabel("Captured text will appear here...")
        self.screen_label.setStyleSheet("font-size: 11px; color: #6b6b85; border: none; padding: 4px;")
        self.screen_label.setWordWrap(True)
        self.screen_label.setMaximumHeight(60)
        layout.addWidget(self.screen_label)
        
        # AI Response
        self.response_text = QTextEdit()
        self.response_text.setReadOnly(True)
        self.response_text.setStyleSheet("""
            QTextEdit {
                background: #111125;
                border: 1px solid rgba(139,92,246,0.15);
                border-radius: 8px;
                color: #f1f1f7;
                font-size: 13px;
                padding: 8px;
            }
        """)
        layout.addWidget(self.response_text)
        
        # Question input
        input_row = QHBoxLayout()
        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("Ask about the captured text...")
        self.question_input.setStyleSheet("""
            QLineEdit {
                background: #0a0a14;
                border: 1px solid rgba(139,92,246,0.2);
                border-radius: 8px;
                color: #f1f1f7;
                font-size: 13px;
                padding: 8px 12px;
            }
            QLineEdit:focus { border-color: #8b5cf6; }
        """)
        self.question_input.returnPressed.connect(self.ask_question)
        input_row.addWidget(self.question_input)
        
        ask_btn = QPushButton("Ask")
        ask_btn.setFixedSize(50, 34)
        ask_btn.setStyleSheet("""
            QPushButton {
                background: #8b5cf6;
                border: none;
                border-radius: 8px;
                color: white;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton:hover { background: #7c3aed; }
        """)
        ask_btn.clicked.connect(self.ask_question)
        input_row.addWidget(ask_btn)
        layout.addLayout(input_row)
        
        self.screen_text = ""
        self._drag_pos = None
        self._setup_signal()
    
    def show_result(self, screen_text, auto_question="Explain what's on screen and help me understand it."):
        self.screen_text = screen_text
        preview = screen_text[:150] + "..." if len(screen_text) > 150 else screen_text
        self.screen_label.setText(f"📋 {preview}")
        self.response_text.setText("⏳ Thinking...")
        self.show()
        
        # Position near cursor
        cursor_pos = QCursor.pos()
        self.move(cursor_pos.x() + 20, cursor_pos.y() + 20)
        
        # Ask AI in background
        threading.Thread(target=self._get_response, args=(auto_question,), daemon=True).start()
    
    update_signal = pyqtSignal(str)
    
    def _setup_signal(self):
        self.update_signal.connect(self._update_text)
    
    def _update_text(self, text):
        self.response_text.setText(text)
    
    def _get_response(self, question):
        result = ask_ai(question, self.screen_text)
        self.update_signal.emit(result)
    
    def ask_question(self):
        q = self.question_input.text().strip()
        if not q:
            return
        self.question_input.clear()
        self.response_text.setText("⏳ Thinking...")
        threading.Thread(target=self._get_response, args=(q,), daemon=True).start()
    
    def mousePressEvent(self, event):
        btn = Qt.MouseButton.LeftButton if PYQT6 else Qt.LeftButton
        if event.button() == btn:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft() if PYQT6 else event.globalPos() - self.frameGeometry().topLeft()
    
    def mouseMoveEvent(self, event):
        if self._drag_pos:
            new_pos = event.globalPosition().toPoint() - self._drag_pos if PYQT6 else event.globalPos() - self._drag_pos
            self.move(new_pos)


class ScreenAI:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.selection = SelectionOverlay()
        self.result = ResultOverlay()
        self.selection.region_selected.connect(self.on_region_selected)
        
        # Register hotkeys
        keyboard.add_hotkey(CAPTURE_HOTKEY, self.start_capture)
        keyboard.add_hotkey(QUIT_HOTKEY, self.quit_app)
        
        log.info(f"ScreenAI ready!")
        log.info(f"  Capture: {CAPTURE_HOTKEY}")
        log.info(f"  Quit: {QUIT_HOTKEY}")
        log.info(f"  Model: {MODEL}")
    
    def start_capture(self):
        QTimer.singleShot(0, self.selection.showFullScreen)
    
    def on_region_selected(self, rect):
        try:
            # Capture the screen region
            x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
            
            # OCR
            text = ocr_image(screenshot)
            if not text:
                text = "(No text detected in selection)"
            
            log.info(f"Captured {w}x{h}, OCR: {len(text)} chars")
            self.result.show_result(text)
            
        except Exception as e:
            log.error(f"Capture failed: {e}")
            self.result.show_result(f"Error: {e}")
    
    def quit_app(self):
        log.info("Quitting...")
        self.app.quit()
    
    def run(self):
        print("\n" + "="*50)
        print("  🔮 ScreenAI — Running")
        print(f"  Press {CAPTURE_HOTKEY} to capture screen")
        print(f"  Press {QUIT_HOTKEY} to quit")
        print("="*50 + "\n")
        sys.exit(self.app.exec())


if __name__ == '__main__':
    ai = ScreenAI()
    ai.run()
