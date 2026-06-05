from sqlalchemy import Column, Integer, String, Float, DateTime, Date, Boolean, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime, date

from .base import Base


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, index=True, nullable=False)
    manager = Column(String(100))
    manager_email = Column(String(200))
    description = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    raw_data = relationship("RawData", back_populates="department_rel", primaryjoin="Department.name == RawData.department", foreign_keys="RawData.department")
    emission_records = relationship("EmissionRecord", back_populates="department_rel", primaryjoin="Department.name == EmissionRecord.department", foreign_keys="EmissionRecord.department")
    targets = relationship("DepartmentTarget", back_populates="department_rel", primaryjoin="Department.name == DepartmentTarget.department", foreign_keys="DepartmentTarget.department")
    tasks = relationship("ReductionTask", back_populates="department_rel", primaryjoin="Department.name == ReductionTask.department", foreign_keys="ReductionTask.department")
    warnings = relationship("Warning", back_populates="department_rel", primaryjoin="Department.name == Warning.department", foreign_keys="Warning.department")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, index=True, nullable=False)
    code = Column(String(50), unique=True, index=True)
    category = Column(String(100))
    production_department = Column(String(50))
    carbon_footprint_baseline = Column(Float)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())

    emission_records = relationship("EmissionRecord", back_populates="product_rel", primaryjoin="Product.name == EmissionRecord.product", foreign_keys="EmissionRecord.product")


class DataSource(Base):
    __tablename__ = "data_sources"

    id = Column(Integer, primary_key=True, index=True)
    source_id = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(200), nullable=False)
    department = Column(String(50), nullable=False)
    data_type = Column(String(50), nullable=False)
    api_url = Column(String(500))
    db_connection = Column(String(500))
    file_path = Column(String(500))
    enabled = Column(Boolean, default=True)
    fetch_interval = Column(String(20), default='daily')
    last_fetch_time = Column(DateTime)
    last_fetch_status = Column(String(20))
    last_fetch_error = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    raw_data = relationship("RawData", back_populates="data_source_rel")


class EmissionFactorDB(Base):
    __tablename__ = "emission_factors"

    id = Column(Integer, primary_key=True, index=True)
    factor_type = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(100), nullable=False)
    factor = Column(Float, nullable=False)
    unit = Column(String(50), nullable=False)
    description = Column(Text)
    effective_date = Column(Date, default=date.today)
    expiry_date = Column(Date)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class RawData(Base):
    __tablename__ = "raw_data"

    id = Column(Integer, primary_key=True, index=True)
    data_source_id = Column(String(50), ForeignKey("data_sources.source_id"), nullable=False)
    department = Column(String(50), nullable=False)
    data_type = Column(String(50), nullable=False)
    value = Column(Float, nullable=False)
    unit = Column(String(50), nullable=False)
    data_date = Column(Date, nullable=False, index=True)
    product = Column(String(100))
    batch_no = Column(String(100))
    data_metadata = Column(JSON)
    source_timestamp = Column(DateTime)
    fetch_timestamp = Column(DateTime, default=func.now())
    is_processed = Column(Boolean, default=False, index=True)
    processed_at = Column(DateTime)

    data_source_rel = relationship("DataSource", back_populates="raw_data")
    department_rel = relationship("Department", back_populates="raw_data", primaryjoin="RawData.department == Department.name", foreign_keys="[RawData.department]")
    emission_records = relationship("EmissionRecord", back_populates="raw_data_rel")


class EmissionRecord(Base):
    __tablename__ = "emission_records"

    id = Column(Integer, primary_key=True, index=True)
    raw_data_id = Column(Integer, ForeignKey("raw_data.id"))
    department = Column(String(50), nullable=False, index=True)
    product = Column(String(100), index=True)
    emission_type = Column(String(50), nullable=False, index=True)
    activity_data = Column(Float, nullable=False)
    activity_unit = Column(String(50), nullable=False)
    emission_factor = Column(Float, nullable=False)
    emission_value = Column(Float, nullable=False)
    emission_unit = Column(String(20), default='tCO₂')
    record_date = Column(Date, nullable=False, index=True)
    record_month = Column(Integer, index=True)
    record_year = Column(Integer, index=True)
    scope = Column(String(20))
    calculation_method = Column(String(100))
    verified = Column(Boolean, default=False)
    verified_by = Column(String(100))
    verified_at = Column(DateTime)
    created_at = Column(DateTime, default=func.now())

    raw_data_rel = relationship("RawData", back_populates="emission_records")
    department_rel = relationship("Department", back_populates="emission_records", primaryjoin="EmissionRecord.department == Department.name", foreign_keys="[EmissionRecord.department]")
    product_rel = relationship("Product", back_populates="emission_records", primaryjoin="EmissionRecord.product == Product.name", foreign_keys="[EmissionRecord.product]")


class DepartmentTarget(Base):
    __tablename__ = "department_targets"

    id = Column(Integer, primary_key=True, index=True)
    department = Column(String(50), nullable=False, index=True)
    target_year = Column(Integer, nullable=False, index=True)
    baseline_emission = Column(Float, nullable=False)
    target_reduction_rate = Column(Float, nullable=False)
    target_emission = Column(Float, nullable=False)
    actual_emission = Column(Float, default=0.0)
    achieved_rate = Column(Float, default=0.0)
    unit = Column(String(20), default='tCO₂')
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    department_rel = relationship("Department", back_populates="targets", primaryjoin="DepartmentTarget.department == Department.name", foreign_keys="[DepartmentTarget.department]")


