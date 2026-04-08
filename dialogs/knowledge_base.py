# -*- coding: utf-8 -*-
"""本地知识库管理对话框"""
import os
import sys
import re
import time
import psutil  # 系统资源监控
from datetime import datetime
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSplitter, QWidget,
    QListWidget, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QFileDialog, QLineEdit, QTextEdit, QMessageBox, QProgressBar, QApplication, QStyle,
    QItemDelegate, QSlider, QCheckBox, QStyleOptionViewItem, QMenu, QToolButton, QComboBox,
    QSystemTrayIcon, QAction
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QRect, QPoint
from PyQt5.QtGui import QColor, QFont, QPainter, QPalette


class NoSelectionRectDelegate(QItemDelegate):
    def drawFocus(self, painter, option, rect):
        pass


def _project_root():
    """从 dialogs 所在包得到项目根目录"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class KnowledgeBaseDialog(QDialog):
    # 信号用于从文件监控线程安全地调用主线程
    file_changed_signal = pyqtSignal()
    
    def __init__(self, db_manager, parent=None):
        super().__init__(parent)
        self.db = db_manager
        self.setWindowTitle("📚 本地知识库管理")
        self.resize(1600, 850)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMinimizeButtonHint)
        self.kb_folder = os.path.join(_project_root(), "knowledge_base")
        self.file_watcher = None
        self.last_known_files = {}
        self._sync_enabled = True
        self._sync_pending = False
        self._search_pending = False
        self._search_timer = None
        self._is_search_mode = False
        self._is_ai_search_mode = False
        self._search_results = []
        self._last_search_type = None  # 记录上次搜索类型：'normal', 'vector', 'ai'
        self._is_editing = False
        self._other_items = []
        self._is_other_expanded = False
        self._debug_mode = False
        self._rerank_enabled = True
        self._rerank_status = "未加载"
        self._indexed_count = 0
        self._total_count = 0

        self._init_loading_overlay()
        self._init_system_tray()
        self.show()
        QTimer.singleShot(50, self._delayed_init)

    def _init_loading_overlay(self):
        from PyQt5.QtWidgets import QLabel, QWidget
        self._loading_overlay = QWidget(self)
        self._loading_overlay.setStyleSheet("background-color: rgba(255,255,255,230);")
        self._loading_overlay.hide()

        loading_layout = QVBoxLayout(self._loading_overlay)
        loading_layout.setAlignment(Qt.AlignCenter)

        self._loading_label = QLabel("正在加载...")
        self._loading_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #333; font-family: Microsoft YaHei, 微软雅黑;")
        loading_layout.addWidget(self._loading_label)

        self._loading_progress = QProgressBar()
        self._loading_progress.setRange(0, 100)
        self._loading_progress.setValue(0)
        self._loading_progress.setFixedWidth(300)
        self._loading_progress.setStyleSheet("""
            QProgressBar {
                border: 2px solid #3498db;
                border-radius: 8px;
                text-align: center;
                height: 25px;
            }
            QProgressBar::chunk {
                background-color: #3498db;
                border-radius: 6px;
            }
        """)
        loading_layout.addWidget(self._loading_progress)

    def _show_loading(self, message="正在加载..."):
        self._loading_label.setText(message)
        self._loading_overlay.resize(self.width(), self.height())
        self._loading_overlay.move(0, 0)
        self._loading_overlay.show()
        QApplication.processEvents()

    def _update_loading(self, value, message):
        self._loading_progress.setValue(value)
        self._loading_label.setText(message)
        self._loading_overlay.resize(self.width(), self.height())
        QApplication.processEvents()

    def _hide_loading(self):
        self._loading_progress.setValue(100)
        self._loading_label.setText("加载完成！")
        QTimer.singleShot(200, self._do_hide_loading)

    def _do_hide_loading(self):
        self._loading_overlay.hide()

    def _delayed_init(self):
        """延迟初始化UI"""
        self._show_loading("正在初始化...")

        self._update_loading(10, "初始化搜索定时器...")

        self._search_timer = QTimer()
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._on_search_timer_timeout)

        self._update_loading(20, "检查知识库文件夹...")

        if not os.path.exists(self.kb_folder):
            os.makedirs(self.kb_folder)

        self._update_loading(40, "初始化界面组件...")

        self.init_ui()

        self._update_loading(70, "准备加载数据...")

        QTimer.singleShot(100, self._delayed_load)

        self._update_loading(85, "更新状态...")

        self._update_stence_switch_status()

        self._update_loading(90, "初始化完成！")

        QTimer.singleShot(300, self._hide_loading)

    def _delayed_load(self):
        """延迟加载数据，让界面先显示出来"""
        self._show_loading("正在加载知识库数据...")
        self._update_loading(95, "加载中...")
        QTimer.singleShot(200, self._do_delayed_load)

    def _do_delayed_load(self):
        """实际执行延迟加载"""
        self.load_data()
        self._hide_loading()
    
    def _get_selected_files(self):
        """获取选中的文件列表（支持多选）"""
        selected_files = []
        selected_items = self.files_list.selectedItems()

        for item in selected_items:
            display_name = item.text()
            file_name = None
            for prefix in ["📦 ", "📁 ", "📦", "📁"]:
                if display_name.startswith(prefix):
                    parts = display_name[len(prefix):].split(" (系统)")
                    file_name = parts[0].strip()
                    break
            if file_name is None:
                file_name = display_name.strip()
            selected_files.append(file_name)

        return selected_files
    
    def _show_progress(self, message=""):
        """显示底部进度条"""
        if hasattr(self, 'status_progress_bar'):
            self.status_progress_bar.setVisible(True)
            self.status_progress_bar.setRange(0, 0)
            self.status_progress_bar.setFormat(message if message else "加载中...")
    
    def _hide_progress(self):
        """隐藏底部进度条和搜索加载动画"""
        if hasattr(self, 'status_progress_bar'):
            self.status_progress_bar.setVisible(False)
        self._hide_search_loading()

    def closeEvent(self, event):
        # 最小化到系统托盘而不是关闭
        self.hide()
        
        # 如果系统托盘可用，显示提示
        if hasattr(self, 'system_tray') and self.system_tray:
            self.system_tray.showMessage(
                "知识库管理",
                "程序已最小化到系统托盘，右键点击图标可关闭",
                QSystemTrayIcon.Information,
                2000
            )
        
        event.ignore()
    
    def _init_system_tray(self):
        """初始化系统托盘"""
        try:
            from PyQt5.QtGui import QIcon, QPixmap
            
            # 检查系统是否支持托盘
            if not QSystemTrayIcon.isSystemTrayAvailable():
                print("警告: 系统不支持系统托盘功能")
                self.system_tray = None
                return
            
            # 创建系统托盘图标
            self.system_tray = QSystemTrayIcon(self)
            
            # 尝试加载图标，如果失败则使用默认图标
            icon_path = os.path.join(_project_root(), "icons", "app.ico")
            if os.path.exists(icon_path):
                self.system_tray.setIcon(QIcon(icon_path))
            else:
                # 创建一个简单的默认图标
                pixmap = QPixmap(32, 32)
                pixmap.fill(QColor(155, 89, 182))  # 紫色背景
                self.system_tray.setIcon(QIcon(pixmap))
            
            # 创建托盘菜单
            tray_menu = QMenu(self)
            
            # 显示主窗口
            show_action = QAction("📖 显示主窗口", self)
            show_action.triggered.connect(self.show_normal)
            tray_menu.addAction(show_action)
            
            tray_menu.addSeparator()
            
            # 关闭程序
            close_action = QAction("❌ 关闭程序", self)
            close_action.triggered.connect(self.quit_application)
            tray_menu.addAction(close_action)
            
            self.system_tray.setContextMenu(tray_menu)
            
            # 双击托盘图标显示主窗口
            self.system_tray.activated.connect(self._on_tray_activated)
            
            # 设置托盘提示
            self.system_tray.setToolTip("📚 知识库管理")
            
            # 显示托盘图标
            if not self.system_tray.isVisible():
                self.system_tray.show()
                
        except Exception as e:
            print(f"系统托盘初始化失败: {e}")
            self.system_tray = None
    
    def _on_tray_activated(self, reason):
        """托盘图标被点击"""
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_normal()
    
    def show_normal(self):
        """显示主窗口"""
        self.show()
        self.activateWindow()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
    
    def quit_application(self):
        """真正退出程序"""
        # 停止文件监控
        if self.file_watcher:
            try:
                self.file_watcher.stop()
            except:
                pass
            self.file_watcher = None
        
        # 停止搜索定时器
        if self._search_timer:
            self._search_timer.stop()
            self._search_timer = None
        
        # 关闭数据库连接
        if hasattr(self.db, 'conn') and self.db.conn:
            try:
                self.db.conn.close()
            except:
                pass
        
        # 隐藏托盘图标
        if hasattr(self, 'system_tray') and self.system_tray:
            self.system_tray.hide()
        
        # 真正退出程序
        QApplication.quit()
    
    def changeEvent(self, event):
        """窗口状态变化事件"""
        if event.type() == 24:
            if self.isMinimized():
                # 最小化到任务栏（Windows默认行为）
                pass
        super().changeEvent(event)

    def init_ui(self):
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QToolTip
        QToolTip.setFont(self.font())
        self.setObjectName("KnowledgeBaseDialog")
        self.setStyleSheet("""
            #KnowledgeBaseDialog {
                background-color: #FFF9E6;
                font-family: Microsoft YaHei, 微软雅黑, sans-serif;
            }
            #KnowledgeBaseDialog QToolTip {
                border: 1px solid #FF6B6B;
                background-color: #FFE66D;
                color: #333;
                padding: 5px;
                font-family: Microsoft YaHei, 微软雅黑, sans-serif;
            }
            #KnowledgeBaseDialog QLabel {
                font-family: Microsoft YaHei, 微软雅黑, sans-serif;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(5)

        top_status_layout = QHBoxLayout()

        self.api_status_label = QLabel("🤖")
        self.api_status_label.setStyleSheet("color: #95a5a6; font-size: 10px;")
        self.api_status_label.setToolTip("AI API未配置\n(双击配置)")
        self.api_status_label.mouseDoubleClickEvent = self.on_api_status_double_click
        top_status_layout.addWidget(self.api_status_label)

        self.rag_status_label = QLabel("🟠")
        self.rag_status_label.setStyleSheet("font-size: 12px;")
        self.rag_status_label.setToolTip("RAG向量索引: 模型加载中...")
        top_status_layout.addWidget(self.rag_status_label)

        self.rerank_status_label = QLabel("⚙️ 重排: 未加载")
        self.rerank_status_label.setStyleSheet("font-size: 10px; color: #95a5a6;")
        self.rerank_status_label.setToolTip("重排序模型状态")
        top_status_layout.addWidget(self.rerank_status_label)

        self.index_status_label = QLabel("📊 已索引: -/-")
        self.index_status_label.setStyleSheet("font-size: 10px; color: #95a5a6;")
        self.index_status_label.setToolTip("向量索引状态")
        top_status_layout.addWidget(self.index_status_label)

        self.debug_mode_checkbox = QCheckBox("🔧 调试")
        self.debug_mode_checkbox.setStyleSheet("font-size: 10px;")
        self.debug_mode_checkbox.setToolTip("开启调试模式，显示详细搜索信息")
        self.debug_mode_checkbox.stateChanged.connect(self._toggle_debug_mode)
        top_status_layout.addWidget(self.debug_mode_checkbox)

        self.stence_switch_btn = QPushButton("🔌 启用")
        self.stence_switch_btn.setFixedSize(80, 22)
        self.stence_switch_btn.setStyleSheet("""
            QPushButton {
                background-color: #4ECDC4;
                color: black;
                border: none;
                border-radius: 4px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45B7D1;
            }
            QPushButton:pressed {
                background-color: #3CAEA3;
            }
        """)
        self.stence_switch_btn.setToolTip("点击切换stence模型启用状态")
        self.stence_switch_btn.setDefault(False)
        self.stence_switch_btn.setAutoDefault(False)
        self.stence_switch_btn.clicked.connect(self.toggle_stence_model)
        top_status_layout.addWidget(self.stence_switch_btn)

        top_status_layout.addStretch()

        self.resource_label = QLabel("📊 系统资源: 初始化...")
        self.resource_label.setStyleSheet("""
            background-color: #2c3e50;
            color: #ecf0f1;
            font-size: 10px;
            padding: 1px 10px;
            border-radius: 3px;
        """)
        self.resource_label.setFixedHeight(18)
        self.resource_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top_status_layout.addWidget(self.resource_label)

        main_layout.addLayout(top_status_layout)

        self._update_api_status()

        self.resource_timer = QTimer()
        self.resource_timer.timeout.connect(self.update_resource_usage)
        self.resource_timer.start(3000)

        self.rag_status_timer = QTimer()
        self.rag_status_timer.timeout.connect(self._update_rag_status)
        self.rag_status_timer.start(2000)

        self._init_rag_search_deferred()

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        self.btn_new_file = QPushButton("📄 新建文件")
        self.btn_new_file.setStyleSheet("""
            QPushButton {
                background-color: #9B59B6; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #8E44AD; }
            QPushButton:pressed { background-color: #7D3C98; }
        """)
        self.btn_new_file.clicked.connect(self._create_new_file)
        self.btn_new_file.setDefault(False)
        self.btn_new_file.setAutoDefault(False)
        self.btn_new_file.setToolTip("[NEW_FILE]\n函数: _create_new_file\n位置: 第571行\n说明: 在数据库中新建一个知识文件")
        btn_layout.addWidget(self.btn_new_file)

        self.lbl_file_count = QLabel("📚 共 0 个文件")
        self.lbl_file_count.setStyleSheet("color: #666; font-size: 12px; padding: 5px 10px; font-family: Microsoft YaHei, 微软雅黑;")
        btn_layout.addWidget(self.lbl_file_count)

        self.btn_export = QPushButton("📤 导出")
        self.btn_export.setStyleSheet("""
            QPushButton {
                background-color: #FF6B6B; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #FF5252; }
            QPushButton:pressed { background-color: #E55555; }
        """)
        self.btn_export.clicked.connect(self.export_knowledge)
        self.btn_export.setDefault(False)
        self.btn_export.setAutoDefault(False)
        self.btn_export.setToolTip("[EXPORT]\n函数: export_knowledge\n位置: 第735行\n说明: 导出选中的知识到txt文件")
        btn_layout.addWidget(self.btn_export)

        btn_layout.addSpacing(20)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 输入关键词搜索...")
        self.search_input.setMinimumWidth(280)
        self.search_input.setMaximumWidth(380)
        self.search_input.setStyleSheet("padding: 8px 15px; font-size: 13px; border: 2px solid #45B7D1; border-radius: 15px; background-color: #ffffff; font-family: Microsoft YaHei, 微软雅黑;")
        btn_layout.addWidget(self.search_input)

        self.btn_search = QPushButton("🔍 搜索")
        self.btn_search.setStyleSheet("""
            QPushButton {
                background-color: #45B7D1; color: black; padding: 8px 20px; font-size: 13px;
                border-radius: 10px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #3BA3BA; }
            QPushButton:pressed { background-color: #2D8A9E; }
        """)
        self.btn_search.clicked.connect(self.on_search_button_clicked)
        self.btn_search.setDefault(False)
        self.btn_search.setAutoDefault(False)
        self.btn_search.setToolTip("[SEARCH]\n函数: on_search_button_clicked\n位置: 第3257行\n说明: 关键词全文搜索")
        btn_layout.addWidget(self.btn_search)

        self.rerank_checkbox = QCheckBox("🔀 重排序")
        self.rerank_checkbox.setChecked(True)
        self.rerank_checkbox.setStyleSheet("font-size: 11px; color: #333;")
        self.rerank_checkbox.setToolTip("启用bge-reranker-base重排序模型优化搜索结果顺序")
        self.rerank_checkbox.stateChanged.connect(self._toggle_rerank)
        btn_layout.addWidget(self.rerank_checkbox)

        self.btn_reset_search = QPushButton("🔄 重置")
        self.btn_reset_search.setStyleSheet("""
            QPushButton {
                background-color: #A8E6CF; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #8DD3BC; }
            QPushButton:pressed { background-color: #72C0A7; }
        """)
        self.btn_reset_search.clicked.connect(self.reset_search)
        self.btn_reset_search.setDefault(False)
        self.btn_reset_search.setAutoDefault(False)
        self.btn_reset_search.setVisible(True)
        self.btn_reset_search.setToolTip("[🔄 重置]\n函数: reset_search\n位置: 第3557行\n说明: 重置搜索，恢复默认显示")
        btn_layout.addWidget(self.btn_reset_search)

        self.btn_vector_search = QPushButton("📊 向量搜索")
        self.btn_vector_search.setStyleSheet("""
            QPushButton {
                background-color: #9B59B6; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #8E44AD; }
            QPushButton:pressed { background-color: #7D3C98; }
        """)
        self.btn_vector_search.clicked.connect(self.on_vector_search_clicked)
        self.btn_vector_search.setDefault(False)
        self.btn_vector_search.setAutoDefault(False)
        self.btn_vector_search.setToolTip("[VECTOR_SEARCH]\n函数: on_vector_search_clicked\n位置: 第2510行\n说明: 基于向量相似度的搜索")
        btn_layout.addWidget(self.btn_vector_search)

        self.btn_ai_search = QPushButton("🤖 AI搜索")
        self.btn_ai_search.setStyleSheet("""
            QPushButton {
                background-color: #FF6B6B; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QPushButton:hover { background-color: #FF5252; }
            QPushButton:pressed { background-color: #E55555; }
        """)
        self.btn_ai_search.clicked.connect(self.on_ai_search_clicked)
        self.btn_ai_search.setDefault(False)
        self.btn_ai_search.setAutoDefault(False)
        self.btn_ai_search.setToolTip("[AI_SEARCH]\n函数: on_ai_search_clicked\n位置: 第2484行\n说明: AI智能分析搜索")
        btn_layout.addWidget(self.btn_ai_search)

        btn_layout.addStretch()

        self.btn_tools = QToolButton()
        self.btn_tools.setText("🔧 工具")
        self.btn_tools.setStyleSheet("""
            QToolButton {
                background-color: #95a5a6; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
            }
            QToolButton:hover { background-color: #7f8c8d; }
            QToolButton:pressed { background-color: #6c7a7d; }
        """)
        tools_menu = QMenu(self.btn_tools)
        tools_menu.addAction("📋 查看所有知识点", self._show_all_knowledge_items)
        tools_menu.addAction("🧪 测试重排序", self._show_rerank_test_dialog)
        self.btn_tools.setMenu(tools_menu)
        self.btn_tools.setPopupMode(QToolButton.InstantPopup)
        btn_layout.addWidget(self.btn_tools)

        main_layout.addLayout(btn_layout)
        splitter = QSplitter(Qt.Horizontal)
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 5, 0)
        left_layout.addWidget(QLabel("📁 知识库文件列表"))
        self.files_list = QListWidget()
        self.files_list.setMinimumWidth(150)
        self.files_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.files_list.setStyleSheet("""
            QListWidget { border: 2px solid #FFD93D; border-radius: 10px; padding: 8px; font-size: 13px; background-color: #ffffff; outline: none; }
            QListWidget::item { padding: 10px; border-bottom: 1px solid #FFE66D; border-radius: 5px; margin: 2px; outline: none; }
            QListWidget::item:selected { background-color: #FF6B6B; color: black; border-radius: 5px; outline: none; }
            QListWidget::item:hover { background-color: #FFE66D; border-radius: 5px; outline: none; }
            QListWidget::item:focus { outline: none; border: none; }
        """)
        self.files_list.itemClicked.connect(self.on_file_selected)
        left_layout.addWidget(self.files_list)
        files_btn_layout = QHBoxLayout()

        self.btn_import_file = QPushButton("📂 导入文件")
        self.btn_import_file.setStyleSheet("""
            QPushButton {
                background-color: #9B59B6; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
                min-width: 80px;
            }
            QPushButton:hover { background-color: #8E44AD; }
            QPushButton:pressed { background-color: #7D3C98; }
        """)
        self.btn_import_file.clicked.connect(self._import_new_file)
        self.btn_import_file.setToolTip("[IMPORT_FILE]\n函数: _import_new_file\n位置: 第1023行\n说明: 导入新的知识文件到数据库\n将创建新的文件条目")
        files_btn_layout.addWidget(self.btn_import_file)

        self.btn_delete_file = QPushButton("🗑️ 删除")
        self.btn_delete_file.setStyleSheet("""
            QPushButton {
                background-color: #E74C3C; color: black; padding: 8px 15px; font-size: 12px;
                border-radius: 8px; font-weight: bold; font-family: Microsoft YaHei, 微软雅黑;
                min-width: 80px;
            }
            QPushButton:hover { background-color: #C0392B; }
            QPushButton:pressed { background-color: #A93226; }
        """)
        self.btn_delete_file.clicked.connect(self._delete_selected_file)
        self.btn_delete_file.setToolTip("[🗑️ 删除文件]\n函数: _delete_selected_file\n位置: 第1069行\n说明: 删除选中的文件及其所有知识点")
        files_btn_layout.addWidget(self.btn_delete_file)

        files_btn_layout.addStretch()
        left_layout.addLayout(files_btn_layout)
        splitter.addWidget(left_widget)
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QLabel("📋 知识点列表（双击标题或内容可编辑）"))
        self.items_table = QTableWidget()
        self.items_table.setColumnCount(4)
        self.items_table.setHorizontalHeaderLabels(["匹配", "标题", "内容", "操作"])
        self.items_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.items_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.items_table.setColumnWidth(1, 150)
        self.items_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.items_table.setColumnWidth(2, 300)
        self.items_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.items_table.setColumnWidth(3, 80)
        self.items_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.items_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.items_table.setWordWrap(True)
        self.items_table.verticalHeader().setDefaultSectionSize(100)
        self.items_table.resizeRowsToContents()
        self.items_table.cellDoubleClicked.connect(self.on_item_double_click)
        self.items_table.cellChanged.connect(self.on_cell_changed)
        self.items_table.setItemDelegate(NoSelectionRectDelegate(self.items_table))
        self.items_table.setStyleSheet("""
            QTableWidget { border: 2px solid #bdc3c7; font-size: 13px; background-color: #f8f9fa; }
            QTableWidget::item { padding: 8px; outline: none; border: none; border-bottom: 1px solid #bdc3c7; border-right: 1px solid #bdc3c7; }
            QTableWidget::item:selected { background-color: #A8E6CF; color: #333; }
            QTableWidget::item:focus { outline: none; border: none; }
            QHeaderView::section { background-color: #FFE66D; color: #333; padding: 10px; font-weight: bold; font-size: 13px; border: 1px solid #bdc3c7; }
            QHeaderView::section:hover { background-color: #f1c40f; }
            QTableCornerButton::section { background-color: #FFE66D; border: 1px solid #bdc3c7; }
        """)
        right_layout.addWidget(self.items_table)

        self.copied_label = QLabel("已复制 ✓", self.items_table)
        self.copied_label.setWindowFlags(Qt.ToolTip)
        self.copied_label.setStyleSheet("""
            background-color: rgba(39, 174, 96, 150);
            color: black;
            padding: 6px 16px;
            border-radius: 12px;
            font-size: 13px;
            font-weight: bold;
            border: 1px solid rgba(39, 174, 96, 100);
        """)
        self.copied_label.hide()
        self.copied_timer = QTimer()
        self.copied_timer.setSingleShot(True)

        self.search_loading_label = QLabel("🔄 搜索中...", self.items_table)
        self.search_loading_label.setWindowFlags(Qt.ToolTip)
        self.search_loading_label.setStyleSheet("""
            background-color: rgba(52, 152, 219, 200);
            color: black;
            padding: 10px 20px;
            border-radius: 15px;
            font-size: 14px;
            font-weight: bold;
            border: 2px solid rgba(41, 128, 185, 150);
        """)
        self.search_loading_label.hide()

        self.items_table.cellClicked.connect(self.on_cell_clicked)

        items_btn_layout = QHBoxLayout()
        self.btn_add_single = QPushButton("➕ 添加知识点")
        self.btn_add_single.setStyleSheet("background-color: #e67e22; color: black; padding: 8px 15px; font-size: 11px; border-radius: 8px; font-weight: bold;")
        self.btn_add_single.setDefault(False)
        self.btn_add_single.setAutoDefault(False)
        self.btn_add_single.setToolTip("[ADD_POINT]\n函数: add_single_knowledge\n位置: 第622行\n说明: 在当前选中文件中添加新知识点")
        self.btn_add_single.clicked.connect(self.add_single_knowledge)
        items_btn_layout.addWidget(self.btn_add_single)

        self.btn_import_point = QPushButton("📥 导入知识点")
        self.btn_import_point.setStyleSheet("background-color: #27AE60; color: black; padding: 8px 15px; font-size: 11px; border-radius: 8px; font-weight: bold;")
        self.btn_import_point.setDefault(False)
        self.btn_import_point.setAutoDefault(False)
        self.btn_import_point.clicked.connect(self._import_point_to_file)
        self.btn_import_point.setToolTip("[IMPORT_POINTS]\n函数: _import_point_to_file\n位置: 第1001行\n说明: 将txt文件中的知识点导入到当前选中的文件\n格式：【标题】内容")
        items_btn_layout.addWidget(self.btn_import_point)

        self.btn_delete_item = QPushButton("🗑️ 删除知识点")
        self.btn_delete_item.setStyleSheet("background-color: #E74C3C; color: black; padding: 8px 15px; font-size: 11px; border-radius: 8px; font-weight: bold;")
        self.btn_delete_item.setDefault(False)
        self.btn_delete_item.setAutoDefault(False)
        self.btn_delete_item.setToolTip("[DELETE_POINT]\n函数: _delete_selected_item\n位置: 第1119行\n说明: 删除选中的知识点")
        self.btn_delete_item.clicked.connect(self._delete_selected_item)
        items_btn_layout.addWidget(self.btn_delete_item)

        items_btn_layout.addStretch()
        right_layout.addLayout(items_btn_layout)
        splitter.addWidget(right_widget)
        splitter.setSizes([200, 800])
        main_layout.addWidget(splitter)

        self.status_progress_bar = QProgressBar()
        self.status_progress_bar.setFixedHeight(8)
        self.status_progress_bar.setStyleSheet("""
            QProgressBar {
                border: none;
                background-color: #f0f0f0;
                text-align: left;
            }
            QProgressBar::chunk {
                background-color: #45B7D1;
            }
        """)
        self.status_progress_bar.setVisible(False)
        main_layout.addWidget(self.status_progress_bar)

        # 底部按钮水平布局
        bottom_btn_layout = QHBoxLayout()
        bottom_btn_layout.addStretch()

        self.btn_rebuild_index = QPushButton("🔨 重建索引")
        self.btn_rebuild_index.setStyleSheet("QPushButton { background-color: #E67E22; color: black; padding: 8px 25px; font-size: 12px; border-radius: 8px; font-weight: bold; } QPushButton:hover { background-color: #D35400; }")
        self.btn_rebuild_index.clicked.connect(self.on_rebuild_index_clicked)
        self.btn_rebuild_index.setToolTip("[🔨 重建索引]\n函数: on_rebuild_index_clicked\n位置: 约第552行\n说明: 重建向量索引")
        self.btn_rebuild_index.setDefault(False)
        self.btn_rebuild_index.setAutoDefault(False)

        close_btn = QPushButton("关闭")
        close_btn.setStyleSheet("QPushButton { background-color: #FF6B6B; color: black; padding: 8px 25px; font-size: 12px; border-radius: 8px; font-weight: bold; } QPushButton:hover { background-color: #FF8E8E; }")
        close_btn.clicked.connect(self.close)

        bottom_btn_layout.addWidget(self.btn_rebuild_index)
        bottom_btn_layout.addWidget(close_btn)

        main_layout.addLayout(bottom_btn_layout)

    def import_file(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "选择知识库文件", "", "文本文件 (*.txt);;所有文件 (*.*)")
        if file_path:
            success, msg = self.db.import_knowledge_file(file_path)
            if success:
                QMessageBox.information(self, "✅ 成功", msg)
                self.load_data()
            else:
                QMessageBox.warning(self, "⚠️ 导入失败", msg)

    def _create_new_file(self):
        """在数据库中新建一个知识文件"""
        dialog = QDialog(self)
        dialog.setWindowTitle("📄 新建知识库文件")
        dialog.resize(450, 150)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("请输入文件名："))
        name_input = QLineEdit()
        name_input.setPlaceholderText("如：商品知识库、My Knowledge")
        layout.addWidget(name_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        ok_btn = QPushButton("创建")
        ok_btn.setStyleSheet("background-color: #27AE60; color: black; padding: 8px 20px; border-radius: 5px;")
        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("background-color: #95a5a6; color: black; padding: 8px 20px; border-radius: 5px;")

        def do_create():
            name = name_input.text().strip()
            if not name:
                QMessageBox.warning(self, "⚠️ 提示", "请输入文件名！")
                return
            file_name = f"{name}.txt"

            db_files = self.db.get_unique_files()
            for _, existing_name, _ in db_files:
                if existing_name == file_name:
                    QMessageBox.warning(self, "⚠️ 提示", "文件已存在，请使用其他名称！")
                    return

            self.db.safe_execute(
                "INSERT INTO knowledge_base (file_path, file_name, title, content, is_active, is_system, created_at, updated_at) VALUES (?, ?, ?, ?, 1, 0, datetime('now'), datetime('now'))",
                (f"__virtual__/{file_name}", file_name, "__空文件__", "")
            )
            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()

            self._show_toast(f"✅ 文件「{file_name}」已创建")
            dialog.accept()
            self.load_data()

        ok_btn.clicked.connect(do_create)
        cancel_btn.clicked.connect(dialog.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dialog.exec_()

    def add_single_knowledge(self):
        """在当前选中的文件中添加新知识点"""
        current_file_item = self.files_list.currentItem()
        if not current_file_item:
            QMessageBox.warning(self, "⚠️ 提示", "请先在左侧选择一个知识库文件！")
            return

        display_name = current_file_item.text()
        file_name = None
        for prefix in ["📦 ", "📁 ", "📦", "📁"]:
            if display_name.startswith(prefix):
                parts = display_name[len(prefix):].split(" (系统)")
                file_name = parts[0].strip()
                break
        if file_name is None:
            file_name = display_name.strip()

        if "(系统)" in display_name:
            QMessageBox.warning(self, "⚠️ 提示", "系统知识库文件无法添加知识点！")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("➕ 添加知识点")
        dialog.resize(500, 300)
        layout = QVBoxLayout(dialog)

        layout.addWidget(QLabel("标题："))
        title_input = QLineEdit()
        title_input.setPlaceholderText("输入知识点标题")
        layout.addWidget(title_input)

        layout.addWidget(QLabel("内容："))
        content_input = QTextEdit()
        content_input.setPlaceholderText("输入知识点内容")
        layout.addWidget(content_input)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        ok_btn = QPushButton("添加")
        ok_btn.setStyleSheet("background-color: #27AE60; color: black; padding: 8px 20px; border-radius: 5px;")

        def do_add():
            title = title_input.text().strip()
            content = content_input.toPlainText().strip()
            if not title:
                QMessageBox.warning(self, "⚠️ 提示", "请输入标题！")
                return
            if not content:
                QMessageBox.warning(self, "⚠️ 提示", "请输入内容！")
                return

            # 检查当前文件中是否有重复标题
            existing = self.db.safe_fetchall(
                "SELECT id FROM knowledge_base WHERE file_name=? AND title=?",
                (file_name, title)
            )
            if existing:
                QMessageBox.warning(self, "⚠️ 重复标题", f"标题「{title}」已存在于当前文件中！")
                return

            self.db.safe_execute(
                "INSERT INTO knowledge_base (file_path, file_name, title, content, is_active, is_system, created_at, updated_at) VALUES (?, ?, ?, ?, 1, 0, datetime('now'), datetime('now'))",
                (f"__virtual__/{file_name}", file_name, title, content)
            )
            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()

            new_item_id = self.db.cursor.lastrowid if hasattr(self.db, 'cursor') else None
            QTimer.singleShot(50, lambda: self._sync_single_item_to_vector(new_item_id, title, content))

            self._show_toast("✅ 知识点添加成功")
            dialog.accept()
            self.load_data()

        ok_btn.clicked.connect(do_add)
        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("background-color: #95a5a6; color: black; padding: 8px 20px; border-radius: 5px;")
        cancel_btn.clicked.connect(dialog.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        dialog.exec_()

    def get_full_content(self, item_id):
        try:
            rows = self.db.safe_fetchall("SELECT content FROM knowledge_base WHERE id=?", (item_id,))
            if rows:
                return rows[0][0]
        except Exception:
            pass
        return ""

    def edit_knowledge_content(self, title, content):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"编辑知识点 - {title}")
        dialog.resize(600, 400)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"标题: {title}"))
        text_edit = QTextEdit()
        text_edit.setText(content)
        layout.addWidget(text_edit)
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("💾 保存")
        save_btn.clicked.connect(dialog.accept)
        btn_layout.addWidget(save_btn)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(dialog.reject)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        if dialog.exec_() == QDialog.Accepted:
            return text_edit.toPlainText()
        return None

    def save_knowledge_content(self, item_id, content):
        try:
            self.db.safe_execute(
                "UPDATE knowledge_base SET content=?, updated_at=? WHERE id=?",
                (content, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), item_id)
            )
            QMessageBox.information(self, "✅ 成功", "知识点内容已保存！")
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 失败", f"保存失败: {e}")

    def export_knowledge(self):
        selected_files = self._get_selected_files()
        all_items = self.db.get_all_knowledge_items()

        # 如果有选中文件，只导出选中的
        if selected_files:
            items = [item for item in all_items if len(item) >= 3 and item[2] in selected_files]
            file_name_hint = "_".join(selected_files[:2])
            if len(selected_files) > 2:
                file_name_hint += f"_{len(selected_files)-2}个文件"
        else:
            items = all_items
            file_name_hint = "全部知识库"

        # 去重：基于标题+内容进行去重
        seen = set()
        unique_items = []
        for item in items:
            if len(item) >= 5:
                title = item[3] if len(item) > 3 else ""
                content = item[4] if len(item) > 4 else ""
                key = f"{title}|{content}"
                if key not in seen:
                    seen.add(key)
                    unique_items.append(item)

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出知识库", f"knowledge_export_{file_name_hint}.txt",
            "文本文件 (*.txt);;所有文件 (*.*)"
        )

        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    for item in unique_items:
                        item_id, fp, fn, title, content, is_active, is_system = item
                        f.write(f"【{title}】\n{content}\n\n")

                export_count = len(unique_items)
                QMessageBox.information(self, "✅ 成功", f"已导出 {export_count} 条知识到:\n{file_path}")
            except Exception as e:
                QMessageBox.warning(self, "⚠️ 导出失败", f"导出失败: {e}")

    def load_data(self):
        self.items_table.clearSpans()
        if not self._is_search_mode:
            self.items_table.setRowCount(0)

        current_row = self.files_list.currentRow()
        current_file_name = None
        if current_row >= 0 and self.files_list.count() > 0:
            current_item = self.files_list.item(current_row)
            if current_item:
                display_name = current_item.text()
                for prefix in ["📦 ", "📁 ", "📦", "📁"]:
                    if display_name.startswith(prefix):
                        parts = display_name[len(prefix):].split(" (系统)")
                        current_file_name = parts[0].strip()
                        break

        db_files = self.db.get_unique_files()
        db_file_system_map = {}
        db_file_list = []
        for file_path, file_name, is_system in db_files:
            db_file_system_map[file_name] = is_system
            if file_name not in db_file_list:
                db_file_list.append(file_name)

        self.files_list.clear()
        for file_name in sorted(db_file_list):
            is_system = db_file_system_map.get(file_name, 0)
            self.files_list.addItem(f"📦 {file_name} (系统)" if is_system else f"📁 {file_name}")

        file_count = len(db_file_list)
        self.lbl_file_count.setText(f"📚 共 {file_count} 个文件")

        if db_file_list and not self._is_search_mode:
            if current_file_name and current_file_name in db_file_list:
                target_row = -1
                for i in range(self.files_list.count()):
                    item = self.files_list.item(i)
                    display_name = item.text()
                    fn = None
                    for prefix in ["📦 ", "📁 ", "📦", "📁"]:
                        if display_name.startswith(prefix):
                            parts = display_name[len(prefix):].split(" (系统)")
                            fn = parts[0].strip()
                            break
                    if fn is None:
                        fn = display_name
                    if fn == current_file_name:
                        target_row = i
                        break
                if target_row >= 0:
                    self.files_list.setCurrentRow(target_row)
                    self.on_file_selected(self.files_list.item(target_row))
                else:
                    self.files_list.setCurrentRow(0)
                    self.on_file_selected(self.files_list.currentItem())
            else:
                self.files_list.setCurrentRow(0)
                self.on_file_selected(self.files_list.currentItem())
        elif not db_file_list:
            self.items_table.setRowCount(0)

    def _import_file_to_db(self, file_path, target_file_name=None):
        """从文件导入知识点到数据库
        支持两种格式：
        1. TXT格式：【标题】+换行+内容（必须换行）
        2. Excel格式：可配置标题列和内容列
        支持过滤90%相似的内容
        """
        try:
            # 获取目标文件名
            if target_file_name:
                file_name = target_file_name
            else:
                file_name = os.path.basename(file_path)

            # 根据文件扩展名选择解析方式
            file_ext = os.path.splitext(file_path)[1].lower()
            
            if file_ext in ['.xlsx', '.xls']:
                # Excel格式导入
                knowledge_points = self._parse_excel_file(file_path)
            else:
                # TXT格式导入
                knowledge_points = self._parse_txt_file(file_path)

            if not knowledge_points:
                if file_ext in ['.xlsx', '.xls']:
                    QMessageBox.warning(self, "格式错误", "Excel文件中没有找到有效的数据！\n请确保文件包含标题和内容列。")
                else:
                    QMessageBox.warning(self, "格式错误", "没有找到有效的知识点内容！\n必须使用【标题】+换行+内容的格式。")
                return False

            # 获取数据库中已有的知识点（用于去重）
            existing_items = self.db.safe_fetchall(
                "SELECT title, content FROM knowledge_base WHERE file_name=?",
                (file_name,)
            )
            existing_set = set()
            for title, cont in existing_items:
                existing_set.add((title.strip(), cont.strip()))

            # 插入新知识点（去重）
            inserted = 0
            skipped = 0
            inserted_items = []

            for title, body in knowledge_points:
                title_stripped = title.strip()
                body_stripped = body.strip()

                if (title_stripped, body_stripped) in existing_set:
                    skipped += 1
                    continue

                is_duplicate = False
                for existing_title, existing_body in existing_set:
                    similarity = self._calculate_similarity(body_stripped, existing_body)
                    if similarity >= 0.90:  # 修改为90%相似度阈值
                        is_duplicate = True
                        skipped += 1
                        break

                if is_duplicate:
                    continue

                self.db.safe_execute(
                    "INSERT INTO knowledge_base (file_path, file_name, title, content, is_active, is_system, created_at, updated_at) VALUES (?, ?, ?, ?, 1, 0, datetime('now'), datetime('now'))",
                    (file_path, file_name, title_stripped, body_stripped)
                )
                existing_set.add((title_stripped, body_stripped))
                inserted += 1

                new_id = self.db.cursor.lastrowid if hasattr(self.db, 'cursor') else None
                if new_id:
                    inserted_items.append((new_id, title_stripped, body_stripped))

            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()

            if inserted > 0:
                self._show_toast(f"✅ 导入成功: {inserted} 条 (跳过 {skipped} 条重复)")
                QTimer.singleShot(50, lambda: self._sync_items_batch_to_vector(inserted_items))
            else:
                self._show_toast(f"⚠️ 跳过 {skipped} 条重复内容")

            return True

        except Exception as e:
            import traceback
            traceback.print_exc()
            QMessageBox.critical(self, "导入失败", f"导入文件时出错：\n{str(e)}")
            return False

    def _parse_txt_file(self, file_path):
        """解析TXT格式文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # 解析所有知识点
            import re
            pattern = r'【([^】]+)】\s*\n'
            matches = list(re.finditer(pattern, content))

            if not matches:
                return []

            knowledge_points = []
            for i, match in enumerate(matches):
                title = match.group(1).strip()
                if not title:
                    continue

                # 获取内容：从这个【标题】的下一行到下一个【标题】之前
                start_pos = match.end()
                if i + 1 < len(matches):
                    end_pos = matches[i + 1].start()
                else:
                    end_pos = len(content)

                body = content[start_pos:end_pos].strip()

                if body:
                    knowledge_points.append((title, body))

            return knowledge_points

        except Exception as e:
            print(f"解析TXT文件失败: {e}")
            return []

    def _parse_excel_file(self, file_path):
        """解析Excel格式文件，支持列配置"""
        try:
            import pandas as pd
            
            # 读取Excel文件（明确指定引擎）
            if file_path.lower().endswith('.xlsx'):
                df = pd.read_excel(file_path, engine='openpyxl')
            else:
                df = pd.read_excel(file_path, engine='xlrd')
            
            if df.empty:
                return []

            # 显示列选择对话框
            dialog = QDialog(self)
            dialog.setWindowTitle("Excel列配置")
            dialog.resize(400, 200)
            
            layout = QVBoxLayout(dialog)
            
            # 显示列名
            layout.addWidget(QLabel(f"检测到列: {', '.join(df.columns.tolist())}"))
            
            # 标题列选择
            title_layout = QHBoxLayout()
            title_layout.addWidget(QLabel("标题列:"))
            title_combo = QComboBox()
            title_combo.addItems(df.columns.tolist())
            title_layout.addWidget(title_combo)
            layout.addLayout(title_layout)
            
            # 内容列选择
            content_layout = QHBoxLayout()
            content_layout.addWidget(QLabel("内容列:"))
            content_combo = QComboBox()
            content_combo.addItems(df.columns.tolist())
            content_layout.addWidget(content_combo)
            layout.addLayout(content_layout)
            
            # 按钮布局
            btn_layout = QHBoxLayout()
            btn_layout.addStretch()
            
            ok_btn = QPushButton("确定")
            ok_btn.clicked.connect(dialog.accept)
            btn_layout.addWidget(ok_btn)
            
            cancel_btn = QPushButton("取消")
            cancel_btn.clicked.connect(dialog.reject)
            btn_layout.addWidget(cancel_btn)
            
            layout.addLayout(btn_layout)
            
            if dialog.exec_() != QDialog.Accepted:
                return []
            
            title_col = title_combo.currentText()
            content_col = content_combo.currentText()
            
            # 解析数据
            knowledge_points = []
            for index, row in df.iterrows():
                title = str(row[title_col]).strip() if pd.notna(row[title_col]) else ""
                content = str(row[content_col]).strip() if pd.notna(row[content_col]) else ""
                
                if title and content:
                    knowledge_points.append((title, content))
            
            return knowledge_points
            
        except Exception as e:
            print(f"解析Excel文件失败: {e}")
            QMessageBox.warning(self, "Excel解析错误", f"无法解析Excel文件: {str(e)}")
            return []

    def _calculate_similarity(self, text1, text2):
        """计算两个文本的相似度（简单实现）"""
        if not text1 or not text2:
            return 0.0

        # 转换为小写进行比较
        t1 = text1.lower()
        t2 = text2.lower()

        if t1 == t2:
            return 1.0

        # 使用简单的字符级Jaccard相似度
        set1 = set(t1)
        set2 = set(t2)

        intersection = len(set1 & set2)
        union = len(set1 | set2)

        if union == 0:
            return 0.0

        return intersection / union

    def _import_point_to_file(self):
        """导入知识点文件到当前选中的文件"""
        current_item = self.files_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "⚠️ 未选中文件", "请先在左侧选择一个知识库文件，再导入知识点！")
            return

        display_name = current_item.text()
        file_name = None
        for prefix in ["📦 ", "📁 ", "📦", "📁"]:
            if display_name.startswith(prefix):
                parts = display_name[len(prefix):].split(" (系统)")
                file_name = parts[0].strip()
                break
        if file_name is None:
            file_name = display_name.strip()

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            f"选择要导入到「{file_name}」的知识文件",
            "",
            "文本文件 (*.txt);;Excel文件 (*.xlsx);;Excel文件 (*.xls);;所有文件 (*.*)"
        )

        if not file_path:
            return

        success = self._import_file_to_db(file_path, target_file_name=file_name)
        self.load_data()

    def _import_new_file(self):
        """导入新文件（创建新的文件条目并导入知识点）"""
        # 使用更可靠的文件选择器实现
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择要导入的知识文件",
            "",
            "所有文件 (*.*);;文本文件 (*.txt);;Excel文件 (*.xlsx);;Excel文件 (*.xls)"
        )

        if not file_path:
            return

        # 检查文件扩展名是否支持
        file_ext = os.path.splitext(file_path)[1].lower()
        if file_ext not in ['.txt', '.xlsx', '.xls']:
            QMessageBox.warning(self, "⚠️ 不支持的文件格式", 
                f"不支持的文件格式: {file_ext}\n\n"
                "支持的文件格式：\n"
                "• 文本文件 (.txt) - 【标题】+换行+内容\n"
                "• Excel文件 (.xlsx/.xls) - 表格格式，支持列选择")
            return

        file_name = os.path.basename(file_path)

        db_files = self.db.get_unique_files()
        for _, existing_name, _ in db_files:
            if existing_name == file_name:
                QMessageBox.warning(self, "⚠️ 文件已存在", f"文件「{file_name}」已在数据库中，请使用「导入知识点」按钮导入！")
                return

        success = self._import_file_to_db(file_path, target_file_name=file_name)

        if success:
            self.db.safe_execute(
                "DELETE FROM knowledge_base WHERE file_name=? AND title='__空文件__'",
                (file_name,)
            )
            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()

        self.load_data()

    def _delete_selected_file(self):
        """删除选中的文件及其所有知识点"""
        selected_items = self.files_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "⚠️ 未选中", "请先在左侧列表选中要删除的文件")
            return

        file_names = []
        for item in selected_items:
            display_name = item.text()
            file_name = None
            for prefix in ["📦 ", "📁 ", "📦", "📁"]:
                if display_name.startswith(prefix):
                    parts = display_name[len(prefix):].split(" (系统)")
                    file_name = parts[0].strip()
                    break
            if file_name is None:
                file_name = display_name.strip()
            file_names.append(file_name)

        if len(file_names) == 1:
            reply = QMessageBox.question(self, "确认删除",
                f"确定要删除文件「{file_names[0]}」及其所有知识点吗？\n此操作不可恢复！",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        else:
            reply = QMessageBox.question(self, "确认删除",
                f"确定要删除 {len(file_names)} 个文件及其所有知识点吗？\n此操作不可恢复！",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)

        if reply != QMessageBox.Yes:
            return

        deleted_count = 0
        all_deleted_ids = []
        for file_name in file_names:
            try:
                item_ids = self.db.safe_fetchall(
                    "SELECT id FROM knowledge_base WHERE file_name=?",
                    (file_name,)
                )
                for row in item_ids:
                    all_deleted_ids.append(row[0])

                self.db.safe_execute(
                    "DELETE FROM knowledge_base WHERE file_name=?",
                    (file_name,)
                )
                deleted_count += 1
            except Exception as e:
                pass

        if hasattr(self.db, 'conn') and self.db.conn:
            self.db.conn.commit()

        if all_deleted_ids:
            QTimer.singleShot(50, lambda: self._sync_vector_delete(all_deleted_ids))

        QMessageBox.information(self, "✅ 完成", f"已删除 {deleted_count} 个文件的知识点")
        self.load_data()

    def _delete_selected_item(self):
        """删除选中的知识点"""
        selected_rows = self.items_table.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "⚠️ 未选中", "请先选中要删除的知识点行")
            return

        if len(selected_rows) > 1:
            reply = QMessageBox.question(self, "确认删除",
                f"确定要删除 {len(selected_rows)} 条知识点吗？\n此操作不可恢复！",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        else:
            row = selected_rows[0].row()
            title_item = self.items_table.item(row, 1)
            title = title_item.text() if title_item else "未知"
            reply = QMessageBox.question(self, "确认删除",
                f"确定要删除知识点「{title}」吗？\n此操作不可恢复！",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)

        if reply != QMessageBox.Yes:
            return

        self._delete_items_by_rows(selected_rows)

    def _delete_items_by_rows(self, rows):
        """根据行号列表删除知识点"""
        deleted_count = 0
        deleted_ids = []
        for index in sorted(rows, key=lambda x: x.row(), reverse=True):
            row = index.row()
            title_item = self.items_table.item(row, 1)
            if title_item:
                item_id = title_item.data(Qt.UserRole)
                if item_id:
                    try:
                        self._delete_knowledge_item_sync(item_id)
                        deleted_ids.append(item_id)
                        deleted_count += 1
                    except Exception as e:
                        pass

        if deleted_count > 0:
            self._show_toast(f"已删除 {deleted_count} 条知识点")

            if self._is_search_mode and self._search_results:
                for item_id in deleted_ids:
                    self._search_results = [r for r in self._search_results if r.get('item_id') != item_id]
                self._refresh_search_results_display()
            else:
                self._quick_refresh_display()

            QTimer.singleShot(100, lambda: self._sync_vector_delete(deleted_ids))

    def _delete_knowledge_item_sync(self, item_id):
        """删除知识点（只删数据库，向量同步由_del_sync_vector_delete处理）"""
        try:
            self.db.delete_knowledge_item(item_id)
        except Exception as e:
            print(f"删除知识点失败: {e}")
            raise

    def _sync_vector_delete(self, item_ids):
        """同步删除向量数据库中的文档"""
        if not hasattr(self, 'rag_adapter') or not self.rag_adapter:
            return
        if not hasattr(self.rag_adapter, 'engine') or not self.rag_adapter.engine:
            return
        try:
            for item_id in item_ids:
                self.rag_adapter.engine.vector_store.delete_by_item_id(item_id)
        except Exception as e:
            pass

    def _sync_single_item_to_vector(self, item_id, title, content):
        """将单个知识点同步到向量数据库"""
        if not title or not content:
            return
        if not hasattr(self, 'rag_adapter') or not self.rag_adapter:
            return
        if not hasattr(self.rag_adapter, 'engine') or not self.rag_adapter.engine:
            return
        try:
            text = f"{title}: {content}"
            self.rag_adapter.engine.vector_store.update_document(item_id, text)
        except Exception as e:
            pass

    def _sync_items_batch_to_vector(self, items):
        """批量将知识点同步到向量数据库"""
        if not items:
            return
        if not hasattr(self, 'rag_adapter') or not self.rag_adapter:
            return
        if not hasattr(self.rag_adapter, 'engine') or not self.rag_adapter.engine:
            return
        try:
            for item_id, title, content in items:
                if not title or not content:
                    continue
                try:
                    text = f"{title}: {content}"
                    self.rag_adapter.engine.vector_store.update_document(item_id, text)
                except Exception as e:
                    pass
        except Exception as e:
            pass

    def _quick_delete_item(self, item_id, title):
        """快速删除单个知识点（从操作列按钮调用）"""
        reply = QMessageBox.question(self, "确认删除",
            f"确定要删除知识点「{title}」吗？\n此操作不可恢复！",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        try:
            self._delete_knowledge_item_sync(item_id)
            self._show_toast("✅ 知识点已删除")

            if self._is_search_mode and self._search_results:
                self._search_results = [r for r in self._search_results if r.get('item_id') != item_id]
                self._refresh_search_results_display()
            else:
                self._quick_refresh_display()

            QTimer.singleShot(100, lambda: self._sync_vector_delete([item_id]))
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 错误", f"删除失败: {e}")

    def _quick_edit_item(self, row, item_id):
        """快速编辑知识点内容（从操作列按钮调用）"""
        full_content = None
        file_path = None
        title = None
        for item in self.db.get_all_knowledge_items():
            if item[0] == item_id:
                full_content, file_path, title = item[4], item[1], item[3]
                break
        if full_content is None:
            QMessageBox.warning(self, "⚠️ 错误", "未找到知识点内容")
            return
        self._open_edit_dialog(item_id, title, full_content, file_path)

    def _update_title_in_db(self, item_id, new_title):
        """更新知识点标题"""
        try:
            self.db.safe_execute(
                "UPDATE knowledge_base SET title=?, updated_at=datetime('now') WHERE id=?",
                (new_title, item_id)
            )
            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 错误", f"更新标题失败: {e}")

    def _update_content_in_db(self, item_id, new_content):
        """更新知识点内容"""
        try:
            self.db.safe_execute(
                "UPDATE knowledge_base SET content=?, updated_at=datetime('now') WHERE id=?",
                (new_content, item_id)
            )
            if hasattr(self.db, 'conn') and self.db.conn:
                self.db.conn.commit()
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 错误", f"更新内容失败: {e}")

    def load_knowledge_items(self):
        self.on_file_selected(self.files_list.currentItem())

    def on_file_selected(self, item):
        if not item:
            return

        # 如果有搜索内容且有上次的搜索类型，切换文件时自动重新搜索
        search_query = self.search_input.text().strip()
        if search_query and self._last_search_type:
            last_type = self._last_search_type  # 捕获当前值
            QTimer.singleShot(50, lambda: self._rerun_last_search(search_query))
            return

        if self._is_search_mode:
            return

        display_name = item.text()
        file_name = None
        for prefix in ["📦 ", "📁 ", "📦", "📁"]:
            if display_name.startswith(prefix):
                parts = display_name[len(prefix):].split(" (系统)")
                file_name = parts[0].strip()
                break
        if file_name is None:
            file_name = display_name.strip()

        items = self.db.get_all_knowledge_items()
        file_items = [x for x in items if x[2] == file_name and x[3] != "__空文件__"]

        # 去重：基于标题+内容
        seen_content = set()
        unique_items = []
        for item in file_items:
            content_key = f"{item[3]}|{item[4]}"  # title|content
            if content_key not in seen_content:
                seen_content.add(content_key)
                unique_items.append(item)
        
        self.items_table.setRowCount(len(unique_items))
        for row, item_data in enumerate(unique_items):
            item_id, file_path, file_name, title, content, is_active, is_system = item_data

            # 列1: 匹配（显示"-"表示非搜索模式）
            match_item = QTableWidgetItem("-")
            match_item.setForeground(QColor("#95a5a6"))
            match_item.setTextAlignment(Qt.AlignCenter)
            self.items_table.setItem(row, 0, match_item)

            # 列2: 标题
            title_display = f"【系统】{title}" if is_system else title
            title_item = QTableWidgetItem(title_display)
            title_item.setData(Qt.UserRole, item_id)
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)

            # 列3: 内容预览
            content_preview = content if content else ""
            content_item = QTableWidgetItem(content_preview)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)

            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

        self.items_table.resizeRowsToContents()

    def delete_item(self, item_id):
        reply = QMessageBox.question(self, "确认删除", "确定要删除这个知识点吗？", QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            delete_success = False
            rows = self.db.safe_fetchall("SELECT file_path, title, content FROM knowledge_base WHERE id=?", (item_id,))
            if rows:
                file_path, title, content = rows[0][0], rows[0][1], rows[0][2]
                if file_path and os.path.exists(file_path):
                    try:
                        self._sync_enabled = False
                        with open(file_path, 'r', encoding='utf-8') as f:
                            lines = f.readlines()
                        
                        # 新格式：查找【标题】行并删除标题+内容
                        title_pattern = f"【{title}】"
                        title_line_idx = -1
                        for i, line in enumerate(lines):
                            if line.strip() == title_pattern:
                                title_line_idx = i
                                break
                        
                        if title_line_idx >= 0:
                            # 找到标题，确定内容范围
                            content_start = title_line_idx
                            content_end = len(lines)
                            for i in range(title_line_idx + 1, len(lines)):
                                if lines[i].strip().startswith("【") and lines[i].strip().endswith("】"):
                                    content_end = i
                                    break
                            
                            # 删除标题和内容行
                            new_lines = lines[:content_start] + lines[content_end:]
                            
                            with open(file_path, 'w', encoding='utf-8') as f:
                                f.writelines(new_lines)
                            delete_success = True
                        
                        self._sync_enabled = True
                        QTimer.singleShot(100, self._reenable_sync)
                    except Exception as e:
                        self._sync_enabled = True
                        print(f"删除文件内容失败: {e}")
            
            # 删除数据库记录
            self.db.delete_knowledge_item(item_id)
            
            # 快速刷新显示（不触发完整同步）
            if hasattr(self, '_quick_refresh_display'):
                self._quick_refresh_display()
            else:
                self.load_data()
            
            # 提示用户结果
            if delete_success:
                QMessageBox.information(self, "✅ 成功", "知识点已删除！")
            else:
                QMessageBox.warning(self, "⚠️ 警告", "知识点已从数据库删除，但本地文件可能未更新。")

    def on_item_double_click(self, row, col):
        # 匹配列（col == 0）不支持双击编辑
        if col == 0:
            return

        # 处理标题列的双击（col == 1）
        if col == 1:
            item = self.items_table.item(row, 1)
            if not item:
                return
            
            # 获取原始标题（从UserRole + 1）
            original_title = item.data(Qt.UserRole + 1)
            if not original_title:
                # 如果没有保存原始标题，从数据库获取
                item_id = item.data(Qt.UserRole)
                for db_item in self.db.get_all_knowledge_items():
                    if db_item[0] == item_id:
                        original_title = db_item[3]
                        break
            
            if original_title:
                # 设置编辑文本为原始标题
                item.setText(original_title)
                # 启动编辑
                self.items_table.editItem(item)
            return
        
        # 处理内容列的双击（col == 2）
        if col != 2:
            return
        item_id = self.items_table.item(row, 1).data(Qt.UserRole)
        full_content = None
        file_path = None
        title = None
        for item in self.db.get_all_knowledge_items():
            if item[0] == item_id:
                full_content, file_path, title = item[4], item[1], item[3]
                break
        if full_content is None:
            return
        self._open_edit_dialog(item_id, title, full_content, file_path)

    def _open_edit_dialog(self, item_id, title, full_content, file_path):
        """打开编辑对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle(f"✏️ 编辑知识点 - {title}")
        dialog.resize(700, 500)
        main_layout = QVBoxLayout(dialog)

        header_layout = QHBoxLayout()
        edit_indicator = QLabel("✏️ 编辑模式")
        edit_indicator.setStyleSheet("background-color: #3498db; color: black; padding: 5px 15px; border-radius: 5px; font-weight: bold;")
        header_layout.addWidget(edit_indicator)
        header_layout.addWidget(QLabel(f"标题: {title}"))
        header_layout.addStretch()
        main_layout.addLayout(header_layout)

        main_layout.addWidget(QLabel("内容："))
        content_input = QTextEdit()
        content_input.setText(full_content)
        content_input.setStyleSheet("""
            font-size: 14px;
            padding: 10px;
            border: 3px solid #3498db;
            border-radius: 5px;
            background-color: #f0f8ff;
        """)
        content_input.setPlaceholderText("在此输入内容...")
        main_layout.addWidget(content_input)

        status_label = QLabel("📝 正在编辑...")
        status_label.setStyleSheet("color: #3498db; font-size: 12px; font-weight: bold;")
        main_layout.addWidget(status_label)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        def save_and_sync():
            new_content = content_input.toPlainText()
            if new_content == full_content:
                dialog.accept()
                return
            self.db.update_knowledge_content(item_id, new_content)

            if hasattr(self, 'rag_adapter') and self.rag_adapter and hasattr(self.rag_adapter, 'engine') and self.rag_adapter.engine:
                try:
                    text = f"{title}: {new_content}"
                    self.rag_adapter.engine.vector_store.update_document(item_id, text)
                    status_label.setText("✅ 已同步到向量数据库")
                except Exception as e:
                    status_label.setText("⚠️ 向量同步失败")

            file_sync_success = True
            if file_path and os.path.exists(file_path):
                try:
                    self._sync_enabled = False
                    with open(file_path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                    title_pattern = f"【{title}】"
                    title_line_idx = -1
                    for i, line in enumerate(lines):
                        if line.strip() == title_pattern:
                            title_line_idx = i
                            break
                    if title_line_idx >= 0:
                        content_start = title_line_idx + 1
                        content_end = len(lines)
                        for i in range(content_start, len(lines)):
                            if lines[i].strip().startswith("【") and lines[i].strip().endswith("】"):
                                content_end = i
                                break
                        new_lines = lines[:title_line_idx]
                        new_lines.append(f"【{title}】\n")
                        new_lines.append(f"{new_content}\n")
                        if content_end < len(lines):
                            new_lines.extend(lines[content_end:])
                        with open(file_path, 'w', encoding='utf-8') as f:
                            f.writelines(new_lines)
                    else:
                        with open(file_path, 'a', encoding='utf-8') as f:
                            f.write(f"\n【{title}】\n{new_content}\n")
                    self._sync_enabled = True
                    QTimer.singleShot(100, self._reenable_sync)
                except Exception as e:
                    self._sync_enabled = True
                    print(f"同步到文件失败: {e}")
                    status_label.setText(f"⚠️ 文件同步失败: {e}")
                    file_sync_success = False

            if file_sync_success:
                self._show_toast("✅ 知识点已更新")

            dialog.accept()

            if self._is_search_mode and self._search_results:
                for r in self._search_results:
                    if r.get('item_id') == item_id:
                        r['content'] = new_content
                        break
                self._refresh_search_results_display()
            else:
                self.load_data()

        save_btn = QPushButton("💾 保存")
        save_btn.setStyleSheet("background-color: #27ae60; color: black; padding: 8px 20px; font-size: 13px; border-radius: 5px;")
        save_btn.clicked.connect(save_and_sync)
        btn_layout.addWidget(save_btn)
        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("background-color: #95a5a6; color: black; padding: 8px 20px; font-size: 13px; border-radius: 5px;")
        cancel_btn.clicked.connect(dialog.reject)
        btn_layout.addWidget(cancel_btn)
        main_layout.addLayout(btn_layout)
        dialog.exec_()

    def delete_selected_file(self):
        current_item = self.files_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "提示", "请先选择要删除的文件！")
            return
        display_name = current_item.text()
        file_name = display_name.split(" ", 1)[1].replace(" (系统)", "") if (display_name.startswith("📦 ") or display_name.startswith("📁 ")) else display_name
        items = self.db.get_all_knowledge_items()
        file_items = [x for x in items if x[2] == file_name]
        if not file_items:
            return
        if file_items[0][6]:
            QMessageBox.warning(self, "提示", "系统知识库文件无法删除！")
            return
        reply = QMessageBox.question(self, "确认删除", f"确定要删除文件「{file_name}」及其所有知识点吗？\n\n💡 注意：本地文件也会被删除！", QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            try:
                fp = os.path.join(self.kb_folder, file_name)
                if os.path.exists(fp):
                    os.remove(fp)
                for x in file_items:
                    self.db.delete_knowledge_item(x[0])
                QMessageBox.information(self, "✅ 成功", f"文件「{file_name}」及本地文件已删除！")
                self.load_data()
            except Exception as e:
                QMessageBox.warning(self, "⚠️ 失败", f"删除失败: {e}")

    def on_cell_changed(self, row, col):
        """单元格内容改变时触发（标题编辑）"""
        if col not in [0, 1]:  # 处理匹配列(0)和标题列(1)
            return

        # 防止递归：如果正在处理编辑，直接返回
        if hasattr(self, '_is_editing') and self._is_editing:
            return

        item = self.items_table.item(row, col)
        if not item:
            return
        
        item_id = item.data(Qt.UserRole)
        new_title = item.text().strip()
        
        if not item_id or not new_title:
            return
        
        # 获取旧标题（从保存的原始标题）
        old_title = item.data(Qt.UserRole + 1)
        if not old_title:
            # 如果没有保存，从数据库获取
            for db_item in self.db.get_all_knowledge_items():
                if db_item[0] == item_id:
                    old_title = db_item[3]
                    break
        
        if not old_title or old_title == new_title:
            return
        
        # 设置编辑标志，防止递归
        self._is_editing = True
        
        # 获取文件路径
        file_path = None
        for db_item in self.db.get_all_knowledge_items():
            if db_item[0] == item_id:
                file_path = db_item[1]
                break
        
        # 检查是否有重复标题
        duplicates = self._check_duplicate_titles(new_title, exclude_id=item_id)
        if duplicates:
            reply = QMessageBox.question(
                self, 
                "⚠️ 发现重复标题", 
                f'标题 "{new_title}" 已存在（{len(duplicates)}个重复）。\n\n是否继续修改？',
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.No:
                # 恢复原标题
                item.setText(old_title)
                self._is_editing = False
                return
        
        # 先同步到文件（以文件为准）
        is_virtual = file_path and file_path.startswith("__virtual__/")
        if is_virtual:
            # 虚拟文件：直接更新数据库
            self.db.safe_execute(
                "UPDATE knowledge_base SET title=? WHERE id=?",
                (new_title, item_id)
            )
            item.setData(Qt.UserRole + 1, new_title)
            self._is_editing = False
            self._quick_refresh_display()
            self._show_toast("✅ 标题已修改")
            return

        if file_path and os.path.exists(file_path):
            try:
                self._sync_enabled = False
                with open(file_path, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                # 查找【旧标题】并替换为【新标题】
                old_pattern = f"【{old_title}】"
                new_pattern = f"【{new_title}】"
                
                title_line_idx = -1
                for i, line in enumerate(lines):
                    if line.strip() == old_pattern:
                        title_line_idx = i
                        lines[i] = line.replace(old_pattern, new_pattern)
                        break
                
                if title_line_idx >= 0:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.writelines(lines)
                    
                    # 文件修改成功后再更新数据库
                    self.db.safe_execute(
                        "UPDATE knowledge_base SET title=? WHERE id=?",
                        (new_title, item_id)
                    )
                    
                    # 更新保存的原始标题
                    item.setData(Qt.UserRole + 1, new_title)
                    
                    QMessageBox.information(self, "✅ 成功", f"标题已修改为：{new_title}")
                else:
                    QMessageBox.warning(self, "⚠️ 失败", f"在文件中未找到标题：{old_title}")
                    item.setText(old_title)
                
                self._sync_enabled = True
                QTimer.singleShot(100, self._reenable_sync)
                
            except Exception as e:
                self._sync_enabled = True
                QMessageBox.warning(self, "⚠️ 失败", f"同步到文件失败: {e}")
                item.setText(old_title)
        else:
            QMessageBox.warning(self, "⚠️ 失败", f"文件不存在：{file_path}")
            item.setText(old_title)
        
        # 清除编辑标志
        self._is_editing = False
    
    def _check_duplicate_titles(self, title, exclude_id=None):
        """检查重复标题（只检查当前选中文件的范围内）"""
        current_item = self.files_list.currentItem()
        if not current_item:
            return []

        display_name = current_item.text()
        file_name = None
        for prefix in ["📦 ", "📁 ", "📦", "📁"]:
            if display_name.startswith(prefix):
                parts = display_name[len(prefix):].split(" (系统)")
                file_name = parts[0].strip()
                break
        if file_name is None:
            file_name = display_name.strip()

        if exclude_id:
            rows = self.db.safe_fetchall(
                "SELECT id, title, file_name FROM knowledge_base WHERE title=? AND id!=? AND file_name=?",
                (title, exclude_id, file_name)
            )
        else:
            rows = self.db.safe_fetchall(
                "SELECT id, title, file_name FROM knowledge_base WHERE title=? AND file_name=?",
                (title, file_name)
            )
        return rows
    
    def _sync_title_change(self, file_path, old_title, new_title):
        """同步标题修改到文件"""
        try:
            self._sync_enabled = False
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 替换标题
            old_pattern = f"【{old_title}】"
            new_pattern = f"【{new_title}】"
            content = content.replace(old_pattern, new_pattern)
            
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            self._sync_enabled = True
            QTimer.singleShot(100, self._reenable_sync)
        except Exception as e:
            self._sync_enabled = True
            print(f"同步标题修改到文件失败: {e}")

    def check_duplicates(self):
        """检测重复话术"""
        try:
            all_items = self.db.get_all_knowledge_items()
            if not all_items:
                QMessageBox.information(self, "检测结果", "知识库为空，无重复内容。")
                return
            
            # 收集重复项
            title_duplicates = {}  # 标题重复
            content_duplicates = {}  # 内容重复
            
            title_map = {}
            content_map = {}
            
            for item in all_items:
                item_id, file_path, file_name, title, content, is_active, is_system = item
                
                # 检查标题重复
                title_key = title.strip()
                if title_key in title_map:
                    if title_key not in title_duplicates:
                        title_duplicates[title_key] = [title_map[title_key]]
                    title_duplicates[title_key].append(item)
                else:
                    title_map[title_key] = item
                
                # 检查内容重复（前100字符）
                content_key = content.strip()[:100]
                if content_key in content_map:
                    if content_key not in content_duplicates:
                        content_duplicates[content_key] = [content_map[content_key]]
                    content_duplicates[content_key].append(item)
                else:
                    content_map[content_key] = item
            
            # 显示检测报告
            self._show_duplicate_report(title_duplicates, content_duplicates)
            
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 检测失败", f"重复检测失败: {e}")
    
    def _show_duplicate_report(self, title_duplicates, content_duplicates):
        """显示重复检测报告"""
        dialog = QDialog(self)
        dialog.setWindowTitle("🔍 重复话术检测报告")
        dialog.resize(800, 600)
        
        layout = QVBoxLayout(dialog)
        
        # 统计信息
        total_title_dups = sum(len(items) for items in title_duplicates.values())
        total_content_dups = sum(len(items) for items in content_duplicates.values())
        
        info_label = QLabel(f"""
        <h3>检测结果</h3>
        <p><b>标题重复:</b> {len(title_duplicates)} 组，共 {total_title_dups} 条</p>
        <p><b>内容重复:</b> {len(content_duplicates)} 组，共 {total_content_dups} 条</p>
        """)
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
        
        # 创建表格显示重复项
        table = QTableWidget()
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels(["类型", "内容", "文件", "操作", "ID"])
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        
        row = 0
        
        # 添加标题重复项
        for title, items in title_duplicates.items():
            for item in items:
                item_id, file_path, file_name, _, content, _, _ = item
                table.insertRow(row)
                table.setItem(row, 0, QTableWidgetItem("🔴 标题重复"))
                table.setItem(row, 1, QTableWidgetItem(f"标题: {title[:50]}...\n内容: {content[:50]}..."))
                table.setItem(row, 2, QTableWidgetItem(file_name))
                
                delete_btn = QPushButton("删除")
                delete_btn.clicked.connect(lambda checked, id=item_id: self.delete_duplicate_item(id, dialog))
                table.setCellWidget(row, 3, delete_btn)
                
                table.setItem(row, 4, QTableWidgetItem(str(item_id)))
                row += 1
        
        # 添加内容重复项
        for content_key, items in content_duplicates.items():
            for item in items:
                item_id, file_path, file_name, title, content, _, _ = item
                table.insertRow(row)
                table.setItem(row, 0, QTableWidgetItem("🟡 内容重复"))
                table.setItem(row, 1, QTableWidgetItem(f"标题: {title}\n内容: {content[:100]}..."))
                table.setItem(row, 2, QTableWidgetItem(file_name))
                
                delete_btn = QPushButton("删除")
                delete_btn.clicked.connect(lambda checked, id=item_id: self.delete_duplicate_item(id, dialog))
                table.setCellWidget(row, 3, delete_btn)
                
                table.setItem(row, 4, QTableWidgetItem(str(item_id)))
                row += 1
        
        layout.addWidget(table)
        
        # 批量操作按钮
        btn_layout = QHBoxLayout()
        auto_clean_btn = QPushButton("🧹 自动清理（保留第一条）")
        auto_clean_btn.clicked.connect(lambda: self.auto_clean_duplicates(title_duplicates, content_duplicates, dialog))
        btn_layout.addWidget(auto_clean_btn)
        
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.accept)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
        
        dialog.exec_()
    
    def delete_duplicate_item(self, item_id, parent_dialog=None):
        """删除重复项"""
        reply = QMessageBox.question(self, "确认删除", "确定要删除这条重复内容吗？", QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.delete_item(item_id)
            if parent_dialog:
                parent_dialog.accept()
                self.check_duplicates()  # 重新检测
    
    def auto_clean_duplicates(self, title_duplicates, content_duplicates, parent_dialog=None):
        """自动清理重复项（保留每组第一条）- 同步删除本地文件"""
        reply = QMessageBox.question(
            self, 
            "确认自动清理", 
            "自动清理将删除每组重复内容中的后续条目，只保留第一条。\n\n⚠️ 同时会从本地文件同步删除！\n\n确定要继续吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        
        deleted_count = 0
        failed_items = []
        
        # 收集所有要删除的项
        items_to_delete = []
        
        # 收集标题重复（保留第一条）
        for title, items in title_duplicates.items():
            for item in items[1:]:  # 跳过第一条
                items_to_delete.append(item)
        
        # 收集内容重复（保留第一条）
        for content_key, items in content_duplicates.items():
            for item in items[1:]:  # 跳过第一条
                items_to_delete.append(item)
        
        # 执行删除（同步到文件）
        for item in items_to_delete:
            item_id = item[0]
            file_path = item[1]
            title = item[3]
            
            # 同步删除本地文件中的内容
            if file_path and os.path.exists(file_path):
                try:
                    self._sync_enabled = False
                    with open(file_path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                    
                    # 查找【标题】行并删除标题+内容
                    title_pattern = f"【{title}】"
                    title_line_idx = -1
                    for i, line in enumerate(lines):
                        if line.strip() == title_pattern:
                            title_line_idx = i
                            break
                    
                    if title_line_idx >= 0:
                        # 找到标题，确定内容范围
                        content_start = title_line_idx
                        content_end = len(lines)
                        for i in range(title_line_idx + 1, len(lines)):
                            if lines[i].strip().startswith("【") and lines[i].strip().endswith("】"):
                                content_end = i
                                break
                        
                        # 删除标题和内容行
                        new_lines = lines[:content_start] + lines[content_end:]
                        
                        with open(file_path, 'w', encoding='utf-8') as f:
                            f.writelines(new_lines)
                    
                    self._sync_enabled = True
                    QTimer.singleShot(100, self._reenable_sync)
                except Exception as e:
                    self._sync_enabled = True
                    failed_items.append(title)
                    print(f"同步删除到文件失败: {e}")
            
            # 删除数据库记录
            self.db.delete_knowledge_item(item_id)
            deleted_count += 1
        
        # 显示清理结果
        if failed_items:
            QMessageBox.warning(
                self, 
                "✅ 清理完成（部分失败）", 
                f"已删除 {deleted_count} 条重复内容。\n\n以下项目文件同步失败：\n" + "\n".join(failed_items)
            )
        else:
            QMessageBox.information(self, "✅ 清理完成", f"已自动删除 {deleted_count} 条重复内容，并已同步到本地文件。")
        
        self.load_data()
        if parent_dialog:
            parent_dialog.accept()

    def rename_selected_file(self):
        current_item = self.files_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "提示", "请先选择要重命名的文件！")
            return
        display_name = current_item.text()
        old_file_name = display_name.split(" ", 1)[1].replace(" (系统)", "") if (display_name.startswith("📦 ") or display_name.startswith("📁 ")) else display_name
        items = self.db.get_all_knowledge_items()
        file_items = [x for x in items if x[2] == old_file_name]
        if not file_items:
            return
        if file_items[0][6]:
            QMessageBox.warning(self, "提示", "系统知识库文件无法重命名！")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("✏️ 重命名文件")
        dialog.resize(400, 150)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"当前文件名：{old_file_name}"))
        layout.addWidget(QLabel("新文件名："))
        new_name_input = QLineEdit()
        new_name_input.setText(old_file_name)
        layout.addWidget(new_name_input)
        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("✅ 确认")
        cancel_btn = QPushButton("取消")
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        if dialog.exec_() == QDialog.Accepted:
            new_file_name = new_name_input.text().strip()
            if not new_file_name:
                QMessageBox.warning(self, "⚠️ 错误", "文件名不能为空！")
                return
            if new_file_name == old_file_name:
                return
            old_fp = os.path.join(self.kb_folder, old_file_name)
            new_fp = os.path.join(self.kb_folder, new_file_name)
            if os.path.exists(new_fp):
                QMessageBox.warning(self, "⚠️ 错误", f"文件「{new_file_name}」已存在！")
                return
            try:
                if os.path.exists(old_fp):
                    os.rename(old_fp, new_fp)
                self.db.safe_execute(
                    "UPDATE knowledge_base SET file_name = ?, file_path = ? WHERE file_name = ?",
                    (new_file_name, new_fp, old_file_name)
                )
                QMessageBox.information(self, "✅ 成功", f"文件「{old_file_name}」已重命名为「{new_file_name}」！")
                self.load_data()
            except Exception as e:
                QMessageBox.warning(self, "⚠️ 失败", f"重命名失败: {e}")

    def clear_all(self):
        reply = QMessageBox.question(self, "确认清空", "确定要清空所有用户知识库吗？系统知识库不会被删除。", QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.db.safe_execute("DELETE FROM knowledge_base WHERE is_system=0")
            QMessageBox.information(self, "✅ 成功", "用户知识库已清空！系统知识库保留。")
            self.load_data()

    def _on_search_timer_timeout(self):
        """搜索定时器超时回调"""
        query = self.search_input.text().strip()
        if query:
            selected_files = self._get_selected_files()
            self.perform_rag_search(query, selected_files=selected_files if selected_files else None)
    
    def on_search_text_changed(self, text):
        """实时搜索（带防抖）"""
        if not text or not text.strip():
            self.reset_search()
            return

        # 取消之前的定时器并重新启动
        self._search_timer.stop()
        self._search_timer.start(300)

    def _init_rag_search_deferred(self):
        """延迟初始化RAG搜索（避免阻塞UI）"""
        QTimer.singleShot(100, self._init_rag_search)

    def _init_rag_search(self):
        """初始化RAG搜索适配器（AI搜索需要）- 使用单例模式避免重复加载"""
        if not self._is_stence_enabled():
            self.rag_adapter = None
            return

        # 检查是否已经初始化过（避免重复加载）
        if hasattr(self, 'rag_adapter') and self.rag_adapter is not None:
            if hasattr(self.rag_adapter, 'engine') and self.rag_adapter.engine is not None:
                if hasattr(self.rag_adapter.engine, '_is_initialized') and self.rag_adapter.engine._is_initialized:
                    return

        try:
            import sys
            import os
            current_dir = os.path.dirname(os.path.abspath(__file__))
            rag_dir = os.path.join(os.path.dirname(current_dir), 'rag')
            if rag_dir not in sys.path:
                sys.path.insert(0, rag_dir)

            from search_ui_adapter import get_search_adapter
            self.rag_adapter = get_search_adapter(self.db)

            import threading
            def init_engine():
                try:
                    self.rag_adapter.initialize(timeout=60)
                except Exception as e:
                    pass
            threading.Thread(target=init_engine, daemon=True).start()
        except Exception as e:
            self.rag_adapter = None
    
    def perform_rag_search(self, query, selected_files=None):
        """执行RAG智能搜索 - 使用向量检索实现语义理解"""
        if not query:
            return

        try:
            # 获取所有知识库条目
            all_items = self.db.get_all_knowledge_items()
            if not all_items:
                return

            # 过滤到选中的文件
            if selected_files:
                all_items = [item for item in all_items if len(item) >= 3 and item[2] in selected_files]

            # 对数据库结果去重 - 基于标题+内容
            unique_items = []
            seen_content = set()
            for item in all_items:
                if len(item) >= 5:
                    item_id, file_path, file_name, title, content = item[0], item[1], item[2], item[3], item[4]
                    # 使用标题+内容作为唯一键
                    content_key = f"{title}|{content}"
                    if content_key not in seen_content:
                        seen_content.add(content_key)
                        unique_items.append(item)

            # 设置搜索模式
            self._is_search_mode = True
            self._is_ai_search_mode = False

            # 使用本地模糊搜索（快速）
            results = self._simple_search(query, unique_items)
            self._search_results = results

            # 显示结果
            self._display_search_results()

        except Exception as e:
            print(f"搜索失败: {e}")
            import traceback
            traceback.print_exc()

    def _simple_search(self, query, items):
        """智能搜索 - 支持精确匹配、包含匹配、模糊匹配"""
        query_lower = query.lower().strip()
        if not query_lower:
            return []

        results = []
        seen_ids = set()

        for item in items:
            if len(item) >= 5:
                item_id = item[0]
                if item_id in seen_ids:
                    continue

                title = item[3] if len(item) > 3 else ""
                content = item[4] if len(item) > 4 else ""

                title_lower = title.lower()
                content_lower = content.lower()

                title_score = self._calc_match_score(title_lower, query_lower, is_title=True)
                content_score = self._calc_match_score(content_lower, query_lower, is_title=False)

                if title_score == 0 and content_score == 0:
                    continue

                if title_score > 0 and content_score > 0:
                    final_score = max(title_score, content_score) + min(title_score, content_score) * 0.2
                    final_score = min(100, final_score)
                    match_type = "标题+内容"
                elif title_score > 0:
                    final_score = title_score
                    match_type = "标题"
                else:
                    final_score = content_score
                    match_type = "内容"

                final_score = round(final_score, 2)

                seen_ids.add(item_id)
                results.append({
                    "rank": len(results) + 1,
                    "item_id": item_id,
                    "title": title,
                    "content": content,
                    "file_name": item[2] if len(item) > 2 else "",
                    "file_path": item[1] if len(item) > 1 else "",
                    "hybrid_score": final_score,
                    "vector_score": 0,
                    "bm25_score": 0,
                    "match_type": match_type,
                    "title_score": title_score,
                    "content_score": content_score
                })

        return sorted(results, key=lambda x: x["hybrid_score"], reverse=True)

    def _calc_match_score(self, text, keyword, is_title=True):
        """计算匹配分数

        优先级顺序：
        1. 精确匹配（最长连续子串）
        2. 包含匹配（所有字符都出现）
        3. 模糊匹配（部分字符出现）

        Args:
            text: 要检查的文本
            keyword: 搜索关键词
            is_title: 是否为标题（影响基础分）
        Returns:
            匹配分数 0-100
        """
        if not text or not keyword:
            return 0

        keyword_len = len(keyword)

        longest_continuous = self._get_longest_continuous(text, keyword)
        if longest_continuous == keyword_len:
            base = 100 if is_title else 65
            return base

        if longest_continuous > 0:
            base = 85 if is_title else 60
            return (longest_continuous / keyword_len) * base

        all_chars_in_text = all(c in text for c in keyword)
        if all_chars_in_text:
            base = 85 if is_title else 60
            return base

        matched_count = sum(1 for c in keyword if c in text)
        if matched_count == 0:
            return 0

        if matched_count == 1:
            return 20 if is_title else 10

        base = 75 if is_title else 40
        return (matched_count / keyword_len) * base

    def _get_longest_continuous(self, text, keyword):
        """获取keyword在text中最长的连续匹配子串长度"""
        if not text or not keyword:
            return 0

        keyword_len = len(keyword)
        text_len = len(text)

        max_match = 0

        for i in range(text_len):
            if text[i] == keyword[0]:
                match_len = 1
                j = i + 1
                k = 1
                while j < text_len and k < keyword_len and text[j] == keyword[k]:
                    match_len += 1
                    j += 1
                    k += 1
                max_match = max(max_match, match_len)

        return max_match

    def _get_similarity(self, text1, text2):
        """计算两个文本的相似度（0-1）"""
        if not text1 or not text2:
            return 0.0

        text1_set = set(text1.replace(" ", ""))
        text2_set = set(text2.replace(" ", ""))

        if not text1_set or not text2_set:
            return 0.0

        intersection = len(text1_set & text2_set)
        union = len(text1_set | text2_set)

        jaccard = intersection / union if union > 0 else 0

        len_ratio = min(len(text1), len(text2)) / max(len(text1), len(text2)) if max(len(text1), len(text2)) > 0 else 0

        return (jaccard * 0.6 + len_ratio * 0.4)

    def _chars_all_in_text(self, text, chars):
        """检查chars中的所有字符是否都出现在text中（不要求顺序）"""
        if not text or not chars:
            return False

        # 只检查每个字符是否存在于文本中，不要求顺序
        for char in chars:
            if char not in text:
                return False
        return True

    def _expand_query(self, query):
        """直接返回原始查询词，不进行同义词扩展"""
        return [query]

    def _fuzzy_match(self, text, query, threshold=0.6):
        """模糊匹配 - 使用简单的编辑距离比例"""
        if not text or not query:
            return False

        # 如果文本包含查询词，直接返回True
        if query in text:
            return True

        # 计算编辑距离比例
        import difflib
        similarity = difflib.SequenceMatcher(None, text, query).ratio()
        return similarity >= threshold

    def _refresh_search_results_display(self):
        """刷新当前搜索结果的显示（不重新搜索）"""
        if not hasattr(self, '_is_search_mode') or not self._is_search_mode:
            return

        if not self._search_results:
            self.items_table.clearSpans()
            self.items_table.setRowCount(1)
            for col in range(4):
                self.items_table.removeCellWidget(0, col)

            no_result_item = QTableWidgetItem("已删除所有匹配结果")
            no_result_item.setTextAlignment(Qt.AlignCenter)
            font = no_result_item.font()
            font.setPointSize(12)
            no_result_item.setFont(font)
            no_result_item.setForeground(QColor("#7f8c8d"))
            self.items_table.setItem(0, 0, no_result_item)

            empty_item = QTableWidgetItem("")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemIsSelectable)
            self.items_table.setItem(0, 1, empty_item)
            self.items_table.setItem(0, 2, empty_item)
            self.items_table.setItem(0, 3, empty_item)
            self.items_table.setSpan(0, 0, 1, 4)
            return

        if self._is_ai_search_mode:
            self._display_ai_search_results(self._search_results)
        else:
            self._display_search_results()

    def _display_search_results(self):
        """显示搜索结果 - 仅显示匹配项"""
        # 更新知识点表格
        self.items_table.clearSpans()

        # 如果没有匹配结果，显示提示
        if not self._search_results:
            self.items_table.setRowCount(1)
            for col in range(4):
                self.items_table.removeCellWidget(0, col)

            no_result_item = QTableWidgetItem("未找到匹配结果")
            no_result_item.setTextAlignment(Qt.AlignCenter)
            font = no_result_item.font()
            font.setPointSize(12)
            no_result_item.setFont(font)
            no_result_item.setForeground(QColor("#7f8c8d"))
            self.items_table.setItem(0, 0, no_result_item)

            suggest_item = QTableWidgetItem('没有找到相关内容\n建议：\n1. 检查关键词拼写\n2. 尝试使用更简短的关键词\n3. 使用相关词汇搜索')
            suggest_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(0, 1, suggest_item)
            self.items_table.setItem(0, 2, QTableWidgetItem(""))
            empty_item = QTableWidgetItem("")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemIsSelectable)
            self.items_table.setItem(0, 3, empty_item)
            self.items_table.setSpan(0, 0, 1, 4)
            return

        # 只显示匹配结果
        self.items_table.setRowCount(len(self._search_results))

        row = 0
        for r in self._search_results:
            rerank_score = r.get("rerank_score", 0)
            hybrid_score = r.get("hybrid_score", 0)
            raw_score = r.get("score", 0)

            if rerank_score > 0 and rerank_score <= 1:
                score = rerank_score
            elif hybrid_score > 1:
                score = hybrid_score / 100.0
            elif hybrid_score > 0:
                score = hybrid_score
            else:
                score = raw_score / 100.0 if raw_score > 1 else raw_score

            score_percent = min(score * 100, 99)
            match_type = r.get("match_type", "匹配")

            # 根据分数计算小火苗数量（0-3个）
            if score_percent >= 80:
                flames = 3
                color = "#ff0000"  # 红色 - 高匹配
            elif score_percent >= 50:
                flames = 2
                color = "#f39c12"  # 橙色 - 中匹配
            elif score_percent >= 20:
                flames = 1
                color = "#3498db"  # 蓝色 - 低匹配
            else:
                flames = 0
                color = "#95a5a6"  # 灰色 - 很低匹配

            # 生成小火苗字符串
            flame_str = "🔥" * flames + "〇" * (3 - flames)
            match_label = f"{flame_str} {score_percent:.2f}%"
            match_item = QTableWidgetItem(match_label)
            match_item.setForeground(QColor(color))
            match_item.setTextAlignment(Qt.AlignCenter)
            self.items_table.setItem(row, 0, match_item)

            # 列2: 标题
            title = r.get("title", "")
            title_item = QTableWidgetItem(title)
            title_item.setData(Qt.UserRole, r.get("item_id"))
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)

            # 列3: 内容预览（最多100字）
            content = r.get("content", "")
            if content.startswith('【') and '】' in content:
                content = content.split('】', 1)[1].lstrip('\n')
            content_item = QTableWidgetItem(content)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)

            # 列4: 操作按钮（编辑和删除）
            item_id = r.get("item_id")
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(2, 2, 2, 2)
            btn_layout.setSpacing(2)

            edit_btn = QPushButton("✏️")
            edit_btn.setStyleSheet("background-color: #3498db; color: black; padding: 2px 6px; font-size: 10px; border-radius: 3px;")
            edit_btn.setToolTip("编辑内容")
            edit_btn.clicked.connect(lambda checked, rid=row, iid=item_id: self._quick_edit_item(rid, iid))
            btn_layout.addWidget(edit_btn)

            delete_btn = QPushButton("🗑️")
            delete_btn.setStyleSheet("background-color: #e74c3c; color: black; padding: 2px 6px; font-size: 10px; border-radius: 3px;")
            delete_btn.setToolTip("删除")
            delete_btn.clicked.connect(lambda checked, iid=item_id, t=title: self._quick_delete_item(iid, t))
            btn_layout.addWidget(delete_btn)

            self.items_table.setCellWidget(row, 3, btn_widget)

            row += 1

        self.items_table.resizeRowsToContents()

    def _update_api_status(self):
        """更新API配置状态显示（最小化版本）"""
        if self.db:
            api_key = self.db.get_setting("ai_api_key", "") or ""
            if api_key:
                # 判断API类型
                if "sk-" in api_key or api_key.startswith("deepseek-"):
                    self.api_status_label.setText("🤖")
                    self.api_status_label.setToolTip("AI API: DeepSeek 已配置")
                else:
                    self.api_status_label.setText("🤖")
                    self.api_status_label.setToolTip("AI API: OpenAI 已配置")
                self.api_status_label.setStyleSheet("color: #27ae60; font-size: 10px;")
            else:
                self.api_status_label.setText("🤖")
                self.api_status_label.setToolTip("AI API未配置")
                self.api_status_label.setStyleSheet("color: #95a5a6; font-size: 10px;")

    def _update_rag_status(self):
        """更新RAG向量索引状态显示"""
        try:
            if not self._is_stence_enabled():
                self.rag_status_label.setText("⚪")
                self.rag_status_label.setToolTip("stence模型未启用")
                self.rag_status_label.setStyleSheet("font-size: 12px;")
                return

            if hasattr(self, 'rag_adapter') and self.rag_adapter:
                if self.rag_adapter.engine and self.rag_adapter.engine._is_initialized:
                    # 检查索引状态
                    try:
                        index_stats = self.rag_adapter.engine.vector_store.get_stats()
                        doc_count = index_stats.get("total_documents", 0)
                        collection_exists = index_stats.get("exists", True)
                        if doc_count > 0 and collection_exists:
                            self.rag_status_label.setText("🟢")
                            self.rag_status_label.setToolTip(f"RAG向量索引: 已构建 ({doc_count} 条) - 可用语义搜索")
                            self.rag_status_label.setStyleSheet("font-size: 12px;")
                        else:
                            self.rag_status_label.setText("🟠")
                            self.rag_status_label.setToolTip("RAG向量索引: 未构建，请点击重建索引")
                            self.rag_status_label.setStyleSheet("font-size: 12px;")
                    except Exception as e:
                        error_msg = str(e)
                        if "does not exist" in error_msg or "not found" in error_msg:
                            self.rag_status_label.setText("🟠")
                            self.rag_status_label.setToolTip("RAG向量索引: 未构建，请点击重建索引")
                            self.rag_status_label.setStyleSheet("font-size: 12px;")
                        else:
                            self.rag_status_label.setText("🔴")
                            self.rag_status_label.setToolTip(f"RAG向量索引: 检查失败 ({e})")
                            self.rag_status_label.setStyleSheet("font-size: 12px;")
                else:
                    self.rag_status_label.setText("🟠")
                    self.rag_status_label.setToolTip("RAG向量索引: 模型加载中...")
                    self.rag_status_label.setStyleSheet("font-size: 12px;")
            else:
                self.rag_status_label.setText("⚪")
                self.rag_status_label.setToolTip("RAG向量索引: 未初始化")
                self.rag_status_label.setStyleSheet("font-size: 12px;")
        except Exception as e:
            self.rag_status_label.setText("⚪")
            self.rag_status_label.setToolTip("RAG向量索引: 未初始化")
            self.rag_status_label.setStyleSheet("font-size: 12px;")
        finally:
            self._update_rerank_status()
            self._check_index_status()

    def _is_stence_enabled(self):
        """检查stence模型是否启用"""
        if self.db:
            return self.db.get_setting("stence_model_enabled", "1") == "1"
        return True

    def _update_stence_switch_status(self):
        """更新stence模型开关状态显示"""
        if self._is_stence_enabled():
            self.stence_switch_btn.setText("🔌 启用")
            self.stence_switch_btn.setStyleSheet("""
                QPushButton {
                    background-color: #4ECDC4;
                    color: black;
                    border: none;
                    border-radius: 4px;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #45B7D1;
                }
            """)
            self.stence_switch_btn.setToolTip("stence模型: 已启用 - 点击关闭")
        else:
            self.stence_switch_btn.setText("⛔ 关闭")
            self.stence_switch_btn.setStyleSheet("""
                QPushButton {
                    background-color: #95a5a6;
                    color: black;
                    border: none;
                    border-radius: 4px;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #7f8c8d;
                }
            """)
            self.stence_switch_btn.setToolTip("stence模型: 未启用 - 点击开启")

    def on_api_status_double_click(self, event):
        """双击AI头像配置API"""
        dialog = QDialog(self)
        dialog.setWindowTitle("🤖 AI API 配置")
        dialog.resize(450, 180)

        layout = QVBoxLayout(dialog)

        info_label = QLabel("请输入AI API Key：")
        layout.addWidget(info_label)

        api_key_input = QLineEdit()
        current_key = self.db.get_setting("ai_api_key", "") if self.db else ""
        api_key_input.setText(current_key)
        api_key_input.setPlaceholderText("sk-... 或 deepseek-...")
        layout.addWidget(api_key_input)

        hint_label = QLabel("💡 支持 OpenAI (sk-...) 或 DeepSeek (deepseek-...) 格式")
        hint_label.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        layout.addWidget(hint_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        save_btn = QPushButton("💾 保存")
        save_btn.setStyleSheet("background-color: #27ae60; color: black; padding: 8px 20px; border-radius: 5px;")
        save_btn.clicked.connect(lambda: self._save_api_key(api_key_input.text(), dialog))
        btn_layout.addWidget(save_btn)

        cancel_btn = QPushButton("取消")
        cancel_btn.setStyleSheet("background-color: #95a5a6; color: black; padding: 8px 20px; border-radius: 5px;")
        cancel_btn.clicked.connect(dialog.close)
        btn_layout.addWidget(cancel_btn)

        layout.addLayout(btn_layout)
        dialog.exec_()

    def _save_api_key(self, api_key, dialog):
        """保存API Key"""
        if self.db:
            self.db.set_setting("ai_api_key", api_key.strip())
        dialog.close()
        self._update_api_status()
        QMessageBox.information(self, "✅ 成功", "API Key 已保存！")

    def toggle_stence_model(self):
        """切换stence模型启用状态"""
        current = self._is_stence_enabled()
        new_value = "0" if current else "1"
        if self.db:
            self.db.set_setting("stence_model_enabled", new_value)
        self._update_stence_switch_status()

        if new_value == "1":
            QMessageBox.information(self, "提示", "stence模型已启用，将在下次打开知识库时加载模型")
        else:
            QMessageBox.information(self, "提示", "stence模型已关闭，将跳过模型加载，加快启动速度")

    def on_rebuild_index_clicked(self):
        """重建索引按钮点击"""
        reply = QMessageBox.question(self, "确认重建索引",
            "确定要重建向量索引吗？\n这将清空现有索引并重新构建。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if reply != QMessageBox.Yes:
            return

        if not hasattr(self, 'rag_adapter') or not self.rag_adapter:
            QMessageBox.warning(self, "⚠️ RAG未初始化", "请先启用stence模型")
            return

        self._rebuild_result = None

        def do_rebuild():
            try:
                all_items = self.db.get_all_knowledge_items()
                if not all_items:
                    self._rebuild_result = ("empty", None)
                    return

                knowledge_items = []
                for item in all_items:
                    if len(item) >= 5:
                        item_id, file_path, file_name, title, content = item[0], item[1], item[2], item[3], item[4]
                        knowledge_items.append((item_id, file_path, file_name, title, content))

                result = self.rag_adapter.build_index(knowledge_items, force=True)
                self._rebuild_result = ("success", result)

            except Exception as e:
                self._rebuild_result = ("error", str(e))

        def check_result():
            if self._rebuild_result is None:
                QTimer.singleShot(100, check_result)
                return
            self._hide_progress()
            status, data = self._rebuild_result
            if status == "empty":
                QMessageBox.information(self, "提示", "知识库为空，无需重建索引")
            elif status == "success":
                if data.get("status") == "success":
                    doc_count = data.get("total_chunks", 0)
                    QMessageBox.information(self, "✅ 索引重建完成",
                        f"索引重建成功！\n\n共索引 {doc_count} 个知识条目")
                else:
                    QMessageBox.warning(self, "⚠️ 索引重建失败", data.get("message", "未知错误"))
            else:
                QMessageBox.critical(self, "❌ 错误", f"重建索引失败：{data}")

        import threading
        self._show_progress("正在重建索引...")
        threading.Thread(target=do_rebuild, daemon=True).start()
        QTimer.singleShot(100, check_result)

    def on_ai_search_clicked(self):
        """AI智能搜索按钮点击 - RAG+AI两轮搜索"""
        self._last_search_type = 'ai'
        query = self.search_input.text().strip()
        if not query:
            QMessageBox.information(self, "提示", "请先输入关键词")
            self.search_input.setFocus()
            return

        # 检查API配置
        if self.db:
            api_key = self.db.get_setting("ai_api_key", "") or ""
            if not api_key:
                QMessageBox.warning(self, "⚠️ 未配置API", "请先配置AI API Key\n\n路径：主界面 → API配置 → 输入DeepSeek或OpenAI的API Key")
                return
        else:
            QMessageBox.warning(self, "⚠️ 错误", "数据库未连接")
            return

        # 获取选中文件
        selected_files = self._get_selected_files()
        
        # 执行AI搜索（传递选中的文件）
        self._perform_ai_search(query, selected_files)

    def on_vector_search_clicked(self):
        """向量搜索按钮点击 - 纯向量检索"""
        self._last_search_type = 'vector'
        query = self.search_input.text().strip()
        if not query:
            QMessageBox.information(self, "提示", "请先输入关键词")
            self.search_input.setFocus()
            return

        if not hasattr(self, 'rag_adapter') or not self.rag_adapter:
            QMessageBox.warning(self, "⚠️ 向量搜索未就绪", "RAG引擎尚未初始化")
            return

        if not hasattr(self.rag_adapter, 'engine') or not self.rag_adapter.engine:
            QMessageBox.warning(self, "⚠️ 向量引擎未就绪", "向量搜索引擎未初始化，请重新打开知识库窗口")
            return

        if not self.rag_adapter.engine._is_initialized:
            reply = QMessageBox.question(self, "⏳ 模型加载中",
                "向量模型正在后台加载中，是否等待加载完成后立即搜索？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if reply == QMessageBox.Yes:
                self.btn_vector_search.setEnabled(False)
                self.btn_vector_search.setText("加载中...")
                for _ in range(30):
                    time.sleep(1)
                    if self.rag_adapter.engine._is_initialized:
                        break
                self.btn_vector_search.setEnabled(True)
                self.btn_vector_search.setText("📊 向量搜索")
                if not self.rag_adapter.engine._is_initialized:
                    QMessageBox.warning(self, "⚠️ 超时", "模型加载超时，请稍后再试")
                    return
            else:
                return

        try:
            # 显示搜索加载动画
            self._show_search_loading("📊 向量搜索中...")

            # 获取选中文件
            selected_files = self._get_selected_files()

            # 获取知识库条目 - 根据选中文件过滤
            all_items = self.db.get_all_knowledge_items()

            if selected_files:
                # 只搜索选中的文件
                all_items = [item for item in all_items if len(item) >= 3 and item[2] in selected_files]

            if not all_items:
                QMessageBox.information(self, "提示", "知识库为空")
                self._hide_progress()
                return

            # 构建搜索列表（仅用于BM25检索，向量检索使用已有索引）
            knowledge_items = []
            for item in all_items:
                if len(item) >= 5:
                    item_id, file_path, file_name, title, content = item[0], item[1], item[2], item[3], item[4]
                    knowledge_items.append((item_id, file_path, file_name, title, content))

            # 直接搜索（使用已有索引）
            # 执行搜索
            results = self.rag_adapter.search(
                query,
                top_k=20,
                selected_files=selected_files,
                use_rag=True,
                use_rerank=self._rerank_enabled if hasattr(self, '_rerank_enabled') else True
            )

            # 打印调试信息
            if hasattr(self, '_debug_mode') and self._debug_mode:
                self._print_debug_results(results, query, "向量搜索")

            # 隐藏进度条
            self._hide_progress()

            if not results:
                self._show_no_results_message(query)
                return

            # 显示结果
            self._show_vector_search_results(results, query)

        except Exception as e:
            self._hide_progress()
            QMessageBox.critical(self, "❌ 向量搜索失败", f"搜索出错：{str(e)}")

    def _show_vector_search_results(self, results, query):
        """显示向量搜索结果"""
        filtered_results = []
        for result in results:
            if isinstance(result, dict):
                title = result.get('title', '')
                content = result.get('content', '')
                if title == "__空文件__" or title == "_空文件_":
                    continue
                if not content or not content.strip():
                    continue
                filtered_results.append(result)

        self._is_search_mode = True
        self._is_ai_search_mode = False
        self._search_results = filtered_results
        self.items_table.clearSpans()
        self.items_table.setRowCount(len(filtered_results))

        for row, result in enumerate(filtered_results):
            if isinstance(result, dict):
                item_id = result.get('item_id', '')
                title = result.get('title', '')
                content = result.get('content', '')
                rerank_score = result.get('rerank_score', 0)
                hybrid_score = result.get('hybrid_score', 0)
                vector_score = result.get('vector_score', 0)
                raw_score = result.get('score', 0)

                if rerank_score > 0 and rerank_score <= 1:
                    score = rerank_score
                elif hybrid_score > 1:
                    score = hybrid_score / 100.0
                elif hybrid_score > 0:
                    score = hybrid_score
                elif vector_score > 0 and vector_score <= 1:
                    score = vector_score
                else:
                    score = raw_score / 100.0 if raw_score > 1 else raw_score
            else:
                item_id, title, content, score = '', '', '', 0

            if content.startswith('【') and '】' in content:
                content = content.split('】', 1)[1].lstrip('\n')

            score_percent = min(score * 100, 99)

            if score_percent >= 80:
                flames = 3
            elif score_percent >= 50:
                flames = 2
            elif score_percent >= 20:
                flames = 1
            else:
                flames = 0

            flame_str = "🔥" * flames + "〇" * (3 - flames)
            score_display = f"{flame_str} {score_percent:.2f}%"
            score_item = QTableWidgetItem(score_display)
            score_item.setTextAlignment(Qt.AlignCenter)
            self.items_table.setItem(row, 0, score_item)

            title_item = QTableWidgetItem(title)
            title_item.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)

            content_preview = content if content else ""
            content_item = QTableWidgetItem(content_preview)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)

            title_item.setData(Qt.UserRole, item_id)
            title_item.setData(Qt.UserRole + 1, title)

            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

            self.items_table.item(row, 0).setData(Qt.UserRole, {
                'item_id': item_id,
                'title': title,
                'content': content,
                'score': score
            })

        self.items_table.setHorizontalHeaderLabels(["匹配度", "标题", "内容预览"])
        self.lbl_file_count.setText(f"📊 向量搜索: 找到 {len(filtered_results)} 条相关结果")
        self.items_table.resizeRowsToContents()

    def _perform_ai_search(self, query, selected_files=None):
        """执行AI智能搜索 - 两步：1.RAG向量粗筛 2.AI语义精筛"""
        try:
            # 获取选中文件
            selected_files = self._get_selected_files()
            
            # 获取所有知识库条目
            all_items = self.db.get_all_knowledge_items()
            if not all_items:
                QMessageBox.information(self, "提示", "知识库为空")
                return

            # 过滤到选中的文件（没选则搜索全部）
            if selected_files:
                all_items = [item for item in all_items if len(item) >= 3 and item[2] in selected_files]
            
            if not all_items:
                QMessageBox.information(self, "提示", "选中文件中没有知识库内容")
                return

            # 提取所有标题
            titles = []
            for item in all_items:
                if len(item) >= 5:
                    item_id = item[0]
                    file_name = item[2] if len(item) > 2 else ""
                    title = item[3] if len(item) > 3 else ""
                    content = item[4] if len(item) > 4 else ""
                    if title.strip():
                        titles.append({
                            "item_id": item_id,
                            "file_name": file_name,
                            "title": title,
                            "content": content
                        })

            if not titles:
                QMessageBox.information(self, "提示", "没有找到可搜索的标题")
                self._hide_search_loading()
                return

            # 显示搜索加载动画
            self.btn_ai_search.setEnabled(False)
            self.btn_ai_search.setText("🤖 AI搜索中...")
            self._show_search_loading("🤖 AI搜索中...")

            # 直接使用所有标题，不做向量搜索筛选

            # 使用AI对所有标题进行语义排序
            self.btn_ai_search.setText("🤖 AI分析中...")
            self._show_search_loading("🤖 AI分析中...")

            ai_results = self._ai_semantic_search(query, titles)

            if not ai_results:
                QMessageBox.information(self, "提示", "AI未能找到相关结果，请尝试其他关键词")
                self.btn_ai_search.setEnabled(True)
                self.btn_ai_search.setText("🤖 AI搜索")
                self._hide_progress()
                self._hide_search_loading()
                return

            # 显示 AI 搜索结果
            self._is_ai_search_mode = True
            self._display_ai_search_results(ai_results)

        except Exception as e:
            QMessageBox.critical(self, "❌ AI搜索失败", f"搜索过程中出错：\n{str(e)}")
        finally:
            self.btn_ai_search.setEnabled(True)
            self.btn_ai_search.setText("🤖 AI搜索")
            self._hide_progress()
            self._hide_search_loading()

    def _get_search_candidates(self, query, items, top_k=20, selected_files=None):
        """第一轮：使用本地搜索获取候选集（支持分词匹配）"""
        query_lower = query.lower().strip()

        # 过滤到选中的文件
        if selected_files:
            items = [item for item in items if len(item) >= 3 and item[2] in selected_files]

        # 将查询拆分为词组（支持2-4个字的词组）
        query_words = []
        # 添加完整查询
        query_words.append(query_lower)
        # 拆分为单个词（2-4字组合）
        for length in range(4, 1, -1):  # 4,3,2
            for i in range(len(query_lower) - length + 1):
                word = query_lower[i:i+length]
                if len(word) >= 2:
                    query_words.append(word)

        # 去重
        query_words = list(set(query_words))

        results = []
        seen_ids = set()

        for item in items:
            if len(item) >= 5:
                item_id = item[0]
                if item_id in seen_ids:
                    continue

                title = item[3] if len(item) > 3 else ""
                content = item[4] if len(item) > 4 else ""
                title_lower = title.lower()
                content_lower = content.lower()

                best_score = 0
                match_reason = ""

                # 检查所有词组
                for word in query_words:
                    # 完整查询匹配（最高分）
                    if word == query_lower:
                        if query_lower in title_lower:
                            best_score = max(best_score, 100)
                            match_reason = "完整标题匹配"
                        elif query_lower in content_lower:
                            best_score = max(best_score, 90)
                            match_reason = "完整内容匹配"
                    # 词组匹配
                    else:
                        if word in title_lower:
                            # 词越长分数越高
                            score = min(70 + len(word) * 5, 85)
                            if score > best_score:
                                best_score = score
                                match_reason = f"词组匹配:{word}"
                        elif word in content_lower:
                            score = min(50 + len(word) * 5, 65)
                            if score > best_score:
                                best_score = score
                                match_reason = f"内容词组:{word}"

                # 字符级匹配（保底）
                if best_score == 0:
                    query_chars = list(query_lower.replace(" ", ""))
                    matched_chars = sum(1 for c in query_chars if c in title_lower or c in content_lower)
                    if matched_chars >= len(query_chars) * 0.5:  # 至少50%字符匹配
                        best_score = 30
                        match_reason = "字符匹配"

                if best_score > 0:
                    seen_ids.add(item_id)
                    results.append({
                        "item_id": item_id,
                        "title": title,
                        "content": content,
                        "file_name": item[2] if len(item) > 2 else "",
                        "hybrid_score": best_score,
                        "match_type": match_reason
                    })

        # 按分数排序，取前 top_k 个
        results = sorted(results, key=lambda x: x.get("hybrid_score", 0), reverse=True)
        
        # 调试信息：检查候选集中是否有重复的标题+内容组合
        title_content_map = {}
        for r in results:
            key = f"{r['title']}|||{r['content'][:100]}"
            if key not in title_content_map:
                title_content_map[key] = []
            title_content_map[key].append(r['item_id'])
        
        duplicate_keys = {k: v for k, v in title_content_map.items() if len(v) > 1}
        if duplicate_keys:
            for key, ids in duplicate_keys.items():
                title = key.split('|||')[0]
                print(f"  标题：{title}, 重复的 item_id: {ids}")
        
        return results[:top_k]

    def _ai_semantic_search(self, query, titles):
        """使用AI对所有标题进行语义匹配打分"""
        import requests
        import json
        import re

        api_key = self.db.get_setting("ai_api_key", "")
        if not api_key:
            QMessageBox.warning(self, "⚠️ 未配置API", "请先配置AI API Key")
            return []

        # 构建标题列表（一次性发送，不分批）
        title_list = []
        for i, t in enumerate(titles):
            title_list.append(f"【{i+1}】{t['title']}")

        titles_str = "\n".join(title_list)

        # 重写AI提示词 - 锐评风格，最多返回10条
        prompt = f"""你是一个毒舌搜索匹配专家，专门给搜索结果写锐评。

用户搜索关键词："{query}"

标题列表：
{titles_str}

【你的任务】
对每个标题锐评！解释清楚这个标题为什么能匹配到用户的搜索词。

【锐评要求】
1. 说人话！不要复读标题，要解释背后的匹配逻辑
2. 口语化、接地气、一针见血
3. 比如搜索"裂开"时：
   - 标题"情绪崩溃怎么办" -> 锐评："用户就是这意思，裂开就是崩溃"
   - 标题"简单粗暴辨真伪" -> 锐评："这跟裂开有啥关系？真伪和情绪是两码事"
4. 最多返回10条最相关的，多了不要

【输出格式】
每行一个：编号|锐评内容（5-15字）

按匹配度从高到低排序，只输出真正相关的。"""

        try:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }

            # 判断API类型
            if "sk-" in api_key or api_key.startswith("deepseek-"):
                url = "https://api.deepseek.com/v1/chat/completions"
                model = "deepseek-chat"
            else:
                url = "https://api.openai.com/v1/chat/completions"
                model = "gpt-3.5-turbo"

            data = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 800,
                "temperature": 0.3
            }

            response = requests.post(url, headers=headers, json=data, timeout=60)

            if response.status_code == 200:
                result = response.json()
                ai_response = result["choices"][0]["message"]["content"].strip()

                # 解析AI响应（不分批）
                all_results = self._parse_ai_scoring(ai_response, titles)
            else:
                return []

        except Exception as e:
            return []

        # 按分数从高到低排序
        all_results.sort(key=lambda x: x.get("hybrid_score", 0), reverse=True)

        # 去重
        final_results = []
        seen_contents = set()
        for r in all_results:
            fingerprint = f"{r.get('title', '')}|||{r.get('content', '')[:200]}"
            if fingerprint not in seen_contents:
                seen_contents.add(fingerprint)
                final_results.append(r)

        return final_results

    def _parse_ai_scoring(self, ai_response, titles):
        """解析AI的打分结果 - 格式：编号|锐评，最多10条"""
        import re

        results = []
        lines = ai_response.split("\n")

        for line in lines:
            if len(results) >= 10:
                break
            line = line.strip()
            if not line:
                continue

            match = re.match(r'^(\d+)\|(.{5,15})$', line)
            if not match:
                match = re.match(r'^(\d+)[:：](.{5,15})$', line)

            if match:
                idx = int(match.group(1)) - 1
                comment = match.group(2).strip()

                if idx < 0 or idx >= len(titles):
                    continue

                position_score = 100 - len(results) * 3
                score = max(position_score, 60)

                item = titles[idx]
                results.append({
                    "rank": len(results) + 1,
                    "item_id": item["item_id"],
                    "title": item["title"],
                    "content": item["content"],
                    "file_name": item["file_name"],
                    "hybrid_score": score,
                    "vector_score": 0,
                    "bm25_score": 0,
                    "match_type": comment
                })

        return results

    def _score_to_comment(self, score):
        """将分数转换为通俗评价"""
        if score >= 90:
            return "这个最像！"
        elif score >= 70:
            return "挺像的"
        elif score >= 50:
            return "有点那意思"
        elif score >= 30:
            return "不太像"
        else:
            return "不相关"

    def _ai_rank_results(self, query, candidates):
        """第二轮：使用 AI 对候选结果进行语义排序"""
        import requests
        import json

        api_key = self.db.get_setting("ai_api_key", "")

        # 构建候选标题列表（只包含标题，不包含内容，减少 token）
        candidate_texts = []
        for i, c in enumerate(candidates):
            candidate_texts.append(f"{i+1}. {c['title']}")

        candidates_str = "\n".join(candidate_texts)

        # 使用与_ai_semantic_search相同的锐评风格提示词
        prompt = f"""你是一个毒舌搜索匹配专家，专门给搜索结果写锐评。

用户搜索关键词："{query}"

标题列表：
{candidates_str}

【你的任务】
对每个标题锐评！解释清楚这个标题为什么能匹配到用户的搜索词。

【锐评要求】
1. 说人话！不要复读标题，要解释背后的匹配逻辑
2. 口语化、接地气、一针见血
3. 最多返回10条最相关的，多了不要

【输出格式】
每行一个：编号|锐评内容（5-15字）

按匹配度从高到低排序，只输出真正相关的。"""

        try:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }

            # 判断API类型
            if "sk-" in api_key or api_key.startswith("deepseek-"):
                url = "https://api.deepseek.com/v1/chat/completions"
                model = "deepseek-chat"
            else:
                url = "https://api.openai.com/v1/chat/completions"
                model = "gpt-3.5-turbo"

            data = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 800,
                "temperature": 0.3
            }

            response = requests.post(url, headers=headers, json=data, timeout=15)

            if response.status_code == 200:
                result = response.json()
                ai_response = result["choices"][0]["message"]["content"].strip()
                
                # 打印 AI 返回的原始内容（调试用）

                # 解析 AI 返回的编号
                ranked_results = []
                seen_ai_ids = set()  # 防止AI返回重复编号
                try:
                    # 提取数字（更精确的正则表达式，匹配独立的数字）
                    import re
                    # 使用更精确的模式，匹配逗号分隔的数字或单独的数字
                    numbers = re.findall(r'\b\d+\b', ai_response)
                    
                    # 先去重数字列表（防止 AI 返回重复数字如 "1, 2, 1, 3"）
                    seen_numbers = set()
                    unique_numbers = []
                    for num in numbers:
                        if num not in seen_numbers:
                            seen_numbers.add(num)
                            unique_numbers.append(num)
                    
                    for num_str in unique_numbers:
                        idx = int(num_str) - 1  # 转换为 0-based 索引
                        # 严格检查索引范围
                        if 0 <= idx < len(candidates):
                            candidate = candidates[idx]
                            # 双重检查：确保 item_id 未出现过
                            if candidate["item_id"] in seen_ai_ids:
                                print(f"跳过重复 item_id: {candidate['item_id']}")
                                continue
                            seen_ai_ids.add(candidate["item_id"])
                            ranked_results.append({
                                "rank": len(ranked_results) + 1,
                                "item_id": candidate["item_id"],
                                "title": candidate["title"],
                                "content": candidate["content"],
                                "file_name": candidate["file_name"],
                                "hybrid_score": 95 - len(ranked_results) * 5,  # AI 排序分数递减
                                "vector_score": 0,
                                "bm25_score": 0,
                                "match_type": "AI 语义匹配"
                            })
                        else:
                            # 索引超出范围，跳过并记录
                            print(f"跳过无效索引：{idx + 1} (候选数量：{len(candidates)})")
                except Exception as e:
                    print(f"解析AI响应失败: {e}")

                # 如果 AI 没有返回有效结果，返回原始候选
                if not ranked_results:
                    for c in candidates[:10]:
                        ranked_results.append({
                            "rank": len(ranked_results) + 1,
                            "item_id": c["item_id"],
                            "title": c["title"],
                            "content": c["content"],
                            "file_name": c["file_name"],
                            "hybrid_score": c.get("hybrid_score", 50),
                            "vector_score": 0,
                            "bm25_score": 0,
                            "match_type": c.get("match_type", "候选匹配")
                        })

                # 最终去重检查：只在内容完全相同时才去重
                final_results = []
                final_seen_ids = set()
                final_seen_contents = set()  # 基于内容去重
                
                for r in ranked_results:
                    item_id = r["item_id"]
                    # 创建内容指纹（标题 + 内容前 200 字）
                    content_fingerprint = f"{r['title']}|||{r['content'][:200]}"
                    
                    # 只在内容完全相同时才去重
                    if content_fingerprint in final_seen_contents:
                        print(f"最终去重：移除内容完全重复的记录 (item_id={r['item_id']}, 标题={r['title']})")
                        continue
                    
                    # item_id 重复但内容不同，保留（可能是数据库问题）
                    if item_id in final_seen_ids:
                        print(f"警告：item_id 重复但内容不同，保留 (item_id={item_id}, 标题={r['title']})")
                    
                    final_seen_ids.add(item_id)
                    final_seen_contents.add(content_fingerprint)
                    final_results.append(r)
                
                return final_results
            else:
                # API调用失败，返回原始候选
                return candidates[:10]

        except Exception as e:
            print(f"AI排序失败: {e}")
            # 出错时返回原始候选
            return candidates[:10]

    def _display_ai_search_results(self, results):
        """显示 AI 搜索结果"""
        import random

        filtered_results = []
        for r in results:
            title = r.get('title', '')
            content = r.get('content', '')
            if title == "__空文件__" or title == "_空文件_":
                continue
            if not content or not content.strip():
                continue
            filtered_results.append(r)
        
        # 去重：只在内容完全相同时才去重
        seen_contents = set()  # 基于内容去重
        unique_results = []

        for r in filtered_results:
            item_id = r.get("item_id")
            # 创建内容指纹（标题 + 内容前 200 字）
            content_fingerprint = f"{r.get('title', '')}|||{r.get('content', '')[:200]}"

            # 只在内容完全相同时才去重
            if content_fingerprint in seen_contents:
                continue

            seen_contents.add(content_fingerprint)
            unique_results.append(r)

        # 打印调试信息
        if len(unique_results) < len(filtered_results):
            pass

        self._is_search_mode = True
        self._search_results = unique_results

        # 清除表格
        self.items_table.clearSpans()
        self.items_table.setRowCount(len(unique_results))

        # 设置列1（匹配列）固定宽度，允许换行
        self.items_table.setColumnWidth(0, 150)
        self.items_table.horizontalHeader().setSectionResizeMode(0, False)

        for row, r in enumerate(unique_results):
            score = r.get("hybrid_score", 0)
            match_type = r.get("match_type", "AI匹配")

            # 根据分数计算小火苗数量（0-3个）
            score_percent = min(score, 100)
            if score_percent >= 80:
                flames = 3
                color = "#e74c3c"
            elif score_percent >= 50:
                flames = 2
                color = "#f39c12"
            elif score_percent >= 20:
                flames = 1
                color = "#3498db"
            else:
                flames = 0
                color = "#95a5a6"

            flame_str = "🔥" * flames + "〇" * (3 - flames)
            display_text = f"{flame_str}\n{match_type}"

            match_item = QTableWidgetItem(display_text)
            match_item.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
            match_item.setForeground(QColor(color))
            match_item.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)
            self.items_table.setItem(row, 0, match_item)

            # 设置行高以适应换行文本
            self.items_table.setRowHeight(row, 45)

            # 列2: 标题
            title = r.get("title", "")
            title_item = QTableWidgetItem(title)
            title_item.setData(Qt.UserRole, r.get("item_id"))
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)

            # 列3: 内容预览
            content = r.get("content", "")
            content_item = QTableWidgetItem(content)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)

            item_id = r.get("item_id")
            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

        self.items_table.resizeRowsToContents()

    def _rerun_last_search(self, query):
        """重新执行上次的搜索"""
        selected_files = self._get_selected_files()
        if self._last_search_type == 'normal':
            self.perform_rag_search(query, selected_files=selected_files if selected_files else None)
        elif self._last_search_type == 'vector':
            self.on_vector_search_clicked()
        elif self._last_search_type == 'ai':
            self.on_ai_search_clicked()

    def on_search_button_clicked(self):
        """主动搜索按钮点击"""
        self._last_search_type = 'normal'
        query = self.search_input.text().strip()
        if query:
            # 显示搜索加载动画
            self._show_search_loading("🔍 搜索中...")

            # 执行搜索
            selected_files = self._get_selected_files()
            self.perform_rag_search(query, selected_files=selected_files if selected_files else None)

            # 隐藏搜索加载动画
            self._hide_search_loading()
        else:
            QMessageBox.information(self, "提示", "请先输入关键词")
            self.search_input.setFocus()
    
    def perform_search(self, query, selected_files=None):
        """执行智能搜索 - 基于文本匹配的快速排序"""
        try:
            if not query:
                self._is_search_mode = False
                self._search_results = []
                self.load_data()
                return
            
            # 设置搜索模式标志
            self._is_search_mode = True
            
            all_items = self.db.get_all_knowledge_items()
            if not all_items:
                self.load_data()
                return
            
            # 过滤到选中的文件（没选则搜索全部）
            if selected_files:
                all_items = [item for item in all_items if len(item) >= 3 and item[2] in selected_files]
            
            if not all_items:
                QMessageBox.information(self, "提示", "选中文件中没有知识库内容")
                self._is_search_mode = False
                return
            
            query_lower = query.lower()
            
            # 计算每个知识点的相关性分数
            scored_items = []
            
            for item in all_items:
                item_id, file_path, file_name, title, content, is_active, is_system = item
                title_lower = title.lower()
                content_lower = content.lower()
                
                # 基础分数
                relevance_score = 0.0
                match_details = []
                
                # 1. 标题精确匹配
                if query_lower == title_lower:
                    relevance_score += 100.0
                    match_details.append("标题完全匹配")
                # 2. 标题包含查询（子串匹配）
                elif query_lower in title_lower:
                    relevance_score += 80.0
                    match_details.append("标题包含关键词")
                # 3. 标题分词包含查询（词匹配）
                else:
                    title_words = title_lower.split()
                    for word in title_words:
                        if query_lower in word or word in query_lower:
                            relevance_score += 40.0
                            match_details.append("标题分词匹配")
                            break
                
                # 4. 内容包含查询
                if query_lower in content_lower:
                    relevance_score += 60.0
                    match_details.append("内容包含关键词")
                # 5. 内容分词匹配
                else:
                    content_words = content_lower.split()
                    for word in content_words:
                        if query_lower in word or word in query_lower:
                            relevance_score += 20.0
                            match_details.append("内容分词匹配")
                            break
                
                # 只保留有相关性的结果
                if relevance_score > 0:
                    scored_items.append((relevance_score, match_details, item))
            
            # 按相关性分数排序（从高到低）
            scored_items.sort(key=lambda x: x[0], reverse=True)
            
            # 只取前30个最相关的结果
            top_items = scored_items[:30]
            
            if top_items:
                # 提取item并添加相关性信息
                matched_items = []
                for score, details, item in top_items:
                    # 将相关性分数存入item（用于显示）
                    item_with_score = item + (score, details)
                    matched_items.append(item_with_score)
                
                self._update_display_with_search_results_scored(matched_items)
            else:
                # 无匹配结果，显示提示
                self._show_no_results_message(query)
            
        except Exception as e:
            # 出错时显示所有内容
            self.load_data()
    
    def _get_cached_query_embedding(self, query):
        """获取查询的embedding（带缓存）"""
        if not hasattr(self, '_query_embedding_cache'):
            self._query_embedding_cache = {}
        
        if query not in self._query_embedding_cache:
            if hasattr(self.db, 'rag_model') and self.db.rag_model:
                self._query_embedding_cache[query] = self.db.get_embedding(query)
        
        return self._query_embedding_cache.get(query)
    
    def _show_no_results_message(self, query):
        """显示无结果提示"""
        self._is_search_mode = True
        self.items_table.clearSpans()
        self.items_table.setRowCount(1)
        no_result_item = QTableWidgetItem("未找到匹配结果")
        no_result_item.setTextAlignment(Qt.AlignCenter)
        font = no_result_item.font()
        font.setPointSize(12)
        no_result_item.setFont(font)
        no_result_item.setForeground(QColor("#7f8c8d"))
        self.items_table.setItem(0, 0, no_result_item)

        suggest_item = QTableWidgetItem(f'没有找到与"{query}"相关的内容\n建议：\n1. 检查关键词拼写\n2. 尝试使用更简短的关键词\n3. 使用相关词汇搜索')
        suggest_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.items_table.setItem(0, 1, suggest_item)
        self.items_table.setItem(0, 2, QTableWidgetItem(""))
        self.items_table.setSpan(0, 0, 1, 3)
        self._hide_search_loading()
    
    def _cosine_similarity(self, a, b):
        """计算余弦相似度"""
        import numpy as np
        a = np.array(a)
        b = np.array(b)
        return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
    
    def _text_search(self, all_items, query):
        """文本模糊搜索（降级方案）"""
        query_lower = query.lower()
        matched_items = []
        for item in all_items:
            item_id, file_path, file_name, title, content, is_active, is_system = item
            # 检查标题和内容是否包含查询词
            if query_lower in title.lower() or query_lower in content.lower():
                matched_items.append(item)
        return matched_items
    
    def _update_display_with_search_results(self, matched_items):
        """根据搜索结果更新显示"""
        # 获取匹配的文件名
        matched_files = set()
        for item in matched_items:
            file_name = item[2]  # file_name 在第3个位置
            matched_files.add(file_name)
        
        # 更新文件列表 - 只显示包含匹配知识点的文件
        self.files_list.clear()
        local_files = []
        if os.path.exists(self.kb_folder):
            for f in os.listdir(self.kb_folder):
                if f.endswith('.txt'):
                    local_files.append(f)
        
        # 获取系统文件标记
        db_files = self.db.get_unique_files()
        db_file_system_map = {}
        for file_path, file_name, is_system in db_files:
            db_file_system_map[file_name] = is_system
        
        # 只显示匹配的文件
        for file_name in sorted(local_files):
            if file_name in matched_files:
                is_system = db_file_system_map.get(file_name, 0)
                self.files_list.addItem(f"📦 {file_name} (系统)" if is_system else f"📁 {file_name}")
        
        # 更新知识点表格 - 显示所有匹配的知识点
        self.items_table.setRowCount(len(matched_items))
        for row, item_data in enumerate(matched_items):
            item_id, file_path, file_name, title, content, is_active, is_system = item_data
            title_display = f"【系统】{title}" if is_system else title
            title_item = QTableWidgetItem(title_display)
            title_item.setData(Qt.UserRole, item_id)
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)
            content_preview = content if content else ""
            content_item = QTableWidgetItem(content_preview)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)
            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

        self.items_table.resizeRowsToContents()

    def _create_action_buttons(self, item_id, title):
        """创建操作按钮组件"""
        btn_widget = QWidget()
        btn_layout = QHBoxLayout(btn_widget)
        btn_layout.setContentsMargins(2, 2, 2, 2)
        btn_layout.setSpacing(2)

        edit_btn = QPushButton("✏️")
        edit_btn.setStyleSheet("background-color: #3498db; color: black; padding: 2px 6px; font-size: 10px; border-radius: 3px;")
        edit_btn.setToolTip("编辑内容")
        edit_btn.clicked.connect(lambda checked, iid=item_id, t=title, fp=None: self._edit_item_by_id(iid, t, fp))
        btn_layout.addWidget(edit_btn)

        delete_btn = QPushButton("🗑️")
        delete_btn.setStyleSheet("background-color: #e74c3c; color: black; padding: 2px 6px; font-size: 10px; border-radius: 3px;")
        delete_btn.setToolTip("删除")
        delete_btn.clicked.connect(lambda checked, iid=item_id, t=title: self._quick_delete_item(iid, t))
        btn_layout.addWidget(delete_btn)

        return btn_widget

    def _edit_item_by_id(self, item_id, title, file_path):
        """根据ID编辑知识点"""
        full_content = None
        if file_path is None:
            for item in self.db.get_all_knowledge_items():
                if item[0] == item_id:
                    full_content, file_path, title = item[4], item[1], item[3]
                    break
        else:
            for item in self.db.get_all_knowledge_items():
                if item[0] == item_id:
                    full_content = item[4]
                    break
        if full_content is None:
            QMessageBox.warning(self, "⚠️ 错误", "未找到知识点内容")
            return
        self._open_edit_dialog(item_id, title, full_content, file_path)

    def _update_display_with_search_results_scored(self, matched_items):
        """根据搜索结果更新显示 - 带相关性评分"""
        # 获取匹配的文件名
        matched_files = set()
        for item in matched_items:
            file_name = item[2]
            matched_files.add(file_name)
        
        # 更新文件列表 - 显示所有文件，高亮匹配的文件
        self.files_list.clear()
        local_files = []
        if os.path.exists(self.kb_folder):
            for f in os.listdir(self.kb_folder):
                if f.endswith('.txt'):
                    local_files.append(f)
        
        db_files = self.db.get_unique_files()
        db_file_system_map = {}
        for file_path, file_name, is_system in db_files:
            db_file_system_map[file_name] = is_system
        
        for file_name in sorted(local_files):
            is_system = db_file_system_map.get(file_name, 0)
            item_text = f"📦 {file_name} (系统)" if is_system else f"📁 {file_name}"
            self.files_list.addItem(item_text)
            # 如果该文件有匹配结果，高亮显示
            if file_name in matched_files:
                # 找到该文件对应的列表项并高亮
                pass  # 可以添加高亮逻辑
        
        # 如果有匹配的文件，默认选中第一个匹配的文件
        if matched_files:
            first_matched = sorted(matched_files)[0]
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                if first_matched in item.text():
                    self.files_list.setCurrentRow(i)
                    break
        
        # 更新知识点表格 - 搜索模式下使用图标显示相关度
        self.items_table.setRowCount(len(matched_items))
        for row, item_data in enumerate(matched_items):
            if len(item_data) >= 9:
                item_id, file_path, file_name, title, content, is_active, is_system, score, details = item_data
                has_score = True
            else:
                item_id, file_path, file_name, title, content, is_active, is_system = item_data
                score = 0
                details = []
                has_score = False
            
            # 标题列 - 始终显示原始标题
            title_display = f"【系统】{title}" if is_system else title

            title_item = QTableWidgetItem(title_display)
            title_item.setData(Qt.UserRole, item_id)
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)

            if has_score and self._is_search_mode:
                if score >= 80:
                    icon = self.style().standardIcon(QStyle.SP_DialogApplyButton)
                    color = "#e74c3c"
                    tooltip = "高度相关 ⭐⭐⭐"
                elif score >= 50:
                    icon = self.style().standardIcon(QStyle.SP_MessageBoxInformation)
                    color = "#f39c12"
                    tooltip = "中度相关 ⭐⭐"
                else:
                    icon = self.style().standardIcon(QStyle.SP_FileIcon)
                    color = "#27ae60"
                    tooltip = "低度相关 ⭐"

                title_item.setIcon(icon)
                title_item.setForeground(QColor(color))

            self.items_table.setItem(row, 1, title_item)

            content_preview = content if content else ""
            if has_score and details and self._is_search_mode:
                detail_text = " | ".join(details[:2])
                content_display = f"[{detail_text}]\n{content_preview}"
            else:
                content_display = content_preview

            content_item = QTableWidgetItem(content_display)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)
            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

        self.items_table.resizeRowsToContents()

    def reset_search(self):
        """重置搜索 - 快速恢复到默认状态（优化版，不触发文件同步）"""
        # 清空搜索框
        self.search_input.clear()
        # 清除搜索模式标志
        self._is_search_mode = False
        self._search_results = []
        # 清除表格单元格合并
        self.items_table.clearSpans()
        # 快速恢复显示：只刷新当前选中文件的知识点，不触发完整同步
        self._quick_refresh_display()
        # 将焦点设置回搜索框
        self.search_input.setFocus()

    def _reenable_sync(self):
        """重新启用文件同步"""
        self._sync_enabled = True

    def _quick_refresh_display(self):
        """快速刷新显示 - 不触发文件同步，直接显示当前选中文件的知识点"""
        # 清除表格
        self.items_table.setRowCount(0)
        self.items_table.clearSpans()

        # 获取当前选中的文件
        current_item = self.files_list.currentItem()
        if not current_item:
            # 如果没有选中文件，但有文件列表，选中第一个
            if self.files_list.count() > 0:
                self.files_list.setCurrentRow(0)
                current_item = self.files_list.currentItem()
            else:
                return

        if current_item:
            # 直接显示当前文件的知识点（不触发同步）
            self._display_file_items_quick(current_item)

    def _display_file_items_quick(self, file_item):
        """快速显示文件知识点 - 直接从数据库读取，不同步文件"""
        display_name = file_item.text()
        if "(系统)" in display_name:
            file_name = display_name.replace("(系统)", "").strip().replace("📦", "").replace("📁", "").strip()
        elif display_name.startswith("📦 ") or display_name.startswith("📁 "):
            file_name = display_name.split(" ", 1)[1]
        else:
            file_name = display_name

        # 直接从数据库获取该文件的知识点（不触发文件同步）
        items = self.db.get_all_knowledge_items()
        file_items = [x for x in items if x[2] == file_name and x[3] != "__空文件__"]

        # 去重：基于标题+内容
        seen_content = set()
        unique_items = []
        for item in file_items:
            content_key = f"{item[3]}|{item[4]}"  # title|content
            if content_key not in seen_content:
                seen_content.add(content_key)
                unique_items.append(item)

        # 设置表格行数
        self.items_table.setRowCount(len(unique_items))

        for row, item_data in enumerate(unique_items):
            item_id, file_path, file_name, title, content, is_active, is_system = item_data

            # 列1: 匹配（显示"-"表示非搜索模式）
            match_item = QTableWidgetItem("-")
            match_item.setForeground(QColor("#95a5a6"))
            match_item.setTextAlignment(Qt.AlignCenter)
            self.items_table.setItem(row, 0, match_item)

            # 列2: 标题
            title_display = f"【系统】{title}" if is_system else title
            title_item = QTableWidgetItem(title_display)
            title_item.setData(Qt.UserRole, item_id)
            title_item.setData(Qt.UserRole + 1, title)
            title_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 1, title_item)

            # 列3: 内容预览
            content_preview = content if content else ""
            content_item = QTableWidgetItem(content_preview)
            content_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self.items_table.setItem(row, 2, content_item)
            btn_widget = self._create_action_buttons(item_id, title)
            self.items_table.setCellWidget(row, 3, btn_widget)

        self.items_table.resizeRowsToContents()

    def on_cell_clicked(self, row, col):
        """单击单元格复制内容"""
        if col not in [1, 2]:
            return

        item = self.items_table.item(row, col)
        if not item:
            return

        clipboard = QApplication.clipboard()
        clipboard.setText(item.text())
        self.show_copied_toast()

    def _show_search_loading(self, message="🔄 搜索中..."):
        """显示搜索加载动画"""
        self.search_loading_label.setText(message)
        table_rect = self.items_table.geometry()
        x = table_rect.x() + table_rect.width() // 2 - 50
        y = table_rect.y() + table_rect.height() // 2 - 20
        self.search_loading_label.move(self.items_table.mapToGlobal(QPoint(x, y)))
        self.search_loading_label.show()
        self.search_loading_label.raise_()
        QApplication.processEvents()

    def _hide_search_loading(self):
        """隐藏搜索加载动画"""
        self.search_loading_label.hide()

    def _show_toast(self, message):
        """显示渐隐气泡提示"""
        self.copied_label.setText(message)
        table_rect = self.items_table.geometry()
        x = table_rect.x() + table_rect.width() // 2 - 40
        y = table_rect.y() + table_rect.height() - 50
        self.copied_label.move(self.items_table.mapToGlobal(QPoint(x, y)))
        self.copied_label.show()
        self.copied_label.setWindowOpacity(0.9)
        if hasattr(self, 'copied_fade_timer'):
            self.copied_fade_timer.stop()
        self.copied_fade_timer = QTimer()
        self.copied_fade_timer.timeout.connect(lambda: self.fade_out_toast(0.1))
        self.copied_fade_timer.start(800)

    def show_copied_toast(self):
        """显示已复制提示"""
        self.copied_label.setText("已复制 ✓")
        table_rect = self.items_table.geometry()
        x = table_rect.x() + table_rect.width() // 2 - 40
        y = table_rect.y() + table_rect.height() - 50
        self.copied_label.move(self.items_table.mapToGlobal(QPoint(x, y)))
        self.copied_label.show()
        self.copied_label.setWindowOpacity(0.9)

        self.copied_fade_timer = QTimer()
        self.copied_fade_timer.timeout.connect(lambda: self.fade_out_toast(0.15))
        self.copied_fade_timer.start(500)

    def fade_out_toast(self, step):
        """渐隐提示"""
        current_opacity = self.copied_label.windowOpacity()
        new_opacity = current_opacity - step
        if new_opacity <= 0:
            self.copied_label.hide()
            self.copied_label.setWindowOpacity(0.6)
            if hasattr(self, 'copied_fade_timer'):
                self.copied_fade_timer.stop()
        else:
            self.copied_label.setWindowOpacity(new_opacity)
            QTimer.singleShot(30, lambda: self.fade_out_toast(step))

    def _toggle_debug_mode(self, state):
        """切换调试模式"""
        self._debug_mode = (state == Qt.Checked)

    def _toggle_rerank(self, state):
        """切换重排序"""
        self._rerank_enabled = (state == Qt.Checked)

    def _update_rerank_status(self):
        """更新重排序模型状态"""
        try:
            if hasattr(self, 'rag_adapter') and self.rag_adapter and hasattr(self.rag_adapter, 'engine') and self.rag_adapter.engine:
                if hasattr(self.rag_adapter.engine, 'reranker'):
                    reranker = self.rag_adapter.engine.reranker
                    if reranker and reranker.is_ready():
                        self._rerank_status = "已启用"
                        self.rerank_status_label.setText("⚙️ 重排: 已启用")
                        self.rerank_status_label.setStyleSheet("font-size: 10px; color: #27ae60;")
                    else:
                        self._rerank_status = "未加载"
                        self.rerank_status_label.setText("⚙️ 重排: 未加载")
                        self.rerank_status_label.setStyleSheet("font-size: 10px; color: #95a5a6;")
                else:
                    self._rerank_status = "未配置"
                    self.rerank_status_label.setText("⚙️ 重排: 未配置")
                    self.rerank_status_label.setStyleSheet("font-size: 10px; color: #e74c3c;")
            else:
                self._rerank_status = "未初始化"
                self.rerank_status_label.setText("⚙️ 重排: 未初始化")
                self.rerank_status_label.setStyleSheet("font-size: 10px; color: #95a5a6;")
        except Exception as e:
            self._rerank_status = f"错误"
            self.rerank_status_label.setText("⚙️ 重排: 错误")
            self.rerank_status_label.setStyleSheet("font-size: 10px; color: #e74c3c;")

    def _check_index_status(self):
        """检查索引状态并更新显示"""
        try:
            total = len(self.db.get_all_knowledge_items())
            self._total_count = total

            indexed = 0
            if hasattr(self, 'rag_adapter') and self.rag_adapter and hasattr(self.rag_adapter, 'engine') and self.rag_adapter.engine:
                if hasattr(self.rag_adapter.engine, 'vector_store'):
                    vector_store = self.rag_adapter.engine.vector_store
                    if vector_store:
                        try:
                            indexed = vector_store.get_total_count()
                        except Exception as e:
                            pass

            self._indexed_count = indexed
            self.index_status_label.setText(f"📊 已索引: {indexed}/{total}")

            if indexed != total and total > 0:
                self.index_status_label.setStyleSheet("font-size: 10px; color: #e74c3c;")
            else:
                self.index_status_label.setStyleSheet("font-size: 10px; color: #27ae60;")

            return indexed, total
        except Exception as e:
            return -1, -1

    def _show_all_knowledge_items(self):
        """显示所有知识点窗口"""
        dialog = QDialog(self)
        dialog.setWindowTitle("📚 所有知识点")
        dialog.resize(900, 600)

        layout = QVBoxLayout(dialog)

        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("搜索:"))
        filter_input = QLineEdit()
        filter_input.setPlaceholderText("输入标题关键词过滤...")
        search_layout.addWidget(filter_input)
        layout.addLayout(search_layout)

        table = QTableWidget()
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(["ID", "标题", "内容预览", "所属文件"])
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(table)

        all_items = self.db.get_all_knowledge_items()

        def populate_table(filter_text=""):
            table.setRowCount(0)
            row = 0
            for item in all_items:
                if len(item) >= 5:
                    item_id, file_path, file_name, title, content = item[0], item[1], item[2], item[3], item[4]
                    if filter_text and filter_text.lower() not in title.lower():
                        continue

                    table.insertRow(row)
                    table.setItem(row, 0, QTableWidgetItem(str(item_id)))
                    table.item(row, 0).setTextAlignment(Qt.AlignCenter)

                    title_item = QTableWidgetItem(title)
                    title_item.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
                    table.setItem(row, 1, title_item)

                    content_preview = content[:50] + "..." if len(content) > 50 else content
                    table.setItem(row, 2, QTableWidgetItem(content_preview))

                    table.setItem(row, 3, QTableWidgetItem(file_name))
                    row += 1

        filter_input.textChanged.connect(lambda t: populate_table(t))
        populate_table()

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.close)
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

        dialog.exec()

    def _show_rerank_test_dialog(self):
        """显示重排序测试对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle("🧪 测试重排序模型")
        dialog.resize(700, 500)

        layout = QVBoxLayout(dialog)

        layout.addWidget(QLabel("测试查询:"))
        query_input = QLineEdit()
        query_input.setText("生病")
        query_input.setStyleSheet("padding: 8px; font-size: 13px;")
        layout.addWidget(query_input)

        layout.addWidget(QLabel("候选文档 (每行一个):"))
        candidates_input = QTextEdit()
        candidates_input.setPlaceholderText("每行一个候选文档，格式：标题 | 内容")
        candidates_input.setText("毕业季 | 毕业季是学生们离开校园的季节\n汗流浃背 | 天气太热了，汗水湿透了衣服\n透心凉 | 这杯冰可乐喝下去透心凉\n医院走廊 | 医院走廊里坐满了等待就诊的病人\n急诊室 | 急诊室24小时值班救治急症患者")
        candidates_input.setStyleSheet("padding: 8px; font-size: 12px;")
        candidates_input.setMaximumHeight(120)
        layout.addWidget(candidates_input)

        result_text = QTextEdit()
        result_text.setReadOnly(True)
        result_text.setStyleSheet("background-color: #f8f9fa; padding: 10px; font-size: 12px; font-family: Consolas, monospace;")
        layout.addWidget(result_text)

        def run_test():
            result_text.clear()
            query = query_input.text().strip()
            if not query:
                result_text.setText("请输入查询词")
                return

            candidates = []
            for line in candidates_input.toPlainText().strip().split('\n'):
                if '|' in line:
                    parts = line.split('|', 1)
                    title = parts[0].strip()
                    content = parts[1].strip() if len(parts) > 1 else ""
                    candidates.append({"title": title, "content": f"【{title}】\n{content}"})

            result_text.append("=" * 60)
            result_text.append(f"查询: {query}")
            result_text.append(f"候选数量: {len(candidates)}")
            result_text.append("=" * 60)

            if not hasattr(self, 'rag_adapter') or not self.rag_adapter or not hasattr(self.rag_adapter, 'engine') or not self.rag_adapter.engine:
                result_text.append("\n❌ RAG引擎未初始化")
                return

            reranker = None
            if hasattr(self.rag_adapter.engine, 'reranker'):
                reranker = self.rag_adapter.engine.reranker

            result_text.append("\n【重排序前 (按混合分数)】")
            for i, c in enumerate(candidates):
                result_text.append(f"  {i+1}. {c['title']}")

            if reranker and reranker.is_ready():
                try:
                    import torch
                    pairs = [[query, f"{c['title']} {c['content']}"] for c in candidates]
                    with torch.no_grad():
                        inputs = reranker._tokenizer(pairs, padding=True, truncation=True, max_length=512, return_tensors="pt")
                        outputs = reranker._model(**inputs)
                        scores = outputs.logits.squeeze(-1).cpu().numpy()

                    for i, c in enumerate(candidates):
                        c['rerank_score'] = float(scores[i])

                    candidates.sort(key=lambda x: x.get('rerank_score', 0), reverse=True)

                    result_text.append("\n【重排序后 (按rerank分数)】")
                    for i, c in enumerate(candidates):
                        result_text.append(f"  {i+1}. {c['title']} (分数: {c.get('rerank_score', 0):.4f})")

                    result_text.append("\n✅ 重排序模型工作正常")
                except Exception as e:
                    result_text.append(f"\n❌ 重排序失败: {e}")
            else:
                result_text.append("\n⚠️ 重排序模型未就绪")

        test_btn = QPushButton("🧪 运行测试")
        test_btn.setStyleSheet("background-color: #3498db; color: black; padding: 10px 20px; font-size: 13px; border-radius: 5px;")
        test_btn.clicked.connect(run_test)

        btn_layout = QHBoxLayout()
        btn_layout.addWidget(test_btn)
        btn_layout.addStretch()
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.close)
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

        dialog.exec()

    def _print_debug_results(self, results, query, source=""):
        """打印调试信息到终端"""
        if not self._debug_mode:
            return
        print(f"\n[DEBUG] {'='*60}")
        for i, r in enumerate(results):
            title = r.get('title', 'N/A')
            hybrid = r.get('hybrid_score', 0)
            vector = r.get('vector_score', 0)
            rerank = r.get('rerank_score', 0)

    def update_resource_usage(self):
        """更新当前程序的资源使用情况"""
        try:
            cpu_percent = 0
            memory_info = "N/A"
            gpu_info = "N/A"
            
            try:
                # 获取当前进程
                current_process = psutil.Process()
                
                # 获取当前进程的 CPU 使用率
                cpu_percent = current_process.cpu_percent(interval=0.1)
                
                # 获取当前进程的内存使用（单位 MB）
                memory_info_mb = current_process.memory_info().rss / 1024 / 1024
                memory_info = f"{memory_info_mb:.1f}MB"
            except Exception as e:
                memory_info = f"错误: {str(e)[:20]}"
            
            try:
                import subprocess
                result = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used,memory.total', '--format=csv,noheader,nounits'], 
                                      capture_output=True, text=True, timeout=2)
                if result.returncode == 0:
                    gpu_data = result.stdout.strip().split(',')
                    if len(gpu_data) >= 3:
                        gpu_util = gpu_data[0].strip()
                        gpu_mem_used = int(float(gpu_data[1].strip()))
                        gpu_mem_total = int(float(gpu_data[2].strip()))
                        gpu_info = f"GPU:{gpu_util}%"
            except:
                gpu_info = "无GPU"
            
            self.resource_label.setText(f"📊 本进程 CPU:{cpu_percent}% | 内存:{memory_info} | {gpu_info}")
        except:
            self.resource_label.setText("📊 系统资源: 获取失败")

    def check_content_duplicates_advanced(self):
        """高级重复内容检测 - 支持高亮和跳转"""
        try:
            all_items = self.db.get_all_knowledge_items()
            if not all_items:
                QMessageBox.information(self, "检测结果", "知识库为空，无重复内容。")
                return
            
            # 收集重复项（标题+内容双重检测）
            exact_duplicates = []  # 完全重复
            title_duplicates = []  # 标题重复（内容不同）
            content_similars = []  # 内容相似
            
            # 使用字典进行高效查找
            title_map = {}
            content_map = {}
            
            for i, item in enumerate(all_items):
                item_id, file_path, file_name, title, content, is_active, is_system = item
                title_key = title.strip()
                content_key = content.strip()
                
                # 1. 检查完全重复（标题+内容都相同）
                full_key = (title_key, content_key)
                if full_key in content_map:
                    exact_duplicates.append({
                        'type': 'exact',
                        'item': item,
                        'duplicate_with': content_map[full_key],
                        'row': i
                    })
                else:
                    content_map[full_key] = item
                
                # 2. 检查标题重复
                if title_key in title_map:
                    title_duplicates.append({
                        'type': 'title',
                        'item': item,
                        'duplicate_with': title_map[title_key],
                        'row': i
                    })
                else:
                    title_map[title_key] = item
            
            if not exact_duplicates and not title_duplicates and not content_similars:
                QMessageBox.information(self, "检测结果", "未发现重复内容！")
                return
            
            # 显示高级检测报告
            self._show_advanced_duplicate_report(exact_duplicates, title_duplicates, content_similars)
            
        except Exception as e:
            QMessageBox.warning(self, "⚠️ 检测失败", f"重复检测失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _show_advanced_duplicate_report(self, exact_duplicates, title_duplicates, content_similars):
        """显示高级重复检测报告 - 支持高亮和跳转"""
        dialog = QDialog(self)
        dialog.setWindowTitle("🔍 高级重复内容检测报告")
        dialog.resize(900, 700)
        
        layout = QVBoxLayout(dialog)
        
        # 统计信息
        info_text = f"""
        <h3>📊 检测结果统计</h3>
        <table style='width:100%'>
        <tr><td style='color:#e74c3c'><b>🔴 完全重复:</b></td><td>{len(exact_duplicates)} 条</td></tr>
        <tr><td style='color:#f39c12'><b>🟡 标题重复:</b></td><td>{len(title_duplicates)} 条</td></tr>
        <tr><td style='color:#3498db'><b>🔵 内容相似:</b></td><td>{len(content_similars)} 条</td></tr>
        </table>
        <p style='font-size:11px;color:#7f8c8d'>提示：点击"定位"按钮可跳转到重复内容位置并高亮显示</p>
        """
        info_label = QLabel(info_text)
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
        
        # 创建表格显示重复项
        table = QTableWidget()
        table.setColumnCount(6)
        table.setHorizontalHeaderLabels(["类型", "标题", "内容预览", "所在文件", "操作", "ID"])
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        
        all_duplicates = exact_duplicates + title_duplicates + content_similars
        table.setRowCount(len(all_duplicates))
        
        for row, dup in enumerate(all_duplicates):
            item = dup['item']
            item_id, file_path, file_name, title, content, is_active, is_system = item
            dup_type = dup['type']
            
            # 类型列
            if dup_type == 'exact':
                type_item = QTableWidgetItem("🔴 完全重复")
                type_item.setBackground(QColor("#ffebee"))
                type_item.setForeground(QColor("#c62828"))
            elif dup_type == 'title':
                type_item = QTableWidgetItem("🟡 标题重复")
                type_item.setBackground(QColor("#fff3e0"))
                type_item.setForeground(QColor("#ef6c00"))
            else:
                type_item = QTableWidgetItem("🔵 内容相似")
                type_item.setBackground(QColor("#e3f2fd"))
                type_item.setForeground(QColor("#1565c0"))
            table.setItem(row, 0, type_item)
            
            # 标题列
            title_item = QTableWidgetItem(title)
            if dup_type in ['exact', 'title']:
                title_item.setBackground(QColor("#ffebee"))
            table.setItem(row, 1, title_item)
            
            # 内容预览列
            content_preview = content if content else ""
            content_item = QTableWidgetItem(content_preview)
            if dup_type == 'exact':
                content_item.setBackground(QColor("#ffebee"))
            table.setItem(row, 2, content_item)
            
            # 文件名列
            file_item = QTableWidgetItem(file_name)
            table.setItem(row, 3, file_item)
            
            # 操作按钮
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(2, 2, 2, 2)
            
            locate_btn = QPushButton("🔍 定位")
            locate_btn.setStyleSheet("background-color: #3498db; color: black; padding: 2px 8px; font-size: 10px;")
            locate_btn.clicked.connect(lambda checked, id=item_id: self._locate_and_highlight_duplicate(id, dialog))
            btn_layout.addWidget(locate_btn)
            
            delete_btn = QPushButton("🗑️ 删除")
            delete_btn.setStyleSheet("background-color: #e74c3c; color: black; padding: 2px 8px; font-size: 10px;")
            delete_btn.clicked.connect(lambda checked, id=item_id: self._delete_duplicate_and_refresh(id, dialog))
            btn_layout.addWidget(delete_btn)
            
            btn_layout.addStretch()
            table.setCellWidget(row, 4, btn_widget)
            
            # ID列（隐藏）
            id_item = QTableWidgetItem(str(item_id))
            table.setItem(row, 5, id_item)
        
        layout.addWidget(table)
        
        # 底部按钮
        btn_layout = QHBoxLayout()
        
        highlight_all_btn = QPushButton("🔦 高亮显示所有重复")
        highlight_all_btn.setStyleSheet("background-color: #9b59b6; color: black; padding: 5px 15px;")
        highlight_all_btn.clicked.connect(lambda: self._highlight_all_duplicates(all_duplicates))
        btn_layout.addWidget(highlight_all_btn)
        
        auto_clean_btn = QPushButton("🧹 自动清理完全重复")
        auto_clean_btn.setStyleSheet("background-color: #e67e22; color: black; padding: 5px 15px;")
        auto_clean_btn.clicked.connect(lambda: self._auto_clean_exact_duplicates(exact_duplicates, dialog))
        btn_layout.addWidget(auto_clean_btn)
        
        btn_layout.addStretch()
        
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(dialog.accept)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
        
        dialog.exec_()
    
    def _locate_and_highlight_duplicate(self, item_id, parent_dialog=None):
        """定位并高亮显示重复内容"""
        # 关闭检测报告对话框
        if parent_dialog:
            parent_dialog.accept()
        
        # 在主表格中查找并选中该项
        for row in range(self.items_table.rowCount()):
            item = self.items_table.item(row, 0)
            if item and item.data(Qt.UserRole) == item_id:
                # 选中该行
                self.items_table.selectRow(row)
                self.items_table.scrollToItem(item)
                
                # 高亮显示（设置背景色）
                for col in range(3):
                    cell_item = self.items_table.item(row, col)
                    if cell_item:
                        cell_item.setBackground(QColor("#ffeb3b"))  # 黄色高亮
                
                # 3秒后取消高亮
                QTimer.singleShot(3000, lambda: self._clear_highlight(row))
                break
    
    def _clear_highlight(self, row):
        """清除高亮"""
        for col in range(3):
            item = self.items_table.item(row, col)
            if item:
                item.setBackground(QColor("white"))
    
    def _delete_duplicate_and_refresh(self, item_id, parent_dialog):
        """删除重复项并刷新报告"""
        # 先获取重复项的信息用于文件同步删除
        rows = self.db.safe_fetchall("SELECT file_path, title, content FROM knowledge_base WHERE id=?", (item_id,))
        if rows:
            file_path, title, content = rows[0][0], rows[0][1], rows[0][2]
            
            reply = QMessageBox.question(self, "确认删除", f"确定要删除这条重复内容吗？\n\n标题: {title}\n\n同时会从本地文件同步删除。", QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                # 同步删除本地文件中的内容
                if file_path and os.path.exists(file_path):
                    try:
                        self._sync_enabled = False
                        with open(file_path, 'r', encoding='utf-8') as f:
                            lines = f.readlines()
                        
                        # 查找【标题】行并删除标题+内容
                        title_pattern = f"【{title}】"
                        title_line_idx = -1
                        for i, line in enumerate(lines):
                            if line.strip() == title_pattern:
                                title_line_idx = i
                                break
                        
                        if title_line_idx >= 0:
                            # 找到标题，确定内容范围
                            content_start = title_line_idx
                            content_end = len(lines)
                            for i in range(title_line_idx + 1, len(lines)):
                                if lines[i].strip().startswith("【") and lines[i].strip().endswith("】"):
                                    content_end = i
                                    break
                            
                            # 删除标题和内容行
                            new_lines = lines[:content_start] + lines[content_end:]
                            
                            with open(file_path, 'w', encoding='utf-8') as f:
                                f.writelines(new_lines)
                        
                        self._sync_enabled = True
                        QTimer.singleShot(100, self._reenable_sync)
                    except Exception as e:
                        self._sync_enabled = True
                        print(f"同步删除到文件失败: {e}")
                
                # 删除数据库记录
                self.db.delete_knowledge_item(item_id)
                self.load_data()
                
                if parent_dialog:
                    parent_dialog.accept()
                    # 重新检测
                    self.check_content_duplicates_advanced()
    
    def _highlight_all_duplicates(self, all_duplicates):
        """在主表格中高亮显示所有重复项"""
        duplicate_ids = [dup['item'][0] for dup in all_duplicates]
        
        highlighted_count = 0
        for row in range(self.items_table.rowCount()):
            item = self.items_table.item(row, 0)
            if item and item.data(Qt.UserRole) in duplicate_ids:
                for col in range(3):
                    cell_item = self.items_table.item(row, col)
                    if cell_item:
                        cell_item.setBackground(QColor("#ffeb3b"))
                highlighted_count += 1
        
        QMessageBox.information(self, "高亮完成", f"已在主界面高亮显示 {highlighted_count} 条重复内容。\n\n3秒后自动清除高亮。")
        
        # 3秒后清除所有高亮
        QTimer.singleShot(3000, self._clear_all_highlights)
    
    def _clear_all_highlights(self):
        """清除所有高亮"""
        for row in range(self.items_table.rowCount()):
            for col in range(3):
                item = self.items_table.item(row, col)
                if item:
                    item.setBackground(QColor("white"))
    
    def _auto_clean_exact_duplicates(self, exact_duplicates, parent_dialog):
        """自动清理完全重复项"""
        if not exact_duplicates:
            QMessageBox.information(self, "提示", "没有完全重复的内容需要清理。")
            return
        
        reply = QMessageBox.question(
            self,
            "确认自动清理",
            f"将删除 {len(exact_duplicates)} 条完全重复的内容（保留第一条）。\n\n⚠️ 同时会从本地文件同步删除！\n\n确定要继续吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        
        deleted_count = 0
        failed_items = []
        
        for dup in exact_duplicates:
            item = dup['item']
            item_id = item[0]
            file_path = item[1]
            title = item[3]
            
            # 同步删除本地文件中的内容
            if file_path and os.path.exists(file_path):
                try:
                    self._sync_enabled = False
                    with open(file_path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                    
                    # 查找【标题】行并删除标题+内容
                    title_pattern = f"【{title}】"
                    title_line_idx = -1
                    for i, line in enumerate(lines):
                        if line.strip() == title_pattern:
                            title_line_idx = i
                            break
                    
                    if title_line_idx >= 0:
                        # 找到标题，确定内容范围
                        content_start = title_line_idx
                        content_end = len(lines)
                        for i in range(title_line_idx + 1, len(lines)):
                            if lines[i].strip().startswith("【") and lines[i].strip().endswith("】"):
                                content_end = i
                                break
                        
                        # 删除标题和内容行
                        new_lines = lines[:content_start] + lines[content_end:]
                        
                        with open(file_path, 'w', encoding='utf-8') as f:
                            f.writelines(new_lines)
                    
                    self._sync_enabled = True
                    QTimer.singleShot(100, self._reenable_sync)
                except Exception as e:
                    self._sync_enabled = True
                    failed_items.append(title)
                    print(f"同步删除到文件失败: {e}")
            
            # 删除数据库记录
            self.db.delete_knowledge_item(item_id)
            deleted_count += 1
        
        # 显示清理结果
        if failed_items:
            QMessageBox.warning(
                self, 
                "✅ 清理完成（部分失败）", 
                f"已删除 {deleted_count} 条完全重复内容。\n\n以下项目文件同步失败：\n" + "\n".join(failed_items)
            )
        else:
            QMessageBox.information(self, "✅ 清理完成", f"已自动删除 {deleted_count} 条完全重复内容，并已同步到本地文件。")
        
        self.load_data()
        
        if parent_dialog:
            parent_dialog.accept()

