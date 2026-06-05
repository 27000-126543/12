from datetime import datetime, date
from typing import Optional, Dict, List, Any
import os
import json
import pandas as pd

from config import settings
from models import get_db, OperationLog, EmissionRecord, RawData
from utils import get_logger, generate_code

logger = get_logger('audit_manager')


class AuditManager:
    def __init__(self):
        os.makedirs(settings.DATA_DIR, exist_ok=True)

    def log_operation(self, operation_type: str, module: str,
                      operator: str = "system",
                      department: Optional[str] = None,
                      emission_type: Optional[str] = None,
                      operation_detail: str = "",
                      record_ids: Optional[List[int]] = None,
                      start_date: Optional[date] = None,
                      end_date: Optional[date] = None,
                      export_format: Optional[str] = None,
                      export_path: Optional[str] = None,
                      ip_address: Optional[str] = None,
                      user_agent: Optional[str] = None,
                      status: str = 'success',
                      error_message: Optional[str] = None) -> int:
        with get_db() as db:
            log = OperationLog(
                operation_type=operation_type,
                module=module,
                department=department,
                emission_type=emission_type,
                operator=operator,
                operation_detail=operation_detail,
                record_ids=record_ids,
                start_date=start_date,
                end_date=end_date,
                export_format=export_format,
                export_path=export_path,
                ip_address=ip_address,
                user_agent=user_agent,
                status=status,
                error_message=error_message,
            )
            db.add(log)
            db.commit()
            db.refresh(log)

            logger.info(f"Operation logged: {operation_type} - {module} by {operator}")
            return log.id

    def query_logs(self,
                   operation_type: Optional[str] = None,
                   module: Optional[str] = None,
                   department: Optional[str] = None,
                   emission_type: Optional[str] = None,
                   operator: Optional[str] = None,
                   start_date: Optional[date] = None,
                   end_date: Optional[date] = None,
                   status: Optional[str] = None,
                   limit: int = 1000,
                   offset: int = 0) -> Dict:
        with get_db() as db:
            query = db.query(OperationLog)

            if operation_type:
                query = query.filter(OperationLog.operation_type == operation_type)
            if module:
                query = query.filter(OperationLog.module == module)
            if department:
                query = query.filter(OperationLog.department == department)
            if emission_type:
                query = query.filter(OperationLog.emission_type == emission_type)
            if operator:
                query = query.filter(OperationLog.operator == operator)
            if start_date:
                query = query.filter(OperationLog.created_at >= start_date)
            if end_date:
                query = query.filter(OperationLog.created_at <= end_date)
            if status:
                query = query.filter(OperationLog.status == status)

            total = query.count()
            logs = query.order_by(OperationLog.created_at.desc()) \
                .offset(offset).limit(limit).all()

            return {
                'total': total,
                'limit': limit,
                'offset': offset,
                'data': [self._log_to_dict(log) for log in logs],
            }

    def query_emission_data(self,
                            department: Optional[str] = None,
                            emission_type: Optional[str] = None,
                            product: Optional[str] = None,
                            start_date: Optional[date] = None,
                            end_date: Optional[date] = None,
                            operator: str = "system") -> Dict:
        with get_db() as db:
            query = db.query(EmissionRecord)

            if department:
                query = query.filter(EmissionRecord.department == department)
            if emission_type:
                query = query.filter(EmissionRecord.emission_type == emission_type)
            if product:
                query = query.filter(EmissionRecord.product == product)
            if start_date:
                query = query.filter(EmissionRecord.record_date >= start_date)
            if end_date:
                query = query.filter(EmissionRecord.record_date <= end_date)

            records = query.order_by(EmissionRecord.record_date.desc()).all()

            data = [self._emission_to_dict(r) for r in records]

            detail = f"查询碳排放数据"
            filters = []
            if department:
                filters.append(f"部门={department}")
            if emission_type:
                filters.append(f"排放类型={emission_type}")
            if product:
                filters.append(f"产品={product}")
            if start_date:
                filters.append(f"开始日期={start_date}")
            if end_date:
                filters.append(f"结束日期={end_date}")
            if filters:
                detail += "：" + "，".join(filters)
            detail += f"，共{len(data)}条记录"

            self.log_operation(
                operation_type='query',
                module='emission_data',
                operator=operator,
                department=department,
                emission_type=emission_type,
                operation_detail=detail,
                record_ids=[r['id'] for r in data] if data else None,
                start_date=start_date,
                end_date=end_date,
            )

            total_emission = sum(r['emission_value'] for r in data) if data else 0

            return {
                'total_records': len(data),
                'total_emission': round(total_emission, 2),
                'unit': 'tCO₂',
                'data': data,
            }

    def batch_export(self,
                     department: Optional[str] = None,
                     emission_type: Optional[str] = None,
                     product: Optional[str] = None,
                     start_date: Optional[date] = None,
                     end_date: Optional[date] = None,
                     export_format: str = 'excel',
                     operator: str = "system") -> Dict:
        query_result = self.query_emission_data(
            department=department,
            emission_type=emission_type,
            product=product,
            start_date=start_date,
            end_date=end_date,
            operator=operator,
        )

        if not query_result['data']:
            return {
                'success': False,
                'message': 'No data to export',
            }

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filters_str = []
        if department:
            filters_str.append(department)
        if emission_type:
            filters_str.append(emission_type)
        filters_str = '_'.join(filters_str) if filters_str else 'all'

        filename = f"carbon_export_{filters_str}_{timestamp}"

        if export_format.lower() in ['excel', 'xlsx']:
            export_path = self._export_to_excel(query_result['data'], filename)
        elif export_format.lower() == 'csv':
            export_path = self._export_to_csv(query_result['data'], filename)
        elif export_format.lower() == 'json':
            export_path = self._export_to_json(query_result['data'], filename)
        else:
            raise ValueError(f"Unsupported export format: {export_format}")

        detail = f"批量导出碳排放数据，格式={export_format}，共{query_result['total_records']}条记录，{query_result['total_emission']:.2f} tCO₂"

        self.log_operation(
            operation_type='export',
            module='emission_data',
            operator=operator,
            department=department,
            emission_type=emission_type,
            operation_detail=detail,
            record_ids=[r['id'] for r in query_result['data']],
            start_date=start_date,
            end_date=end_date,
            export_format=export_format,
            export_path=export_path,
        )

        return {
            'success': True,
            'export_format': export_format,
            'export_path': export_path,
            'total_records': query_result['total_records'],
            'total_emission': query_result['total_emission'],
        }

    def _export_to_excel(self, data: List[Dict], filename: str) -> str:
        export_path = os.path.join(settings.DATA_DIR, f"{filename}.xlsx")

        df = pd.DataFrame(data)

        with pd.ExcelWriter(export_path, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='碳排放数据', index=False)

            summary_df = pd.DataFrame({
                '指标': ['总记录数', '总排放量(tCO₂)', '导出时间'],
                '值': [len(data), sum(d['emission_value'] for d in data), datetime.now().strftime('%Y-%m-%d %H:%M:%S')],
            })
            summary_df.to_excel(writer, sheet_name='汇总', index=False)

        logger.info(f"Exported to Excel: {export_path}")
        return export_path

    def _export_to_csv(self, data: List[Dict], filename: str) -> str:
        export_path = os.path.join(settings.DATA_DIR, f"{filename}.csv")

        df = pd.DataFrame(data)
        df.to_csv(export_path, index=False, encoding='utf-8-sig')

        logger.info(f"Exported to CSV: {export_path}")
        return export_path

    def _export_to_json(self, data: List[Dict], filename: str) -> str:
        export_path = os.path.join(settings.DATA_DIR, f"{filename}.json")

        export_data = {
            'export_time': datetime.now().isoformat(),
            'total_records': len(data),
            'total_emission': sum(d['emission_value'] for d in data),
            'unit': 'tCO₂',
            'data': data,
        }

        with open(export_path, 'w', encoding='utf-8') as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)

        logger.info(f"Exported to JSON: {export_path}")
        return export_path

    def get_operation_statistics(self, start_date: Optional[date] = None,
                                 end_date: Optional[date] = None) -> Dict:
        with get_db() as db:
            query = db.query(OperationLog)

            if start_date:
                query = query.filter(OperationLog.created_at >= start_date)
            if end_date:
                query = query.filter(OperationLog.created_at <= end_date)

            logs = query.all()

            by_type = {}
            by_module = {}
            by_department = {}
            by_operator = {}
            by_status = {}

            for log in logs:
                by_type[log.operation_type] = by_type.get(log.operation_type, 0) + 1
                by_module[log.module] = by_module.get(log.module, 0) + 1
                if log.department:
                    by_department[log.department] = by_department.get(log.department, 0) + 1
                if log.operator:
                    by_operator[log.operator] = by_operator.get(log.operator, 0) + 1
                by_status[log.status] = by_status.get(log.status, 0) + 1

            export_count = sum(1 for l in logs if l.export_format)
            query_count = sum(1 for l in logs if l.operation_type == 'query')

            return {
                'total_operations': len(logs),
                'by_type': by_type,
                'by_module': by_module,
                'by_department': by_department,
                'by_operator': by_operator,
                'by_status': by_status,
                'export_count': export_count,
                'query_count': query_count,
            }

    def _log_to_dict(self, log: OperationLog) -> Dict:
        return {
            'id': log.id,
            'operation_type': log.operation_type,
            'module': log.module,
            'department': log.department,
            'emission_type': log.emission_type,
            'operator': log.operator,
            'operation_detail': log.operation_detail,
            'record_ids': log.record_ids,
            'start_date': log.start_date.isoformat() if log.start_date else None,
            'end_date': log.end_date.isoformat() if log.end_date else None,
            'export_format': log.export_format,
            'export_path': log.export_path,
            'ip_address': log.ip_address,
            'user_agent': log.user_agent,
            'status': log.status,
            'error_message': log.error_message,
            'created_at': log.created_at.isoformat(),
        }

    def _emission_to_dict(self, record: EmissionRecord) -> Dict:
        return {
            'id': record.id,
            'department': record.department,
            'product': record.product,
            'emission_type': record.emission_type,
            'activity_data': record.activity_data,
            'activity_unit': record.activity_unit,
            'emission_factor': record.emission_factor,
            'emission_value': record.emission_value,
            'emission_unit': record.emission_unit,
            'record_date': record.record_date.isoformat(),
            'record_month': record.record_month,
            'record_year': record.record_year,
            'scope': record.scope,
            'calculation_method': record.calculation_method,
            'verified': record.verified,
            'created_at': record.created_at.isoformat(),
        }
