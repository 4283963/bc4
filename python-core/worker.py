import asyncio
import json
import os
import sys
import time
import logging
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(__file__))

from aerodynamics.flight_analyzer import FlightAnalyzer, AnalysisTimeoutError

Base = declarative_base()

LOG_DIR = os.path.join(os.path.dirname(__file__), '..', 'logs')
os.makedirs(LOG_DIR, exist_ok=True)

log_formatter = logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

file_handler = RotatingFileHandler(
    os.path.join(LOG_DIR, 'worker.log'),
    maxBytes=10*1024*1024,
    backupCount=5
)
file_handler.setFormatter(log_formatter)
file_handler.setLevel(logging.INFO)

console_handler = logging.StreamHandler()
console_handler.setFormatter(log_formatter)
console_handler.setLevel(logging.INFO)

logger = logging.getLogger('worker')
logger.addHandler(file_handler)
logger.addHandler(console_handler)
logger.setLevel(logging.INFO)


class FlightLogDB(Base):
    __tablename__ = 'flight_logs'
    
    id = Column(Integer, primary_key=True)
    flight_id = Column(String(36), unique=True, index=True)
    file_name = Column(String(255))
    file_size = Column(Float)
    file_path = Column(String(500))
    drone_id = Column(String(100))
    uploaded_at = Column(DateTime)
    status = Column(String(50), index=True)
    processed_at = Column(DateTime)
    progress = Column(Float, default=0.0)
    error_message = Column(Text)
    last_heartbeat = Column(DateTime)


class AnalysisResultDB(Base):
    __tablename__ = 'analysis_results'
    
    id = Column(Integer, primary_key=True)
    flight_id = Column(String(36), unique=True, index=True)
    drag_coefficient = Column(Float)
    critical_wind_speed = Column(Float)
    wind_level = Column(Integer)
    tilt_trend_data = Column(Text)
    drag_curve_data = Column(Text)
    analyzed_at = Column(DateTime)
    confidence = Column(Float)
    has_spatial_data = Column(Integer, default=0)
    altitude_bands = Column(Text)
    danger_zones = Column(Text)
    avoidance_map = Column(Text)
    flight_path = Column(Text)
    spatial_bounds = Column(Text)
    center_point = Column(Text)


def get_db_session():
    db_path = os.path.join(os.path.dirname(__file__), '..', 'database', 'drone_analysis.db')
    engine = create_engine(f'sqlite:///{db_path}', connect_args={'timeout': 30})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    return Session()


def update_flight_status(flight_id: str, status: str, progress: float = None, 
                        error_message: str = None):
    """更新飞行日志状态"""
    try:
        session = get_db_session()
        try:
            flight_log = session.query(FlightLogDB).filter_by(flight_id=flight_id).first()
            
            if flight_log:
                flight_log.status = status
                flight_log.last_heartbeat = datetime.now()
                
                if progress is not None:
                    flight_log.progress = progress
                
                if error_message:
                    flight_log.error_message = error_message
                
                if status in ['completed', 'failed', 'timeout', 'memory_error']:
                    flight_log.processed_at = datetime.now()
                
                session.commit()
                logger.info(f"Updated flight {flight_id} status: {status}, progress: {progress}%")
            else:
                logger.warning(f"Flight log not found for flight_id: {flight_id}")
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Failed to update flight status: {e}", exc_info=True)


def heartbeat_callback(flight_id: str, status: str, progress: float = None):
    """心跳回调函数，更新数据库状态"""
    try:
        status_map = {
            'parsing': 'processing',
            'extracting': 'processing',
            'cleaning': 'processing',
            'analyzing': 'processing',
            'processing': 'processing',
            'completed': 'completed',
            'failed': 'failed',
            'timeout': 'timeout',
            'memory_error': 'memory_error'
        }
        
        db_status = status_map.get(status, 'processing')
        update_flight_status(flight_id, db_status, progress)
    except Exception as e:
        logger.error(f"Heartbeat callback error: {e}", exc_info=True)


