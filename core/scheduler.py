from datetime import datetime, date
from typing import Optional, Dict, Any
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR

from config import settings
from utils import get_logger

logger = get_logger('scheduler')


class SchedulerManager:
    def __init__(self):
        self.scheduler = BackgroundScheduler(timezone='Asia/Shanghai')
        self.is_running = False
        self._setup_listeners()

    def _setup_listeners(self):
        def job_executed(event):
            logger.info(f"Job executed successfully: {event.job_id}")

        def job_error(event):
            logger.error(f"Job failed: {event.job_id}, error: {event.exception}")

        self.scheduler.add_listener(job_executed, EVENT_JOB_EXECUTED)
        self.scheduler.add_listener(job_error, EVENT_JOB_ERROR)

    def setup_jobs(self, system):
        if not settings.SCHEDULER_ENABLED:
            logger.info("Scheduler is disabled in settings")
            return

        self.scheduler.add_job(
            func=self._daily_data_collection,
            trigger=CronTrigger(
                hour=settings.DAILY_FETCH_HOUR,
                minute=0,
                timezone='Asia/Shanghai'
            ),
            args=[system],
            id='daily_data_collection',
            name='每日数据采集与核算',
            replace_existing=True,
        )
        logger.info(f"Added daily data collection job at {settings.DAILY_FETCH_HOUR}:00")

        weekday_map = {
            'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6
        }
        day_of_week = weekday_map.get(settings.WEEKLY_CHECK_DAY.lower(), 0)

        self.scheduler.add_job(
            func=self._weekly_performance_check,
            trigger=CronTrigger(
                day_of_week=day_of_week,
                hour=settings.WEEKLY_CHECK_HOUR,
                minute=0,
                timezone='Asia/Shanghai'
            ),
            args=[system],
            id='weekly_performance_check',
            name='每周绩效检查与预警',
            replace_existing=True,
        )
        logger.info(f"Added weekly performance check job on {settings.WEEKLY_CHECK_DAY} at {settings.WEEKLY_CHECK_HOUR}:00")

        self.scheduler.add_job(
            func=self._monthly_report_generation,
            trigger=CronTrigger(
                day=settings.MONTHLY_REPORT_DAY,
                hour=settings.MONTHLY_REPORT_HOUR,
                minute=0,
                timezone='Asia/Shanghai'
            ),
            args=[system],
            id='monthly_report_generation',
            name='每月碳排放分析月报生成',
            replace_existing=True,
        )
        logger.info(f"Added monthly report generation job on day {settings.MONTHLY_REPORT_DAY} at {settings.MONTHLY_REPORT_HOUR}:00")

        self.scheduler.add_job(
            func=self._daily_budget_check,
            trigger=CronTrigger(
                hour=10,
                minute=0,
                timezone='Asia/Shanghai'
            ),
            args=[system],
            id='daily_budget_check',
            name='每日预算检查',
            replace_existing=True,
        )
        logger.info("Added daily budget check job at 10:00")

    def _daily_data_collection(self, system):
        logger.info("Starting daily data collection job...")
        try:
            results = system.run_daily_collection()
            logger.info(f"Daily data collection completed: {results}")
        except Exception as e:
            logger.error(f"Daily data collection failed: {e}")

    def _weekly_performance_check(self, system):
        logger.info("Starting weekly performance check job...")
        try:
            warnings = system.run_weekly_check()
            logger.info(f"Weekly performance check completed: {len(warnings)} warnings generated")
        except Exception as e:
            logger.error(f"Weekly performance check failed: {e}")

    def _monthly_report_generation(self, system):
        logger.info("Starting monthly report generation job...")
        try:
            today = date.today()
            last_month = today.month - 1 if today.month > 1 else 12
            last_year = today.year if today.month > 1 else today.year - 1

            report = system.generate_monthly_report(last_year, last_month)
            logger.info(f"Monthly report generated for {last_year}-{last_month}: {report.get('report_code')}")
        except Exception as e:
            logger.error(f"Monthly report generation failed: {e}")

    def _daily_budget_check(self, system):
        logger.info("Starting daily budget check job...")
        try:
            budget_status = system.check_budget()
            if budget_status.get('warning_triggered'):
                logger.warning(f"Budget warning triggered: {budget_status.get('usage_rate', 0) * 100:.1f}% used")
            if budget_status.get('approval_frozen'):
                logger.critical("Budget approval frozen!")
        except Exception as e:
            logger.error(f"Daily budget check failed: {e}")

    def start(self):
        if self.is_running:
            logger.info("Scheduler is already running")
            return

        try:
            self.scheduler.start()
            self.is_running = True
            logger.info("Scheduler started successfully")

            jobs = self.scheduler.get_jobs()
            logger.info(f"Registered jobs: {len(jobs)}")
            for job in jobs:
                logger.info(f"  - {job.id}: {job.name}, next run: {job.next_run_time}")

        except Exception as e:
            logger.error(f"Failed to start scheduler: {e}")
            raise

    def stop(self):
        if not self.is_running:
            logger.info("Scheduler is not running")
            return

        try:
            self.scheduler.shutdown()
            self.is_running = False
            logger.info("Scheduler stopped successfully")
        except Exception as e:
            logger.error(f"Failed to stop scheduler: {e}")
            raise

    def run_job_now(self, job_id: str) -> Dict[str, Any]:
        job = self.scheduler.get_job(job_id)
        if not job:
            raise ValueError(f"Job not found: {job_id}")

        try:
            job.modify(next_run_time=datetime.now())
            logger.info(f"Job {job_id} triggered to run immediately")
            return {
                'job_id': job_id,
                'status': 'triggered',
                'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
            }
        except Exception as e:
            logger.error(f"Failed to trigger job {job_id}: {e}")
            raise

    def get_job_status(self, job_id: Optional[str] = None) -> Dict[str, Any]:
        if job_id:
            job = self.scheduler.get_job(job_id)
            if not job:
                raise ValueError(f"Job not found: {job_id}")
            return {
                'job_id': job.id,
                'name': job.name,
                'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
                'trigger': str(job.trigger),
                'pending': self.scheduler.get_job(job_id) is not None,
            }
        else:
            jobs = self.scheduler.get_jobs()
            return {
                'scheduler_running': self.is_running,
                'total_jobs': len(jobs),
                'jobs': [
                    {
                        'job_id': job.id,
                        'name': job.name,
                        'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
                        'trigger': str(job.trigger),
                    }
                    for job in jobs
                ]
            }

    def pause_job(self, job_id: str) -> Dict[str, Any]:
        job = self.scheduler.get_job(job_id)
        if not job:
            raise ValueError(f"Job not found: {job_id}")

        job.pause()
        logger.info(f"Job {job_id} paused")
        return {
            'job_id': job_id,
            'status': 'paused',
        }

    def resume_job(self, job_id: str) -> Dict[str, Any]:
        job = self.scheduler.get_job(job_id)
        if not job:
            raise ValueError(f"Job not found: {job_id}")

        job.resume()
        logger.info(f"Job {job_id} resumed")
        return {
            'job_id': job_id,
            'status': 'resumed',
            'next_run_time': job.next_run_time.isoformat() if job.next_run_time else None,
        }