class ReductionTask(Base):
    __tablename__ = "reduction_tasks"

    id = Column(Integer, primary_key=True, index=True)
    task_code = Column(String(50), unique=True, index=True, nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text)
    department = Column(String(50), nullable=False, index=True)
    assignee = Column(String(100), nullable=False)
    assignee_email = Column(String(200))
    status = Column(String(20), default='pending', index=True)
    priority = Column(String(20), default='medium')
    warning_id = Column(Integer, ForeignKey("warnings.id"))
    expected_reduction = Column(Float)
    actual_reduction = Column(Float)
    deadline = Column(Date)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    verified_at = Column(DateTime)
    verification_result = Column(String(200))
    comments = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    department_rel = relationship("Department", back_populates="tasks", primaryjoin="ReductionTask.department == Department.name", foreign_keys="[ReductionTask.department]")
    warning_rel = relationship("Warning", back_populates="tasks")


class Warning(Base):
    __tablename__ = "warnings"

    id = Column(Integer, primary_key=True, index=True)
    warning_code = Column(String(50), unique=True, index=True, nullable=False)
    warning_type = Column(String(50), nullable=False, index=True)
    department = Column(String(50), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    message = Column(Text)
    severity = Column(String(20), default='warning')
    threshold = Column(Float)
    actual_value = Column(Float)
    deviation = Column(Float)
    consecutive_weeks = Column(Integer)
    status = Column(String(20), default='active', index=True)
    acknowledged = Column(Boolean, default=False)
    acknowledged_by = Column(String(100))
    acknowledged_at = Column(DateTime)
    resolved_at = Column(DateTime)
    created_at = Column(DateTime, default=func.now())

    department_rel = relationship("Department", back_populates="warnings", primaryjoin="Warning.department == Department.name", foreign_keys="[Warning.department]")
    tasks = relationship("ReductionTask", back_populates="warning_rel")


class SimulationScenario(Base):
    __tablename__ = "simulation_scenarios"

    id = Column(Integer, primary_key=True, index=True)
    scenario_code = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text)
    created_by = Column(String(100))
    parameters = Column(JSON, nullable=False)
    baseline_emission = Column(Float)
    predicted_emission = Column(Float)
    expected_reduction = Column(Float)
    reduction_rate = Column(Float)
    status = Column(String(20), default='draft')
    chart_data = Column(JSON)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class MonthlyReport(Base):
    __tablename__ = "monthly_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_code = Column(String(50), unique=True, index=True, nullable=False)
    report_year = Column(Integer, nullable=False, index=True)
    report_month = Column(Integer, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    summary = Column(Text)
    total_emission = Column(Float)
    department_data = Column(JSON)
    product_data = Column(JSON)
    trend_data = Column(JSON)
    task_completion_rate = Column(Float)
    total_savings = Column(Float)
    pdf_path = Column(String(500))
    excel_path = Column(String(500))
    generated_by = Column(String(100))
    created_at = Column(DateTime, default=func.now())


class BudgetControl(Base):
    __tablename__ = "budget_control"

    id = Column(Integer, primary_key=True, index=True)
    budget_year = Column(Integer, nullable=False, unique=True, index=True)
    total_budget = Column(Float, nullable=False)
    used_budget = Column(Float, default=0.0)
    remaining_budget = Column(Float)
    warning_threshold = Column(Float, default=0.80)
    warning_triggered = Column(Boolean, default=False)
    warning_triggered_at = Column(DateTime)
    approval_frozen = Column(Boolean, default=False)
    approval_frozen_at = Column(DateTime)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class ProjectApproval(Base):
    __tablename__ = "project_approvals"

    id = Column(Integer, primary_key=True, index=True)
    project_code = Column(String(50), unique=True, index=True, nullable=False)
    project_name = Column(String(200), nullable=False)
    department = Column(String(50), nullable=False)
    estimated_emission = Column(Float, nullable=False)
    estimated_cost = Column(Float)
    description = Column(Text)
    status = Column(String(20), default='pending', index=True)
    is_high_emission = Column(Boolean, default=False)
    frozen_reason = Column(String(500))
    approved_by = Column(String(100))
    approved_at = Column(DateTime)
    rejected_by = Column(String(100))
    rejected_at = Column(DateTime)
    rejection_reason = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id = Column(Integer, primary_key=True, index=True)
    operation_type = Column(String(50), nullable=False, index=True)
    module = Column(String(50), index=True)
    department = Column(String(50), index=True)
    emission_type = Column(String(50), index=True)
    operator = Column(String(100))
    operation_detail = Column(Text)
    record_ids = Column(JSON)
    start_date = Column(Date, index=True)
    end_date = Column(Date, index=True)
    export_format = Column(String(20))
    export_path = Column(String(500))
    ip_address = Column(String(50))
    user_agent = Column(String(500))
    status = Column(String(20), default='success')
    error_message = Column(Text)
    created_at = Column(DateTime, default=func.now(), index=True)