def recover_stuck_tasks():
    """恢复卡住的任务"""
    try:
        session = get_db_session()
        try:
            stuck_time = datetime.now() - pd.Timedelta(minutes=30).to_pytimedelta()
            stuck_tasks = session.query(FlightLogDB).filter(
                FlightLogDB.status.in_(['processing', 'queued']),
                FlightLogDB.last_heartbeat < stuck_time
            ).all()
            
            for task in stuck_tasks:
                logger.warning(f"Recovering stuck task: {task.flight_id}")
                task.status = 'failed'
                task.error_message = 'Task timed out - no heartbeat for 30 minutes'
                task.processed_at = datetime.now()
            
            session.commit()
            logger.info(f"Recovered {len(stuck_tasks)} stuck tasks")
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Failed to recover stuck tasks: {e}", exc_info=True)


async def analyze_and_save_result(flight_id: str, file_path: str, drone_id: str):
    """分析并保存结果"""
    logger.info(f"=" * 70)
    logger.info(f"Starting analysis for flight {flight_id}")
    logger.info(f"File: {file_path}")
    logger.info(f"Drone: {drone_id}")
    logger.info(f"=" * 70)
    
    update_flight_status(flight_id, 'processing', 0.0)
    
    try:
        analyzer = FlightAnalyzer()
        analyzer.set_heartbeat_callback(heartbeat_callback)
        
        result = analyzer.analyze_flight_log(file_path, flight_id=flight_id)
        
        session = get_db_session()
        try:
            existing = session.query(AnalysisResultDB).filter_by(flight_id=flight_id).first()
            if existing:
                session.delete(existing)
            
            spatial = result.get('spatial_analysis', {})
            has_spatial = spatial.get('has_gps', False) and spatial.get('has_altitude', False)
            
            import json
            db_result = AnalysisResultDB(
                flight_id=flight_id,
                drag_coefficient=result['drag_coefficient'],
                critical_wind_speed=result['critical_wind_speed'],
                wind_level=result['wind_level'],
                tilt_trend_data=result['tilt_trend_data'],
                drag_curve_data=result['drag_curve_data'],
                analyzed_at=datetime.now(),
                confidence=result['confidence'],
                has_spatial_data=1 if has_spatial else 0,
                altitude_bands=json.dumps(spatial.get('altitude_bands', []), ensure_ascii=False) if has_spatial else None,
                danger_zones=json.dumps(spatial.get('danger_zones', []), ensure_ascii=False) if has_spatial else None,
                avoidance_map=spatial.get('avoidance_map_json') if has_spatial else None,
                flight_path=json.dumps(spatial.get('flight_path', []), ensure_ascii=False) if has_spatial else None,
                spatial_bounds=json.dumps(spatial.get('bounds', {}), ensure_ascii=False) if has_spatial else None,
                center_point=json.dumps(spatial.get('center_point', {}), ensure_ascii=False) if has_spatial else None
            )
            
            session.add(db_result)
            session.commit()
            
            update_flight_status(flight_id, 'completed', 100.0)
            
            logger.info(f"=" * 70)
            logger.info(f"Analysis COMPLETED for flight {flight_id}")
            logger.info(f"  Cd: {result['drag_coefficient']:.4f}")
            logger.info(f"  Critical Wind Speed: {result['critical_wind_speed']:.1f} m/s")
            logger.info(f"  Wind Level: {result['wind_level']}")
            logger.info(f"  Confidence: {result['confidence']:.2%}")
            if has_spatial:
                logger.info(f"  Spatial Data: YES")
                logger.info(f"    Altitude Bands: {len(spatial.get('altitude_bands', []))}")
                logger.info(f"    Danger Zones: {len(spatial.get('danger_zones', []))}")
            else:
                logger.info(f"  Spatial Data: NO")
            logger.info(f"  Summary: {result['summary']}")
            logger.info(f"=" * 70)
            
            return {
                'flight_id': flight_id,
                'drag_coefficient': result['drag_coefficient'],
                'critical_wind_speed': result['critical_wind_speed'],
                'wind_level': result['wind_level'],
                'success': True
            }
        finally:
            session.close()
        
    except AnalysisTimeoutError as e:
        error_msg = f"Analysis timed out: {str(e)}"
        logger.error(error_msg, exc_info=True)
        update_flight_status(flight_id, 'timeout', None, error_msg)
        return {'flight_id': flight_id, 'success': False, 'error': error_msg, 'error_type': 'timeout'}
        
    except MemoryError as e:
        error_msg = f"Memory error during analysis: {str(e)}"
        logger.error(error_msg, exc_info=True)
        update_flight_status(flight_id, 'memory_error', None, error_msg)
        return {'flight_id': flight_id, 'success': False, 'error': error_msg, 'error_type': 'memory_error'}
        
    except Exception as e:
        error_msg = f"Analysis failed: {str(e)}\n{traceback.format_exc()}"
        logger.error(error_msg, exc_info=True)
        update_flight_status(flight_id, 'failed', None, error_msg)
        return {'flight_id': flight_id, 'success': False, 'error': error_msg, 'error_type': 'exception'}


