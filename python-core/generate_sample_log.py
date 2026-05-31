import numpy as np
import pandas as pd
import os


def generate_sample_flight_log(output_path: str, num_rows: int = 50000, include_gps: bool = True):
    """
    生成示例无人机飞行日志数据
    
    Args:
        output_path: 输出文件路径
        num_rows: 数据行数
        include_gps: 是否包含GPS数据
    """
    print(f"Generating sample flight log with {num_rows} rows...")
    
    time_ms = np.arange(0, num_rows) * 20
    
    base_roll = np.random.normal(0, 5, num_rows)
    base_pitch = np.random.normal(0, 5, num_rows)
    base_yaw = np.cumsum(np.random.normal(0, 0.5, num_rows))
    
    wind_effect = np.zeros(num_rows)
    wind_start = int(num_rows * 0.3)
    wind_end = int(num_rows * 0.7)
    wind_effect[wind_start:wind_end] = np.sin(np.linspace(0, 4*np.pi, wind_end-wind_start)) * 10
    
    roll = base_roll + wind_effect * 0.3
    pitch = base_pitch + wind_effect * 0.2
    yaw = base_yaw
    
    acc_x = np.random.normal(0, 0.5, num_rows) + wind_effect * 0.05
    acc_y = np.random.normal(0, 0.5, num_rows) + wind_effect * 0.03
    acc_z = np.random.normal(9.81, 0.3, num_rows)
    
    motor_base = 1500
    motor1 = motor_base + np.random.normal(0, 50, num_rows) + wind_effect * 2
    motor2 = motor_base + np.random.normal(0, 50, num_rows) - wind_effect * 2
    motor3 = motor_base + np.random.normal(0, 50, num_rows) + wind_effect * 1.5
    motor4 = motor_base + np.random.normal(0, 50, num_rows) - wind_effect * 1.5
    
    data = {
        'TimeUS': time_ms * 1000,
        'Roll': roll,
        'Pitch': pitch,
        'Yaw': yaw,
        'AccX': acc_x,
        'AccY': acc_y,
        'AccZ': acc_z,
        'Motor1': motor1.astype(int),
        'Motor2': motor2.astype(int),
        'Motor3': motor3.astype(int),
        'Motor4': motor4.astype(int),
    }
    
    if include_gps:
        print("Adding GPS and altitude data...")
        
        start_lat = 39.9042
        start_lon = 116.4074
        start_alt = 50.0
        
        lat = start_lat + np.cumsum(np.random.normal(0, 0.00001, num_rows))
        lon = start_lon + np.cumsum(np.random.normal(0, 0.00001, num_rows))
        
        altitude = np.full(num_rows, start_alt)
        climb_start = int(num_rows * 0.1)
        climb_end = int(num_rows * 0.25)
        altitude[climb_start:climb_end] += np.linspace(0, 80, climb_end - climb_start)
        altitude[climb_end:] += 80
        
        valley_start = int(num_rows * 0.35)
        valley_end = int(num_rows * 0.55)
        altitude[valley_start:valley_end] -= np.sin(np.linspace(0, np.pi, valley_end - valley_start)) * 40
        
        altitude += np.random.normal(0, 1.0, num_rows)
        
        data['Lat'] = lat
        data['Lon'] = lon
        data['Alt'] = altitude
        
        print(f"  GPS coordinates: {start_lat:.4f}, {start_lon:.4f}")
        print(f"  Altitude range: {altitude.min():.1f}m to {altitude.max():.1f}m")
    
    df = pd.DataFrame(data)
    
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    df.to_csv(output_path, index=False)
    
    print(f"Sample log saved to {output_path}")
    print(f"  - Time range: {time_ms[0]/1000:.1f}s to {time_ms[-1]/1000:.1f}s")
    print(f"  - Roll range: {roll.min():.1f}° to {roll.max():.1f}°")
    print(f"  - Max motor output: {df[['Motor1','Motor2','Motor3','Motor4']].max().max()}")
    print(f"  - File size: {os.path.getsize(output_path)/1024/1024:.1f} MB")
    
    return output_path


if __name__ == "__main__":
    output_file = os.path.join(os.path.dirname(__file__), '..', 'data', 'raw', 'sample_flight_log.csv')
    generate_sample_flight_log(output_file, num_rows=50000, include_gps=True)
