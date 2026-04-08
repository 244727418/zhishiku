@echo off
chcp 65001 >nul
echo ========================================
echo   知识库管理工具 - 打包脚本
echo   不含向量搜索、不含重排序模型
echo ========================================
echo.

REM 激活环境
call conda activate kb 2>nul

echo [1/5] 清理旧文件...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist *.spec del *.spec

echo [2/5] 开始打包...
pyinstaller --onefile ^
    --windowed ^
    --name "知识库管理工具" ^
    --add-data "shop_data.db;." ^
    --add-data "db.py;." ^
    --add-data "dialogs;dialogs" ^
    --add-data "rag;rag" ^
    --add-data "widgets;widgets" ^
    --add-data "icons;icons" ^
    --hidden-import PyQt5 ^
    --hidden-import PyQt5.QtCore ^
    --hidden-import PyQt5.QtGui ^
    --hidden-import PyQt5.QtWidgets ^
    --hidden-import xlrd ^
    --exclude-module torch ^
    --exclude-module torchvision ^
    --exclude-module torchaudio ^
    --exclude-module sentence_transformers ^
    --exclude-module chromadb ^
    --exclude-module transformers ^
    --exclude-module huggingface_hub ^
    --exclude-module reranker ^
    main.py

if %errorlevel% neq 0 (
    echo [失败] 打包出错！
    pause
    exit /b 1
)

echo [3/5] 打包完成！

echo [4/5] 准备发布文件...
if not exist "发布包" mkdir "发布包"

REM 复制exe
copy "dist\知识库管理工具.exe" "发布包\"

REM 复制数据库
copy "shop_data.db" "发布包\"

REM 复制icons文件夹（如果有图标）
if exist "icons" xcopy "icons" "发布包\icons\" /E /I /Y

echo [5/5] 生成说明文件...
echo 使用说明 > "发布包\使用说明.txt"
echo ======================================== >> "发布包\使用说明.txt"
echo 1. 双击"知识库管理工具.exe"运行程序 >> "发布包\使用说明.txt"
echo 2. AI搜索功能需要配置API Key >> "发布包\使用说明.txt"
echo    在程序顶部双击"API:未配置"进行设置 >> "发布包\使用说明.txt"
echo 3. 知识库文件保存在同目录的knowledge_bases文件夹中 >> "发布包\使用说明.txt"
echo 4. 本版本不含向量搜索和重排序功能 >> "发布包\使用说明.txt"
echo ======================================== >> "发布包\使用说明.txt"

echo.
echo ========================================
echo   打包完成！
echo   
echo   发布包位置：.\发布包\
echo   给用户时，把整个"发布包"文件夹发过去
echo ========================================
pause