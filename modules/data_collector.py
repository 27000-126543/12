import os
import json
import random
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd

from config import settings, DataSourceConfig
from models import get_db, RawData, DataSource
from utils import (
    get_logger,
    parse_date_safe,
    convert_to_float,
    batch_process,
    DataSourceError,
    generate_code,
)

logger = get_logger('data_collector')


class DataCollector:
    UNIT_MAPPING = {
        'electricity': 'MWh',
        'coal': 't',
        'natural_gas': '1000m³',
        'gasoline': 't',
        'diesel': 't',
        'transport_road': '1000t·km',
        'transport_rail': '1000t·km',
        'transport_water': '1000t·km',
        'steam': 't',
        'water_treatment': 'm³',
        'waste_incineration': 't',
    }

    def __init__(self, use_mock_data: bool = True):
        self.use_mock_data = use_mock_data
        self.max_workers = 10
        self.batch_size = 500

    def initialize_data_sources(self) -> None:
        with get_db() as db:
            existing_ids = {ds.source_id for ds in db.query(DataSource.source_id).all()}
            for config in settings.DATA_SOURCES:
                if config.source_id not in existing_ids:
                    ds = DataSource(
                        source_id=config.source_id,
                        name=config.name,
                        department=config.department,
                        data_type=config.data_type,
                        api_url=config.api_url,
                        db_connection=config.db_connection,
                        file_path=config.file_path,
                        enabled=config.enabled,
                        fetch_interval=config.fetch_interval,
                    )
                    db.add(ds)
                    logger.info(f"Created data source: {config.source_id}")
            db.commit()
        logger.info("Data sources initialized")

    def fetch_all_sources(self, target_date: Optional[date] = None) -> Dict[str, int]:
        if target_date is None:
            target_date = date.today() - timedelta(days=1)

        with get_db() as db:
            sources = db.query(DataSource).filter(DataSource.enabled == True).all()

        results = {'success': 0, 'failed': 0, 'total_records': 0}

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_source = {
                executor.submit(self._fetch_single_source, source, target_date): source
                for source in sources
            }

            for future in as_completed(future_to_source):
                source = future_to_source[future]
                try:
                    record_count = future.result()
                    results['success'] += 1
                    results['total_records'] += record_count
                    logger.info(f"Successfully fetched {record_count} records from {source.source_id}")
                except Exception as e:
                    results['failed'] += 1
                    logger.error(f"Failed to fetch from {source.source_id}: {e}")
                    self._update_source_status(source.source_id, 'failed', str(e))

        logger.info(f"Fetch complete: {results['success']} succeeded, {results['failed']} failed, {results['total_records']} records")
        return results

    def _fetch_single_source(self, source: DataSource, target_date: date) -> int:
        try:
            raw_data_list = self._fetch_data(source, target_date)

            if not raw_data_list:
                logger.warning(f"No data returned from {source.source_id} for {target_date}")
                self._update_source_status(source.source_id, 'success')
                return 0

            records = self._process_raw_data(raw_data_list, source, target_date)
            self._save_raw_data(records)
            self._update_source_status(source.source_id, 'success')

            return len(records)

        except Exception as e:
            logger.error(f"Error fetching from {source.source_id}: {e}")
            raise DataSourceError(f"Fetch failed: {e}", source_id=source.source_id)

    def _fetch_data(self, source: DataSource, target_date: date) -> List[Dict]:
        if self.use_mock_data:
            return self._generate_mock_data(source, target_date)
        else:
            return self._fetch_from_external_source(source, target_date)

    def _generate_mock_data(self, source: DataSource, target_date: date) -> List[Dict]:
        data = []
        base_values = {
            'electricity': (50, 200),
            'coal': (10, 50),
            'natural_gas': (5, 30),
            'diesel': (5, 25),
            'transport_road': (100, 500),
            'steam': (20, 100),
            'water_treatment': (500, 2000),
            'waste_incineration': (2, 10),
        }

        min_val, max_val = base_values.get(source.data_type, (10, 100))

        products = settings.PRODUCTS if source.department == '生产部' else [None]

        for product in products:
            value = random.uniform(min_val, max_val)
            day_variation = random.uniform(0.8, 1.2)
            final_value = round(value * day_variation, 4)

            record = {
                'value': final_value,
                'unit': self.UNIT_MAPPING.get(source.data_type, 'unit'),
                'product': product,
                'batch_no': generate_code('BATCH') if product else None,
                'data_metadata': {
                    'shift': random.choice(['早班', '中班', '晚班']) if source.department == '生产部' else None,
                    'equipment_id': f'EQ-{random.randint(100, 999)}',
                    'operator': f'OP{random.randint(1000, 9999)}',
                },
                'source_timestamp': datetime.combine(target_date, datetime.min.time()),
            }
            data.append(record)

        return data

    def _fetch_from_external_source(self, source: DataSource, target_date: date) -> List[Dict]:
        if source.api_url:
            return self._fetch_from_api(source, target_date)
        elif source.db_connection:
            return self._fetch_from_database(source, target_date)
        elif source.file_path:
            return self._fetch_from_file(source, target_date)
        else:
            raise DataSourceError("No fetch method configured", source_id=source.source_id)

    def _fetch_from_api(self, source: DataSource, target_date: date) -> List[Dict]:
        import requests
        try:
            params = {'date': target_date.isoformat(), 'source_id': source.source_id}
            response = requests.get(source.api_url, params=params, timeout=30)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            raise DataSourceError(f"API fetch failed: {e}", source_id=source.source_id)

    def _fetch_from_database(self, source: DataSource, target_date: date) -> List[Dict]:
        from sqlalchemy import create_engine, text
        try:
            engine = create_engine(source.db_connection)
            query = text(f"""
                SELECT value, unit, product, batch_no, source_timestamp
                FROM source_table
                WHERE data_date = :target_date AND source_id = :source_id
            """)
            with engine.connect() as conn:
                result = conn.execute(query, {'target_date': target_date, 'source_id': source.source_id})
                return [dict(row) for row in result.mappings()]
        except Exception as e:
            raise DataSourceError(f"Database fetch failed: {e}", source_id=source.source_id)

    def _fetch_from_file(self, source: DataSource, target_date: date) -> List[Dict]:
        try:
            file_path = source.file_path
            if '{date}' in file_path:
                file_path = file_path.format(date=target_date.strftime('%Y%m%d'))

            if not os.path.exists(file_path):
                logger.warning(f"File not found: {file_path}, using mock data")
                return self._generate_mock_data(source, target_date)

            if file_path.endswith('.csv'):
                df = pd.read_csv(file_path, encoding='utf-8-sig')
            elif file_path.endswith('.xlsx'):
                df = pd.read_excel(file_path)
            elif file_path.endswith('.json'):
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                df = pd.DataFrame(data)
            else:
                raise DataSourceError(f"Unsupported file format: {file_path}", source_id=source.source_id)

            if 'data_date' in df.columns:
                target_date_str = target_date.strftime('%Y-%m-%d')
                df['data_date'] = pd.to_datetime(df['data_date']).dt.strftime('%Y-%m-%d')
                df = df[df['data_date'] == target_date_str]

            if df.empty:
                logger.info(f"No data found for {target_date} in {file_path}")
                return []

            records = df.to_dict('records')
            logger.info(f"Fetched {len(records)} records from {file_path} for {target_date}")
            return records
        except Exception as e:
            logger.warning(f"File fetch failed for {source.source_id}: {e}, using mock data")
            return self._generate_mock_data(source, target_date)

    def batch_import_from_file(self, source_id: str, start_date: date, end_date: date = None) -> Dict:
        if end_date is None:
            end_date = date.today()

        with get_db() as db:
            source = db.query(DataSource).filter(DataSource.source_id == source_id).first()
            if not source or not source.file_path:
                raise DataSourceError(f"Data source not found or no file configured: {source_id}")

            file_path = source.file_path
            if not os.path.exists(file_path):
                raise DataSourceError(f"File not found: {file_path}")

            try:
                if file_path.endswith('.csv'):
                    df = pd.read_csv(file_path, encoding='utf-8-sig')
                elif file_path.endswith('.xlsx'):
                    df = pd.read_excel(file_path)
                else:
                    raise DataSourceError(f"Unsupported file format: {file_path}")

                if 'data_date' in df.columns:
                    df['data_date'] = pd.to_datetime(df['data_date']).dt.date
                    mask = (df['data_date'] >= start_date) & (df['data_date'] <= end_date)
                    df = df[mask]

                if df.empty:
                    return {'imported': 0, 'total': 0, 'message': 'No data in date range'}

                records = []
                for _, row in df.iterrows():
                    try:
                        row_data = row.to_dict()
                        data_date = row_data.get('data_date')
                        if isinstance(data_date, pd.Timestamp):
                            data_date = data_date.date()

                        record = RawData(
                            data_source_id=source.source_id,
                            department=source.department,
                            data_type=source.data_type,
                            value=convert_to_float(row_data.get('value')),
                            unit=row_data.get('unit', self.UNIT_MAPPING.get(source.data_type, 'unit')),
                            data_date=data_date if isinstance(data_date, date) else parse_date_safe(data_date),
                            product=row_data.get('product'),
                            batch_no=row_data.get('batch_no'),
                            data_metadata={k: v for k, v in row_data.items()
                                         if k not in ['data_date', 'value', 'unit', 'product', 'batch_no']},
                            source_timestamp=parse_date_safe(row_data.get('source_timestamp')),
                            is_processed=False,
                        )
                        records.append(record)
                    except Exception as e:
                        logger.warning(f"Skipping row: {e}")
                        continue

                self._save_raw_data(records)
                logger.info(f"Imported {len(records)} records from {file_path}")
                return {'imported': len(records), 'total': len(df), 'file_path': file_path}

            except Exception as e:
                raise DataSourceError(f"Batch import failed: {e}", source_id=source_id)

    def _process_raw_data(self, raw_data: List[Dict], source: DataSource, target_date: date) -> List[RawData]:
        records = []
        standard_fields = {'value', 'unit', 'data_date', 'product', 'batch_no', 'data_metadata', 'source_timestamp'}

        for item in raw_data:
            try:
                item_data_date = item.get('data_date')
                if item_data_date:
                    parsed_date = parse_date_safe(item_data_date)
                    if parsed_date:
                        data_date = parsed_date
                    else:
                        data_date = target_date
                else:
                    data_date = target_date

                metadata = item.get('data_metadata', {})
                if not isinstance(metadata, dict):
                    metadata = {}

                extra_fields = {k: v for k, v in item.items() if k not in standard_fields and v is not None}
                if extra_fields:
                    metadata.update(extra_fields)

                source_ts = item.get('source_timestamp')
                if isinstance(source_ts, str):
                    source_ts = parse_date_safe(source_ts, fmt='%Y-%m-%d %H:%M:%S')
                elif isinstance(source_ts, pd.Timestamp):
                    source_ts = source_ts.to_pydatetime()

                record = RawData(
                    data_source_id=source.source_id,
                    department=source.department,
                    data_type=source.data_type,
                    value=convert_to_float(item.get('value')),
                    unit=item.get('unit', self.UNIT_MAPPING.get(source.data_type, 'unit')),
                    data_date=data_date,
                    product=item.get('product'),
                    batch_no=item.get('batch_no'),
                    data_metadata=metadata if metadata else None,
                    source_timestamp=source_ts,
                    is_processed=False,
                )
                records.append(record)
            except Exception as e:
                logger.warning(f"Skipping invalid record from {source.source_id}: {e}")
                continue

        return records

    def _save_raw_data(self, records: List[RawData]) -> None:
        def save_batch(batch):
            with get_db() as db:
                db.bulk_save_objects(batch)
                db.commit()
            return batch

        if records:
            batch_process(records, save_batch, self.batch_size)
            logger.info(f"Saved {len(records)} raw data records")

    def _update_source_status(self, source_id: str, status: str, error: Optional[str] = None) -> None:
        with get_db() as db:
            source = db.query(DataSource).filter(DataSource.source_id == source_id).first()
            if source:
                source.last_fetch_time = datetime.now()
                source.last_fetch_status = status
                source.last_fetch_error = error
                db.commit()

    def get_pending_raw_data(self, limit: int = 10000) -> List[RawData]:
        with get_db() as db:
            return db.query(RawData).filter(
                RawData.is_processed == False
            ).order_by(RawData.data_date).limit(limit).all()

    def mark_as_processed(self, raw_data_ids: List[int]) -> None:
        if not raw_data_ids:
            return

        def update_batch(batch_ids):
            with get_db() as db:
                db.query(RawData).filter(
                    RawData.id.in_(batch_ids)
                ).update({
                    RawData.is_processed: True,
                    RawData.processed_at: datetime.now()
                }, synchronize_session=False)
                db.commit()
            return batch_ids

        batch_process(raw_data_ids, update_batch, self.batch_size)
        logger.info(f"Marked {len(raw_data_ids)} records as processed")

    def backfill_historical_data(self, start_date: date, end_date: date) -> Dict[str, int]:
        total_records = 0
        current_date = start_date
        while current_date <= end_date:
            logger.info(f"Backfilling data for {current_date}")
            results = self.fetch_all_sources(current_date)
            total_records += results['total_records']
            current_date += timedelta(days=1)

        logger.info(f"Backfill complete: {total_records} total records")
        return {'total_records': total_records}
