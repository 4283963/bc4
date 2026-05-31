import numpy as np
import pandas as pd
import os
import sys
import gc
import logging
from typing import Dict, Any, Callable, Optional

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('log_parser')

MAX_MEMORY_MB = 2048
MAX_DATA_POINTS = 200000


def get_memory_usage_mb() -> float:
    """获取当前进程内存使用(MB)"""
    try:
        import psutil
        process = psutil.Process(os.getpid())
        return process.memory_info().rss / (1024 * 1024)
    except:
        return 0.0


def check_memory_limit() -> bool:
    """检查内存是否超过限制"""
    mem = get_memory_usage_mb()
    if mem > MAX_MEMORY_MB:
        logger.warning(f"Memory usage {mem:.1f}MB exceeds limit {MAX_MEMORY_MB}MB")
        return False
    return True


def detect_file_separator(file_path: str, sample_size: int = 100) -> str:
    """检测文件分隔符"""
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for _ in range(sample_size):
            line = f.readline()
            if not line:
                break
            line = line.strip()
            if not line or line.startswith('FMT,') or line.startswith('#'):
                continue
            if ',' in line:
                return ','
            elif '\t' in line:
                return '\t'
            elif ';' in line:
                return ';'
    return ','


def detect_header_lines(file_path: str, max_scan: int = 500) -> int:
    """检测表头行数"""
    header_count = 0
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        for _ in range(max_scan):
            line = f.readline()
            if not line:
                break
            line = line.strip()
            if not line:
                header_count += 1
                continue
            if (line.startswith('FMT,') or line.startswith('#') or 
                line.startswith('Unit') or line.startswith('name')):
                header_count += 1
            else:
                break
    return header_count


def estimate_rows_and_size(file_path: str) -> tuple:
    """估算文件行数和平均行大小"""
    file_size = os.path.getsize(file_path)
    total_lines = 0
    sample_lines = 0
    sample_bytes = 0
    
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        while True:
            line = f.readline()
            if not line:
                break
            total_lines += 1
            if sample_lines < 1000:
                sample_lines += 1
                sample_bytes += len(line.encode('utf-8'))
    
    avg_line_size = sample_bytes / max(sample_lines, 1) if sample_lines > 0 else 100
    estimated_rows = int(file_size / avg_line_size)
    
    return estimated_rows, file_size, avg_line_size


