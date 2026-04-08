# -*- coding: utf-8 -*-
"""知识库管理独立版本入口"""
import os
import sys

script_dir = os.path.dirname(os.path.abspath(__file__))
project_root = script_dir

sys.path.insert(0, project_root)
sys.path.insert(0, os.path.join(project_root, 'dialogs'))
sys.path.insert(0, os.path.join(project_root, 'rag'))
sys.path.insert(0, os.path.join(project_root, 'widgets'))

from PyQt5.QtWidgets import QApplication, QMessageBox
from db import SafeDatabaseManager
from dialogs.knowledge_base import KnowledgeBaseDialog


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("知识库管理")

    db_path = os.path.join(project_root, "shop_data.db")
    db = SafeDatabaseManager(db_path)

    try:
        dialog = KnowledgeBaseDialog(db, None)
        dialog.show()
        sys.exit(app.exec_())
    except Exception as e:
        import traceback
        traceback.print_exc()
        QMessageBox.critical(None, "错误", f"启动知识库失败：{e}")
        sys.exit(1)


if __name__ == "__main__":
    main()