def get_pending_flights():
    """获取待处理的飞行任务"""
    try:
        session = get_db_session()
        try:
            pending = session.query(FlightLogDB).filter(
                FlightLogDB.status.in_(['uploaded', 'queued', 'failed'])
            ).order_by(FlightLogDB.uploaded_at.asc()).all()
            
            return [(f.flight_id, f.file_path, f.drone_id) for f in pending]
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Failed to get pending flights: {e}", exc_info=True)
        return []


async def run_worker():
    """运行分析Worker"""
    logger.info("=" * 70)
    logger.info("Starting Python Analysis Worker")
    logger.info(f"Log directory: {LOG_DIR}")
    logger.info(f"Database: {os.path.join(os.path.dirname(__file__), '..', 'database', 'drone_analysis.db')}")
    logger.info("=" * 70)
    
    raw_dir = os.path.join(os.path.dirname(__file__), '..', 'data', 'raw')
    processed_files = set()
    
    recover_stuck_tasks()
    
    last_recovery_time = time.time()
    
    while True:
        try:
            current_time = time.time()
            if current_time - last_recovery_time > 300:
                recover_stuck_tasks()
                last_recovery_time = current_time
            
            pending_flights = get_pending_flights()
            
            if pending_flights:
                for flight_id, file_path, drone_id in pending_flights:
                    logger.info(f"Processing pending flight: {flight_id}")
                    
                    if os.path.exists(file_path):
                        result = await analyze_and_save_result(flight_id, file_path, drone_id)
                        
                        if result.get('success'):
                            logger.info(f"Successfully processed: {flight_id}")
                        else:
                            logger.error(f"Failed to process: {flight_id}, error: {result.get('error')}")
                    else:
                        logger.error(f"File not found for flight {flight_id}: {file_path}")
                        update_flight_status(flight_id, 'failed', None, f"File not found: {file_path}")
            
            if os.path.exists(raw_dir):
                files = os.listdir(raw_dir)
                for filename in files:
                    if filename.endswith(('.log', '.csv', '.txt', '.BIL')):
                        if filename not in processed_files:
                            logger.info(f"Found new file in directory: {filename}")
                            file_path = os.path.join(raw_dir, filename)
                            flight_id = filename.split('_')[0] if '_' in filename else filename.split('.')[0]
                            
                            update_flight_status(flight_id, 'processing', 0.0)
                            
                            result = await analyze_and_save_result(flight_id, file_path, "unknown")
                            processed_files.add(filename)
            
            await asyncio.sleep(5)
            
        except Exception as e:
            logger.error(f"Worker loop error: {e}", exc_info=True)
            await asyncio.sleep(10)


if __name__ == "__main__":
    try:
        import pandas as pd
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logger.info("\nWorker stopped by user")
    except Exception as e:
        logger.critical(f"Worker crashed: {e}", exc_info=True)
        sys.exit(1)
