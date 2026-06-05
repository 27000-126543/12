from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
import os
import json
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib import rcParams
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, Image, KeepTogether
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils.dataframe import dataframe_to_rows
from openpyxl.chart import BarChart, LineChart, Reference, PieChart

from config import settings
from models import get_db, MonthlyReport, EmissionRecord
from utils import (
    get_logger,
    generate_code,
    get_month_range,
    get_previous_n_months,
    ReportGenerationError,
)
from modules.carbon_calculator import CarbonCalculator
from modules.task_manager import TaskManager
from modules.target_tracker import TargetTracker

logger = get_logger('report_generator')


class ReportGenerator:
    def __init__(self):
        self.calculator = CarbonCalculator()
        self.task_manager = TaskManager()
        self.target_tracker = TargetTracker()
        os.makedirs(settings.REPORTS_DIR, exist_ok=True)

        self._setup_chinese_font()

    def _setup_chinese_font(self):
        self.chinese_font_name = 'STSong-Light'
        self.chinese_font_path = None

        try:
            font_files = [
                ('Songti.ttc', 'Songti'),
                ('Heiti.ttc', 'Heiti'),
                ('SimSun.ttf', 'SimSun'),
                ('SimHei.ttf', 'SimHei'),
            ]

            for font_file, font_alias in font_files:
                font_path = os.path.join(settings.FONTS_DIR, font_file)
                if os.path.exists(font_path):
                    try:
                        if font_file.endswith('.ttf'):
                            pdfmetrics.registerFont(TTFont(font_alias, font_path))
                            self.chinese_font_name = font_alias
                        else:
                            self.chinese_font_name = 'STSong-Light'
                            pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
                        self.chinese_font_path = font_path
                        logger.info(f"Registered ReportLab Chinese font: {self.chinese_font_name} from {font_path}")
                        break
                    except Exception as e:
                        logger.warning(f"Failed to register font {font_file}: {e}")
                        continue

            if self.chinese_font_name == 'STSong-Light' and self.chinese_font_path is None:
                try:
                    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
                    logger.info("Using built-in CID Chinese font: STSong-Light")
                except Exception as e:
                    logger.warning(f"Failed to register CID font: {e}")

        except Exception as e:
            logger.warning(f"Failed to setup ReportLab Chinese font: {e}")

        try:
            if self.chinese_font_path:
                try:
                    font_prop = fm.FontProperties(fname=self.chinese_font_path)
                    fm.fontManager.addfont(self.chinese_font_path)
                    rcParams['font.sans-serif'] = [font_prop.get_name()]
                    rcParams['axes.unicode_minus'] = False
                    logger.info(f"Matplotlib using font from file: {self.chinese_font_path}")
                    return
                except Exception as e:
                    logger.warning(f"Failed to load font file for matplotlib: {e}")

            available_fonts = [f.name for f in fm.fontManager.ttflist]
            chinese_fonts = ['Songti SC', 'Heiti SC', 'Heiti TC', 'Hiragino Sans GB', 'Microsoft YaHei', 'SimHei', 'STHeiti', 'SimSun']
            for font in chinese_fonts:
                if font in available_fonts:
                    rcParams['font.sans-serif'] = [font]
                    rcParams['axes.unicode_minus'] = False
                    logger.info(f"Matplotlib using Chinese font: {font}")
                    break
            else:
                rcParams['font.sans-serif'] = ['DejaVu Sans']
                logger.warning("No Chinese font found for matplotlib, using DejaVu Sans")
        except Exception as e:
            logger.warning(f"Failed to setup matplotlib Chinese font: {e}")

    def generate_monthly_report(self, year: int, month: int,
                                generated_by: str = "system") -> Dict:
        try:
            start_date, end_date = get_month_range(year, month)

            dept_df = self.calculator.aggregate_by_department(start_date, end_date)
            product_df = self.calculator.aggregate_by_product(start_date, end_date)
            monthly_df = self.calculator.aggregate_by_month(year)

            total_emission = dept_df['total_emission'].sum() if not dept_df.empty else 0

            trend_data = self._generate_trend_data(year, month, 6)

            task_stats = self.task_manager.get_task_completion_rate(
                start_date=start_date,
                end_date=end_date
            )

            baseline_emission = self._get_baseline_emission(year)
            total_savings = baseline_emission / 12 - total_emission

            dept_data = []
            for _, row in dept_df.iterrows():
                dept_target = self._get_department_target(row['department'], year)
                dept_data.append({
                    'department': row['department'],
                    'emission_type': row['emission_type_name'],
                    'emission_value': row['total_emission'],
                    'target': dept_target / 12 if dept_target else 0,
                    'achievement_rate': round(row['total_emission'] / (dept_target / 12) * 100, 2) if dept_target else 0,
                })

            product_data = product_df.to_dict('records') if not product_df.empty else []

            summary = self._generate_summary(year, month, total_emission, total_savings, task_stats)

            with get_db() as db:
                existing = db.query(MonthlyReport).filter(
                    MonthlyReport.report_year == year,
                    MonthlyReport.report_month == month
                ).first()

                if existing:
                    report = existing
                    report.summary = summary
                    report.total_emission = round(total_emission, 2)
                    report.department_data = dept_data
                    report.product_data = product_data
                    report.trend_data = trend_data
                    report.task_completion_rate = task_stats['completion_rate']
                    report.total_savings = round(total_savings, 2)
                    report.generated_by = generated_by
                else:
                    report = MonthlyReport(
                        report_code=generate_code('RPT'),
                        report_year=year,
                        report_month=month,
                        title=f"{year}年{month}月碳排放分析月报",
                        summary=summary,
                        total_emission=round(total_emission, 2),
                        department_data=dept_data,
                        product_data=product_data,
                        trend_data=trend_data,
                        task_completion_rate=task_stats['completion_rate'],
                        total_savings=round(total_savings, 2),
                        generated_by=generated_by,
                    )
                    db.add(report)

                db.commit()
                db.refresh(report)

                pdf_path = self._generate_pdf_report(report)
                excel_path = self._generate_excel_report(report)

                report.pdf_path = pdf_path
                report.excel_path = excel_path
                db.commit()
                db.refresh(report)

                report_dict = self._report_to_dict(report)

                logger.info(f"Monthly report generated for {year}-{month}: {report.report_code}")

                return report_dict

        except Exception as e:
            logger.error(f"Failed to generate monthly report: {e}")
            raise ReportGenerationError(f"Report generation failed: {e}", report_type='monthly')

    def _generate_summary(self, year: int, month: int, total_emission: float,
                          total_savings: float, task_stats: Dict) -> str:
        prev_month = month - 1 if month > 1 else 12
        prev_year = year if month > 1 else year - 1
        prev_start, prev_end = get_month_range(prev_year, prev_month)
        prev_emission = self.calculator.aggregate_by_department(prev_start, prev_end)
        prev_total = prev_emission['total_emission'].sum() if not prev_emission.empty else 0

        mom_change = ((total_emission - prev_total) / prev_total * 100) if prev_total > 0 else 0

        summary = f"""
{year}年{month}月碳排放分析月报

一、总体情况
本月总碳排放量：{total_emission:.2f} tCO₂
较上月变化：{'增加' if mom_change > 0 else '减少'}{abs(mom_change):.1f}%
本月累计减排量：{max(0, total_savings):.2f} tCO₂

二、减排任务完成情况
任务总数：{task_stats['total']}个
已完成：{task_stats['completed']}个
进行中：{task_stats['in_progress']}个
待处理：{task_stats['pending']}个
完成率：{task_stats['completion_rate'] * 100:.1f}%

三、重点关注
1. 高排放部门分析已在详细报表中列出
2. 未完成的减排任务需加快进度
3. 下月重点关注排放趋势变化
"""
        return summary.strip()

    def _get_baseline_emission(self, year: int) -> float:
        targets = self.target_tracker.get_all_targets(year)
        return sum(t['baseline_emission'] for t in targets)

    def _get_department_target(self, department: str, year: int) -> Optional[float]:
        targets = self.target_tracker.get_all_targets(year)
        for t in targets:
            if t['department'] == department:
                return t['target_emission']
        return None

    def _generate_trend_data(self, year: int, month: int, num_months: int) -> Dict:
        months = get_previous_n_months(num_months, date(year, month, 1))
        trend_data = []

        for y, m in months:
            start_date, end_date = get_month_range(y, m)
            dept_df = self.calculator.aggregate_by_department(start_date, end_date)
            total = dept_df['total_emission'].sum() if not dept_df.empty else 0

            by_dept = {}
            for _, row in dept_df.iterrows():
                by_dept[row['department']] = by_dept.get(row['department'], 0) + row['total_emission']

            trend_data.append({
                'year': y,
                'month': m,
                'label': f"{y}-{m:02d}",
                'total_emission': round(total, 2),
                'by_department': {k: round(v, 2) for k, v in by_dept.items()},
            })

        return trend_data

    def _generate_pdf_report(self, report: MonthlyReport) -> str:
        pdf_path = os.path.join(
            settings.REPORTS_DIR,
            f"{report.report_year}_{report.report_month:02d}_carbon_report.pdf"
        )

        doc = SimpleDocTemplate(
            pdf_path,
            pagesize=A4,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=20 * mm,
            bottomMargin=20 * mm
        )

        styles = getSampleStyleSheet()
        font_name = self.chinese_font_name

        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontName=font_name,
            fontSize=18,
            alignment=TA_CENTER,
            spaceAfter=12
        )
        h2_style = ParagraphStyle(
            'H2',
            parent=styles['Heading2'],
            fontName=font_name,
            fontSize=14,
            spaceAfter=8,
            textColor=colors.HexColor('#2c3e50')
        )
        normal_style = ParagraphStyle(
            'NormalChinese',
            parent=styles['Normal'],
            fontName=font_name,
            fontSize=10,
            leading=14
        )

        story = []

        story.append(Paragraph(report.title, title_style))
        story.append(Paragraph(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                               ParagraphStyle('Center', parent=normal_style, alignment=TA_CENTER)))
        story.append(Spacer(1, 10 * mm))

        story.append(Paragraph("一、总体概览", h2_style))
        summary_lines = report.summary.split('\n')
        for line in summary_lines:
            if line.strip():
                story.append(Paragraph(line.strip(), normal_style))
        story.append(Spacer(1, 5 * mm))

        story.append(Paragraph("二、排放趋势（近6个月）", h2_style))
        trend_chart_path = self._generate_trend_chart(report)
        if trend_chart_path and os.path.exists(trend_chart_path):
            story.append(Image(trend_chart_path, width=170 * mm, height=80 * mm))
        story.append(Spacer(1, 5 * mm))

        story.append(Paragraph("三、各部门排放明细", h2_style))
        dept_table_data = [['部门', '排放类型', '排放量(tCO₂)', '月度目标(tCO₂)', '完成率(%)']]
        for item in report.department_data:
            dept_table_data.append([
                item['department'],
                item['emission_type'],
                f"{item['emission_value']:.2f}",
                f"{item['target']:.2f}",
                f"{item['achievement_rate']:.1f}%",
            ])

        dept_table = Table(dept_table_data, colWidths=[30 * mm, 35 * mm, 30 * mm, 35 * mm, 25 * mm])
        dept_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34495e')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, -1), font_name),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
            ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
            ('GRID', (0, 0), (-1, -1), 1, colors.gray),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.whitesmoke, colors.HexColor('#ecf0f1')]),
        ]))
        story.append(dept_table)
        story.append(Spacer(1, 5 * mm))

        if report.product_data:
            story.append(PageBreak())
            story.append(Paragraph("四、产品碳排放明细", h2_style))
            prod_table_data = [['产品', '生产部门', '排放量(tCO₂)', '占比(%)']]
            total_prod = sum(p['total_emission'] for p in report.product_data)
            for item in report.product_data:
                prod_table_data.append([
                    item['product'],
                    item['department'],
                    f"{item['total_emission']:.2f}",
                    f"{item['total_emission'] / total_prod * 100:.1f}%" if total_prod > 0 else '0%',
                ])

            prod_table = Table(prod_table_data, colWidths=[45 * mm, 40 * mm, 35 * mm, 25 * mm])
            prod_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#27ae60')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, -1), font_name),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('GRID', (0, 0), (-1, -1), 1, colors.gray),
            ]))
            story.append(prod_table)
            story.append(Spacer(1, 5 * mm))

        story.append(Paragraph("五、减排任务完成情况", h2_style))
        task_table_data = [
            ['指标', '数值'],
            ['任务总数', report.department_data[0].get('task_total', 'N/A') if report.department_data else 'N/A'],
            ['完成率', f"{report.task_completion_rate * 100:.1f}%"],
            ['累计节省量', f"{report.total_savings:.2f} tCO₂"],
        ]
        task_table = Table(task_table_data, colWidths=[60 * mm, 80 * mm])
        task_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#3498db')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, -1), font_name),
            ('GRID', (0, 0), (-1, -1), 1, colors.gray),
        ]))
        story.append(task_table)

        doc.build(story)
        logger.info(f"PDF report generated: {pdf_path}")
        return pdf_path

    def _generate_trend_chart(self, report: MonthlyReport) -> Optional[str]:
        try:
            chart_path = os.path.join(
                settings.REPORTS_DIR,
                f"trend_{report.report_year}_{report.report_month:02d}.png"
            )

            trend_data = report.trend_data or []
            if not trend_data:
                return None

            labels = [item['label'] for item in trend_data]
            values = [item['total_emission'] for item in trend_data]

            fig, ax = plt.subplots(figsize=(10, 5))
            bars = ax.bar(labels, values, color='#3498db', alpha=0.7)
            ax.plot(labels, values, color='#e74c3c', marker='o', linewidth=2)

            for bar, val in zip(bars, values):
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width() / 2., height,
                       f'{val:.0f}', ha='center', va='bottom', fontsize=9)

            ax.set_xlabel('月份')
            ax.set_ylabel('碳排放量 (tCO₂)')
            ax.set_title('近6个月碳排放趋势')
            ax.grid(axis='y', alpha=0.3)
            plt.xticks(rotation=45)
            plt.tight_layout()
            plt.savefig(chart_path, dpi=150, bbox_inches='tight')
            plt.close()

            return chart_path
        except Exception as e:
            logger.error(f"Failed to generate trend chart: {e}")
            return None

    def _generate_excel_report(self, report: MonthlyReport) -> str:
        excel_path = os.path.join(
            settings.REPORTS_DIR,
            f"{report.report_year}_{report.report_month:02d}_carbon_report.xlsx"
        )

        wb = Workbook()

        header_font = Font(bold=True, color="FFFFFF", size=11)
        header_fill = PatternFill(start_color="34495E", end_color="34495E", fill_type="solid")
        center_align = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        ws1 = wb.active
        ws1.title = "概览"

        ws1['A1'] = f"{report.report_year}年{report.report_month}月碳排放分析月报"
        ws1['A1'].font = Font(bold=True, size=16)
        ws1.merge_cells('A1:E1')

        ws1['A3'] = "总排放量"
        ws1['B3'] = report.total_emission
        ws1['C3'] = "tCO₂"
        ws1['A4'] = "任务完成率"
        ws1['B4'] = f"{report.task_completion_rate * 100:.1f}%"
        ws1['A5'] = "累计节省量"
        ws1['B5'] = report.total_savings
        ws1['C5'] = "tCO₂"

        ws2 = wb.create_sheet("部门排放明细")
        dept_headers = ['部门', '排放类型', '排放量(tCO₂)', '月度目标(tCO₂)', '完成率(%)']
        ws2.append(dept_headers)
        for col in range(1, len(dept_headers) + 1):
            cell = ws2.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center_align

        for item in report.department_data:
            ws2.append([
                item['department'],
                item['emission_type'],
                item['emission_value'],
                item['target'],
                item['achievement_rate'],
            ])

        for row in ws2.iter_rows(min_row=1, max_row=ws2.max_row, max_col=len(dept_headers)):
            for cell in row:
                cell.border = thin_border
                cell.alignment = center_align

        if report.product_data:
            ws3 = wb.create_sheet("产品排放明细")
            prod_headers = ['产品', '生产部门', '排放量(tCO₂)']
            ws3.append(prod_headers)
            for col in range(1, len(prod_headers) + 1):
                cell = ws3.cell(row=1, column=col)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = center_align

            for item in report.product_data:
                ws3.append([
                    item['product'],
                    item['department'],
                    item['total_emission'],
                ])

            for row in ws3.iter_rows(min_row=1, max_row=ws3.max_row, max_col=len(prod_headers)):
                for cell in row:
                    cell.border = thin_border
                    cell.alignment = center_align

        ws4 = wb.create_sheet("趋势数据")
        if report.trend_data:
            trend_headers = ['月份', '总排放量(tCO₂)']
            departments = []
            for item in report.trend_data:
                for dept in item.get('by_department', {}).keys():
                    if dept not in departments:
                        departments.append(dept)
            trend_headers.extend(departments)

            ws4.append(trend_headers)
            for col in range(1, len(trend_headers) + 1):
                cell = ws4.cell(row=1, column=col)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = center_align

            for item in report.trend_data:
                row_data = [item['label'], item['total_emission']]
                for dept in departments:
                    row_data.append(item.get('by_department', {}).get(dept, 0))
                ws4.append(row_data)

            for row in ws4.iter_rows(min_row=1, max_row=ws4.max_row, max_col=len(trend_headers)):
                for cell in row:
                    cell.border = thin_border
                    cell.alignment = center_align

            chart = LineChart()
            chart.title = "近6个月碳排放趋势"
            chart.y_axis.title = "tCO₂"
            chart.x_axis.title = "月份"
            data = Reference(ws4, min_col=2, min_row=1, max_col=len(trend_headers), max_row=ws4.max_row)
            cats = Reference(ws4, min_col=1, min_row=2, max_row=ws4.max_row)
            chart.add_data(data, titles_from_data=True)
            chart.set_categories(cats)
            chart.height = 10
            chart.width = 20
            ws4.add_chart(chart, f"A{ws4.max_row + 3}")

        for ws in wb.worksheets:
            for col in ws.columns:
                max_length = 0
                column_letter = None
                for cell in col:
                    if cell.__class__.__name__ == 'MergedCell':
                        continue
                    if column_letter is None:
                        column_letter = cell.column_letter
                    try:
                        if cell.value and len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
                if column_letter and max_length > 0:
                    adjusted_width = min(max_length + 2, 30)
                    ws.column_dimensions[column_letter].width = adjusted_width

        wb.save(excel_path)
        logger.info(f"Excel report generated: {excel_path}")
        return excel_path

    def get_report(self, report_id: int) -> Optional[Dict]:
        with get_db() as db:
            report = db.query(MonthlyReport).filter(MonthlyReport.id == report_id).first()
            return self._report_to_dict(report) if report else None

    def list_reports(self, year: Optional[int] = None) -> List[Dict]:
        with get_db() as db:
            query = db.query(MonthlyReport)
            if year:
                query = query.filter(MonthlyReport.report_year == year)
            reports = query.order_by(MonthlyReport.report_year.desc(),
                                     MonthlyReport.report_month.desc()).all()
            return [self._report_to_dict(r) for r in reports]

    def export_report(self, report_id: int, format: str = 'pdf') -> Optional[str]:
        report = self.get_report(report_id)
        if not report:
            return None

        if format.lower() == 'pdf':
            return report.get('pdf_path')
        elif format.lower() in ['excel', 'xlsx']:
            return report.get('excel_path')
        else:
            raise ReportGenerationError(f"Unsupported format: {format}", report_type='export')

    def _report_to_dict(self, report: MonthlyReport) -> Dict:
        return {
            'id': report.id,
            'report_code': report.report_code,
            'report_year': report.report_year,
            'report_month': report.report_month,
            'title': report.title,
            'summary': report.summary,
            'total_emission': report.total_emission,
            'department_data': report.department_data,
            'product_data': report.product_data,
            'trend_data': report.trend_data,
            'task_completion_rate': report.task_completion_rate,
            'total_savings': report.total_savings,
            'pdf_path': report.pdf_path,
            'excel_path': report.excel_path,
            'generated_by': report.generated_by,
            'created_at': report.created_at.isoformat(),
        }
