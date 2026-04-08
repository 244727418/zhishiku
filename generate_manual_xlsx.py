#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成知识库管理工具使用说明.xlsx"""

import os
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

def create_manual():
    """创建Excel格式的使用手册"""

    wb = Workbook()

    # 设置默认字体
    wb.remove(wb.active)

    # ==================== 工作表1：使用说明 ====================
    ws1 = wb.create_sheet("使用说明")

    # 标题样式
    title_font = Font(name='微软雅黑', size=18, bold=True, color='FFFFFF')
    title_fill = PatternFill(start_color='9B59B6', end_color='9B59B6', fill_type='solid')
    title_alignment = Alignment(horizontal='center', vertical='center')

    section_font = Font(name='微软雅黑', size=14, bold=True, color='2C3E50')
    section_fill = PatternFill(start_color='E8DAEF', end_color='E8DAEF', fill_type='solid')

    content_font = Font(name='微软雅黑', size=11)
    tip_font = Font(name='微软雅黑', size=11, color='27AE60', italic=True)

    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # 主标题
    ws1.merge_cells('A1:D1')
    ws1['A1'] = '📚 知识库管理工具 - 使用说明书'
    ws1['A1'].font = title_font
    ws1['A1'].fill = title_fill
    ws1['A1'].alignment = title_alignment

    row = 3

    # 前言
    ws1[f'A{row}'] = '【前言】'
    ws1[f'A{row}'].font = section_font
    ws1[f'A{row}'].fill = section_fill
    ws1.merge_cells(f'A{row}:D{row}')
    row += 1

    ws1[f'A{row}'] = '这是一个专门为电商售后客服打造的知识点管理工具，可以帮助你轻松管理商品知识、常见问题、回复话术等内容，让你再也不用担心忘记重要信息！'
    ws1[f'A{row}'].font = content_font
    ws1.merge_cells(f'A{row}:D{row}')
    row += 2

    # 软件功能
    ws1[f'A{row}'] = '🎯 这个软件能干啥？'
    ws1[f'A{row}'].font = section_font
    ws1[f'A{row}'].fill = section_fill
    ws1.merge_cells(f'A{row}:D{row}')
    row += 1

    features = [
        ('1️⃣ 集中存储知识', '把所有的产品知识、常见问题、回复话术都放在一起，一个窗口搞定所有知识管理'),
        ('2️⃣ 智能搜索', '普通搜索 + AI智能搜索，输入大白话也能理解你的意思，找出最相关的答案'),
        ('3️⃣ Excel批量导入', '支持Excel表格一键导入，自动选择标题列和内容列，支持去重'),
        ('4️⃣ 文件自动同步', '修改内容后自动同步到本地文件，不用手动保存'),
        ('5️⃣ 托盘运行', '点击关闭按钮不会退出程序，最小化到托盘方便后台运行'),
    ]

    for feature, desc in features:
        ws1[f'A{row}'] = feature
        ws1[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
        ws1[f'B{row}'] = desc
        ws1[f'B{row}'].font = content_font
        ws1.merge_cells(f'B{row}:D{row}')
        row += 1

    row += 1

    # 快速入门
    ws1[f'A{row}'] = '🚀 快速入门'
    ws1[f'A{row}'].font = section_font
    ws1[f'A{row}'].fill = section_fill
    ws1.merge_cells(f'A{row}:D{row}')
    row += 1

    steps = [
        ('启动软件', '直接双击 main.py 文件，或在命令行输入：python main.py'),
        ('主界面结构', '分为三块：左边是文件列表，右边是知识点列表，底部是搜索栏'),
        ('基本操作流程', '选中文件 → 添加/导入知识 → 搜索使用 → 随时调取'),
    ]

    for step, desc in steps:
        ws1[f'A{row}'] = f'• {step}'
        ws1[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
        ws1[f'B{row}'] = desc
        ws1[f'B{row}'].font = content_font
        ws1.merge_cells(f'B{row}:D{row}')
        row += 1

    # 设置列宽
    ws1.column_dimensions['A'].width = 20
    ws1.column_dimensions['B'].width = 60
    ws1.column_dimensions['C'].width = 15
    ws1.column_dimensions['D'].width = 15

    # ==================== 工作表2：操作指南 ====================
    ws2 = wb.create_sheet("操作指南")

    ws2.merge_cells('A1:C1')
    ws2['A1'] = '📝 日常操作指南'
    ws2['A1'].font = title_font
    ws2['A1'].fill = title_fill
    ws2['A1'].alignment = title_alignment

    row = 3

    # 添加知识
    ws2[f'A{row}'] = '一、添加新知识（3种方式）'
    ws2[f'A{row}'].font = section_font
    ws2[f'A{row}'].fill = section_fill
    ws2.merge_cells(f'A{row}:C{row}')
    row += 1

    methods = [
        ('方式1：手动单个添加', '1. 先在左边选中一个文件\n2. 点击「➕ 添加知识点」按钮\n3. 输入标题和内容\n4. 点击「保存」'),
        ('方式2：批量导入TXT', '1. 准备好TXT文件，格式：「【标题】+换行+内容」\n2. 点击「📂 导入文件」按钮\n3. 选择TXT文件\n4. 系统自动解析添加'),
        ('方式3：批量导入Excel', '1. 准备好Excel文件，有标题列和内容列\n2. 点击「📂 导入文件」按钮\n3. 选择Excel文件\n4. 选择哪列是标题、哪列是内容\n5. 点击确定开始导入\n（会自动跳过相似度>90%的重复内容）'),
    ]

    for method, steps in methods:
        ws2[f'A{row}'] = method
        ws2[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True, color='8E44AD')
        ws2.merge_cells(f'A{row}:C{row}')
        row += 1
        ws2[f'A{row}'] = steps
        ws2[f'A{row}'].font = content_font
        ws2[f'A{row}'].alignment = Alignment(wrap_text=True, vertical='top')
        ws2.merge_cells(f'A{row}:C{row}')
        ws2.row_dimensions[row].height = 80
        row += 2

    # 搜索知识
    ws2[f'A{row}'] = '二、搜索知识（2种方式）'
    ws2[f'A{row}'].font = section_font
    ws2[f'A{row}'].fill = section_fill
    ws2.merge_cells(f'A{row}:C{row}')
    row += 1

    search_methods = [
        ('普通关键词搜索', '在底部搜索框输入关键词，点击「搜索」按钮'),
        ('AI智能搜索（推荐）', '1. 点击「🤖 AI搜索」按钮\n2. 输入你的问题（随便怎么问都行）\n3. 系统返回最相关的答案，显示匹配度评分\n4. 匹配度越高（🔥越多），说明越符合你的问题'),
    ]

    for method, desc in search_methods:
        ws2[f'A{row}'] = method
        ws2[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True, color='8E44AD')
        ws2.merge_cells(f'A{row}:C{row}')
        row += 1
        ws2[f'A{row}'] = desc
        ws2[f'A{row}'].font = content_font
        ws2[f'A{row}'].alignment = Alignment(wrap_text=True, vertical='top')
        ws2.merge_cells(f'A{row}:C{row}')
        row += 2

    # 管理文件
    ws2[f'A{row}'] = '三、管理文件'
    ws2[f'A{row}'].font = section_font
    ws2[f'A{row}'].fill = section_fill
    ws2.merge_cells(f'A{row}:C{row}')
    row += 1

    file_ops = [
        ('新建文件', '点击「➕ 新建文件」→ 输入文件名 → 点击「创建」'),
        ('删除文件', '选中文件 → 点击「🗑️ 删除」→ 确认删除（会删除所有知识点）'),
        ('重命名文件', '选中文件 → 右键选择「✏️ 重命名」→ 输入新名称 → 「确认」'),
    ]

    for op, desc in file_ops:
        ws2[f'A{row}'] = f'• {op}'
        ws2[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
        ws2[f'B{row}'] = desc
        ws2[f'B{row}'].font = content_font
        ws2.merge_cells(f'B{row}:C{row}')
        row += 1

    row += 1

    # 管理知识点
    ws2[f'A{row}'] = '四、管理知识点'
    ws2[f'A{row}'].font = section_font
    ws2[f'A{row}'].fill = section_fill
    ws2.merge_cells(f'A{row}:C{row}')
    row += 1

    item_ops = [
        ('查看详情', '直接双击表格中的任意一行'),
        ('编辑内容', '在查看详情的弹窗中修改标题和内容，点击「保存」'),
        ('删除知识点', '选中一行 → 点击「🗑️ 删除知识点」→ 确认删除'),
    ]

    for op, desc in item_ops:
        ws2[f'A{row}'] = f'• {op}'
        ws2[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
        ws2[f'B{row}'] = desc
        ws2[f'B{row}'].font = content_font
        ws2.merge_cells(f'B{row}:C{row}')
        row += 1

    # 设置列宽
    ws2.column_dimensions['A'].width = 20
    ws2.column_dimensions['B'].width = 50
    ws2.column_dimensions['C'].width = 20

    # ==================== 工作表3：快捷操作 ====================
    ws3 = wb.create_sheet("快捷操作汇总")

    ws3.merge_cells('A1:B1')
    ws3['A1'] = '📌 快捷操作汇总'
    ws3['A1'].font = title_font
    ws3['A1'].fill = title_fill
    ws3['A1'].alignment = title_alignment

    row = 3

    # 表头
    header_fill = PatternFill(start_color='D7BDE2', end_color='D7BDE2', fill_type='solid')
    ws3[f'A{row}'] = '功能'
    ws3[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws3[f'A{row}'].fill = header_fill
    ws3[f'A{row}'].alignment = Alignment(horizontal='center')
    ws3[f'B{row}'] = '操作方法'
    ws3[f'B{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws3[f'B{row}'].fill = header_fill
    ws3[f'B{row}'].alignment = Alignment(horizontal='center')
    row += 1

    shortcuts = [
        ('新建知识文件', '左下角点击「➕ 新建文件」'),
        ('导入知识文件', '左下角点击「📂 导入文件」'),
        ('删除知识文件', '选中文件后点击「🗑️ 删除」'),
        ('添加单个知识点', '点击「➕ 添加知识点」'),
        ('导入知识点到当前文件', '点击「📂 导入知识点」'),
        ('删除知识点', '选中行后点击「🗑️ 删除知识点」'),
        ('搜索（普通）', '底部输入关键词，点击「搜索」'),
        ('搜索（AI智能）', '点击「🤖 AI搜索」模式，输入问题'),
        ('导出知识', '顶部点击「📤 导出」'),
        ('编辑知识点', '双击表格中的任意一行'),
        ('查看全部知识', '点击左边的文件名'),
        ('真正退出程序', '右键托盘图标，选择「❌ 关闭程序」'),
    ]

    for func, method in shortcuts:
        ws3[f'A{row}'] = func
        ws3[f'A{row}'].font = content_font
        ws3[f'B{row}'] = method
        ws3[f'B{row}'].font = content_font
        row += 1

    # 设置列宽
    ws3.column_dimensions['A'].width = 25
    ws3.column_dimensions['B'].width = 50

    # ==================== 工作表4：格式说明 ====================
    ws4 = wb.create_sheet("格式说明")

    ws4.merge_cells('A1:B1')
    ws4['A1'] = '📝 知识文件格式说明'
    ws4['A1'].font = title_font
    ws4['A1'].fill = title_fill
    ws4['A1'].alignment = title_alignment

    row = 3

    # TXT格式
    ws4[f'A{row}'] = '【TXT文本格式】'
    ws4[f'A{row}'].font = section_font
    ws4[f'A{row}'].fill = section_fill
    ws4.merge_cells(f'A{row}:B{row}')
    row += 1

    ws4[f'A{row}'] = '每条知识由标题和内容组成，中间用换行分隔：'
    ws4[f'A{row}'].font = content_font
    ws4.merge_cells(f'A{row}:B{row}')
    row += 1

    txt_example = '''【商品破损】
亲，如果收到的商品有破损，请拍摄照片发送给我们，我们会为您处理退款或补发。

【发错商品】
亲，如果收到的商品与订单不符，请拒收并联系我们，我们会重新为您安排发货。

【申请退款】
打开订单页面，点击「申请退款」，选择退款原因，提交后我们会尽快处理。'''

    ws4[f'A{row}'] = txt_example
    ws4[f'A{row}'].font = Font(name='Consolas', size=10)
    ws4[f'A{row}'].alignment = Alignment(wrap_text=True, vertical='top')
    ws4.merge_cells(f'A{row}:B{row}')
    ws4.row_dimensions[row].height = 120
    row += 2

    # Excel格式
    ws4[f'A{row}'] = '【Excel表格格式】'
    ws4[f'A{row}'].font = section_font
    ws4[f'A{row}'].fill = section_fill
    ws4.merge_cells(f'A{row}:B{row}')
    row += 1

    ws4[f'A{row}'] = '至少包含两列：标题列、内容列'
    ws4[f'A{row}'].font = content_font
    ws4.merge_cells(f'A{row}:B{row}')
    row += 1

    # Excel示例表头
    ws4[f'A{row}'] = 'A列（标题）'
    ws4[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws4[f'A{row}'].fill = header_fill
    ws4[f'A{row}'].alignment = Alignment(horizontal='center')
    ws4[f'B{row}'] = 'B列（内容）'
    ws4[f'B{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws4[f'B{row}'].fill = header_fill
    ws4[f'B{row}'].alignment = Alignment(horizontal='center')
    row += 1

    # Excel示例数据
    excel_data = [
        ('商品破损怎么办', '亲，如果收到的商品有破损，请拍摄照片发送给我们，我们会为您处理退款或补发。'),
        ('发错商品怎么办', '亲，如果收到的商品与订单不符，请拒收并联系我们，我们会重新为您安排发货。'),
        ('申请退款流程', '打开订单页面，点击「申请退款」，选择退款原因，提交后我们会尽快处理。'),
    ]

    for title, content in excel_data:
        ws4[f'A{row}'] = title
        ws4[f'A{row}'].font = content_font
        ws4[f'B{row}'] = content
        ws4[f'B{row}'].font = content_font
        ws4[f'B{row}'].alignment = Alignment(wrap_text=True)
        row += 1

    # 设置列宽
    ws4.column_dimensions['A'].width = 25
    ws4.column_dimensions['B'].width = 70

    # ==================== 工作表5：常见问题 ====================
    ws5 = wb.create_sheet("常见问题")

    ws5.merge_cells('A1:B1')
    ws5['A1'] = '🔧 常见问题'
    ws5['A1'].font = title_font
    ws5['A1'].fill = title_fill
    ws5['A1'].alignment = title_alignment

    row = 3

    # 表头
    ws5[f'A{row}'] = '问题'
    ws5[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws5[f'A{row}'].fill = header_fill
    ws5[f'A{row}'].alignment = Alignment(horizontal='center')
    ws5[f'B{row}'] = '解答'
    ws5[f'B{row}'].font = Font(name='微软雅黑', size=11, bold=True)
    ws5[f'B{row}'].fill = header_fill
    ws5[f'B{row}'].alignment = Alignment(horizontal='center')
    row += 1

    qas = [
        ('为什么导入Excel没反应？', '确保Excel文件有明确的标题列和内容列，文件格式是.xlsx或.xls'),
        ('搜索找不到内容？', '试试用AI搜索，即使关键词不完全匹配也能找到相关的内容'),
        ('软件关闭后还在后台运行？', '这是正常的，右键托盘图标选择「❌ 关闭程序」才能真正退出'),
        ('导入文件显示格式错误？', 'TXT文件必须是「【标题】+换行+内容」的格式，每条知识之间用空行隔开'),
        ('不小心删错了怎么办？', '目前版本没有回收站功能，删除前请确认清楚'),
        ('AI搜索结果不理想？', '尝试用更口语化的方式描述你的问题，AI会更好地理解你的意思'),
        ('导入时有很多重复内容？', '系统会自动跳过相似度超过90%的内容，你也可以手动删除重复项'),
    ]

    for q, a in qas:
        ws5[f'A{row}'] = q
        ws5[f'A{row}'].font = Font(name='微软雅黑', size=11, bold=True, color='E74C3C')
        ws5[f'A{row}'].alignment = Alignment(wrap_text=True, vertical='top')
        ws5[f'B{row}'] = a
        ws5[f'B{row}'].font = content_font
        ws5[f'B{row}'].alignment = Alignment(wrap_text=True, vertical='top')
        ws5.row_dimensions[row].height = 30
        row += 1

    # 设置列宽
    ws5.column_dimensions['A'].width = 30
    ws5.column_dimensions['B'].width = 60

    # ==================== 工作表6：实用技巧 ====================
    ws6 = wb.create_sheet("实用技巧")

    ws6.merge_cells('A1:B1')
    ws6['A1'] = '💡 实用技巧'
    ws6['A1'].font = title_font
    ws6['A1'].fill = title_fill
    ws6['A1'].alignment = title_alignment

    row = 3

    tips = [
        ('分类管理', '不同类型的知识建议分开管理，比如：商品知识、售后政策、话术模板、退换货规则等，方便查找和导出。'),
        ('定期整理', '经常用到的知识可以定期检查更新，删除过时或不准确的内容，添加新的常见问题。'),
        ('利用AI搜索', '当你记不清具体关键词时，用AI搜索。比如"商品碎了怎么办"可以搜到"商品破损处理"相关的内容。'),
        ('批量导入Excel', '如果你有很多固定的知识内容，建议先整理成Excel表格，然后一次性导入，省时省力。'),
        ('相似内容去重', '导入时会自动检测相似内容，相似度超过90%的会自动跳过，不用担心重复添加。'),
        ('托盘功能', '工作中不需要时可以让软件在托盘运行，随时通过托盘图标呼出，不占用任务栏空间。'),
    ]

    for i, (title, desc) in enumerate(tips, 1):
        ws6[f'A{row}'] = f'技巧{i}：{title}'
        ws6[f'A{row}'].font = Font(name='微软雅黑', size=12, bold=True, color='8E44AD')
        ws6.merge_cells(f'A{row}:B{row}')
        row += 1
        ws6[f'A{row}'] = desc
        ws6[f'A{row}'].font = content_font
        ws6[f'A{row}'].alignment = Alignment(wrap_text=True, vertical='top')
        ws6.merge_cells(f'A{row}:B{row}')
        ws6.row_dimensions[row].height = 40
        row += 2

    # 设置列宽
    ws6.column_dimensions['A'].width = 25
    ws6.column_dimensions['B'].width = 60

    # 保存文件
    output_path = os.path.join(os.path.dirname(__file__), '知识库管理工具使用说明.xlsx')
    wb.save(output_path)
    print(f"✅ 使用说明已生成: {output_path}")
    return output_path

if __name__ == "__main__":
    create_manual()