def parse_blackbox_log(file_path: str, 
                       progress_callback: Optional[Callable[[int, int], None]] = None,
                       max_rows: Optional[int] = None) -> pd.DataFrame:
    """
    解析飞控黑匣子日志文件，支持大文件分块读取
    
    Args:
        file_path: 日志文件路径
        progress_callback: 进度回调函数(processed_rows, total_rows)
        max_rows: 最大读取行数（用于限制内存）
        
    Returns:
        解析后的DataFrame
    """
    try:
        logger.info(f"Starting to parse log file: {file_path}")
        mem_before = get_memory_usage_mb()
        logger.info(f"Memory before parsing: {mem_before:.1f}MB")
        
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Log file not found: {file_path}")
        
        estimated_rows, file_size, avg_line_size = estimate_rows_and_size(file_path)
        logger.info(f"File size: {file_size/1024/1024:.1f}MB, estimated rows: {estimated_rows:,}")
        
        if estimated_rows > MAX_DATA_POINTS:
            downsample_rate = max(1, estimated_rows // MAX_DATA_POINTS)
            logger.info(f"Large file detected, will downsample by factor: {downsample_rate}")
        else:
            downsample_rate = 1
        
        sep = detect_file_separator(file_path)
        logger.info(f"Detected separator: '{sep}'")
        
        header_lines = detect_header_lines(file_path)
        logger.info(f"Header lines to skip: {header_lines}")
        
        usecols = None
        column_names = None
        
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            for _ in range(header_lines):
                f.readline()
            
            header_line = f.readline()
            if header_line:
                column_names = [c.strip() for c in header_line.split(sep)]
                logger.info(f"Detected columns: {len(column_names)}")
                
                needed_keywords = ['time', 'roll', 'pitch', 'yaw', 'acc', 'motor', 
                                   'lat', 'lon', 'lng', 'alt', 'gps', 'speed', 'sat']
                usecols = []
                for i, col in enumerate(column_names):
                    col_lower = col.lower()
                    if any(kw in col_lower for kw in needed_keywords):
                        usecols.append(i)
                
                if len(usecols) < 5:
                    usecols = None
                    logger.info("Not enough key columns detected, reading all columns")
                else:
                    logger.info(f"Will read {len(usecols)} relevant columns")
        
        chunk_size = min(100000, max(10000, estimated_rows // 20))
        logger.info(f"Using chunk size: {chunk_size:,}")
        
        dtypes = {}
        if column_names:
            for col in column_names:
                col_lower = col.lower()
                if any(kw in col_lower for kw in ['time', 'motor', 'roll', 'pitch', 'yaw', 'acc', 
                                                  'lat', 'lon', 'lng', 'alt', 'gps', 'speed', 'sat']):
                    dtypes[col] = np.float32
        
        chunks = []
        processed_rows = 0
        skip_counter = 0
        
        reader = pd.read_csv(
            file_path,
            sep=sep,
            skiprows=header_lines,
            usecols=usecols,
            dtype=dtypes,
            chunksize=chunk_size,
            on_bad_lines='skip',
            engine='c',
            low_memory=False
        )
        
        for i, chunk in enumerate(reader):
            if not check_memory_limit():
                logger.warning("Memory limit reached, stopping parse early")
                break
            
            if downsample_rate > 1:
                chunk = chunk.iloc[::downsample_rate].copy()
            
            processed_rows += len(chunk)
            chunks.append(chunk)
            
            if progress_callback:
                progress_callback(processed_rows, estimated_rows)
            
            if (i + 1) % 5 == 0:
                current_mem = get_memory_usage_mb()
                logger.info(f"Parsed {processed_rows:,} rows, memory: {current_mem:.1f}MB")
                gc.collect()
            
            if max_rows and processed_rows >= max_rows:
                logger.info(f"Reached max rows limit: {max_rows:,}")
                break
        
        if not chunks:
            logger.error("No data parsed from file")
            return pd.DataFrame()
        
        logger.info("Concatenating chunks...")
        df = pd.concat(chunks, ignore_index=True)
        del chunks
        gc.collect()
        
        df.columns = [c.strip() for c in df.columns]
        
        mem_after = get_memory_usage_mb()
        logger.info(f"Parsing complete. Rows: {len(df):,}, Memory: {mem_after:.1f}MB")
        logger.info(f"Memory increase: {mem_after - mem_before:.1f}MB")
        
        return df
        
    except MemoryError as e:
        logger.error(f"Memory error during parsing: {e}", exc_info=True)
        gc.collect()
        return pd.DataFrame()
    except Exception as e:
        logger.error(f"Error parsing log file: {e}", exc_info=True)
        return pd.DataFrame()


def extract_flight_data(df: pd.DataFrame, 
                       progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, np.ndarray]:
    """
    从解析的数据中提取关键飞行数据
    
    Args:
        df: 解析后的DataFrame
        progress_callback: 进度回调函数(step_name)
        
    Returns:
        包含姿态角、加速度、电机转速等数据的字典
    """
    result = {}
    
    try:
        if progress_callback:
            progress_callback("Extracting time data")
        
        time_col = None
        for col in df.columns:
            if 'time' in col.lower() or 'Time' in col:
                time_col = col
                break
        
        if time_col is not None:
            result['time'] = df[time_col].values.astype(np.float32)
        
        if progress_callback:
            progress_callback("Extracting attitude data")
        
        attitude_map = {
            'roll': ['ROLL', 'Roll', 'roll', 'Phi'],
            'pitch': ['PITCH', 'Pitch', 'pitch', 'Theta'],
            'yaw': ['YAW', 'Yaw', 'yaw', 'Psi']
        }
        
        for key, candidates in attitude_map.items():
            for col in candidates:
                if col in df.columns:
                    result[key] = df[col].values.astype(np.float32)
                    break
        
        if progress_callback:
            progress_callback("Extracting acceleration data")
        
        accel_map = {
            'acc_x': ['AccX', 'ACCX', 'ax', 'IMU_AccX'],
            'acc_y': ['AccY', 'ACCY', 'ay', 'IMU_AccY'],
            'acc_z': ['AccZ', 'ACCZ', 'az', 'IMU_AccZ']
        }
        
        for key, candidates in accel_map.items():
            for col in candidates:
                if col in df.columns:
                    result[key] = df[col].values.astype(np.float32)
                    break
        
        if progress_callback:
            progress_callback("Extracting motor data")
        
        motor_cols = []
        for col in df.columns:
            col_lower = col.lower()
            if col_lower.startswith('motor'):
                try:
                    result[col_lower] = df[col].values.astype(np.float32)
                    motor_cols.append(col_lower)
                except Exception as e:
                    logger.warning(f"Failed to extract {col}: {e}")
        
        result['motor_count'] = len(motor_cols)
        
        if progress_callback:
            progress_callback("Extracting GPS and altitude data")
        
        gps_map = {
            'latitude': ['Lat', 'LAT', 'latitude', 'GPS_Lat', 'GPS.Lat'],
            'longitude': ['Lon', 'LON', 'Lng', 'LNG', 'longitude', 'GPS_Lng', 'GPS.Lng'],
            'altitude': ['Alt', 'ALT', 'altitude', 'BaroAlt', 'baro_alt', 'GPS_Alt'],
            'ground_speed': ['GSpd', 'ground_speed', 'GPS_Spd', 'speed'],
            'gps_sats': ['NSats', 'sats', 'gps_sats', 'num_sat']
        }
        
        for key, candidates in gps_map.items():
            for col in candidates:
                if col in df.columns:
                    try:
                        result[key] = df[col].values.astype(np.float32)
                        break
                    except Exception as e:
                        logger.warning(f"Failed to extract {col}: {e}")
        
        result['has_gps'] = 'latitude' in result and 'longitude' in result
        result['has_altitude'] = 'altitude' in result
        
        total_size = 0
        for k, v in result.items():
            if isinstance(v, np.ndarray):
                total_size += v.nbytes
        
        gps_status = "GPS: " + ("YES" if result['has_gps'] else "NO")
        alt_status = "Altitude: " + ("YES" if result['has_altitude'] else "NO")
        logger.info(f"Extracted {len(result)} fields, {gps_status}, {alt_status}, total size: {total_size/1024/1024:.2f}MB")
        
        return result
        
    except Exception as e:
        logger.error(f"Error extracting flight data: {e}", exc_info=True)
        return result


def clean_flight_data(data: Dict[str, np.ndarray],
                     progress_callback: Optional[Callable[[str], None]] = None) -> Dict[str, np.ndarray]:
    """
    清洗飞行数据，去除异常值，使用内存高效的方法
    
    Args:
        data: 原始飞行数据
        progress_callback: 进度回调函数
        
    Returns:
        清洗后的数据
    """
    cleaned = {}
    
    try:
        for key, values in data.items():
            if not isinstance(values, np.ndarray) or values.dtype not in [np.float32, np.float64]:
                cleaned[key] = values
                continue
            
            if progress_callback:
                progress_callback(f"Cleaning {key}")
            
            values = np.nan_to_num(values, nan=0.0, posinf=0.0, neginf=0.0)
            
            if len(values) > 100:
                q1 = np.percentile(values, 1)
                q99 = np.percentile(values, 99)
                iqr = q99 - q1
                lower_bound = q1 - 3 * iqr
                upper_bound = q99 + 3 * iqr
                
                values = np.clip(values, lower_bound, upper_bound)
            
            cleaned[key] = values.astype(np.float32)
            
            if len(cleaned) % 3 == 0:
                gc.collect()
        
        return cleaned
        
    except Exception as e:
        logger.error(f"Error cleaning flight data: {e}", exc_info=True)
        return data
