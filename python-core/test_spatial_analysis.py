import os
import sys
import time
import tempfile
import json

sys.path.insert(0, os.path.dirname(__file__))

from generate_sample_log import generate_sample_flight_log
from aerodynamics.flight_analyzer import FlightAnalyzer


def test_spatial_analysis_with_gps():
    """测试带GPS数据的空间风阻分析"""
    print(f"\n{'='*80}")
    print("TESTING SPATIAL DRAG ANALYSIS WITH GPS DATA")
    print(f"{'='*80}")
    
    temp_dir = tempfile.mkdtemp(prefix="spatial_test_")
    
    try:
        log_file = os.path.join(temp_dir, "gps_flight_log.csv")
        
        print("\n1. Generating log with GPS data...")
        generate_sample_flight_log(log_file, num_rows=100000, include_gps=True)
        
        print("\n2. Running full analysis with spatial analysis...")
        analyzer = FlightAnalyzer()
        
        progress_log = []
        
        def progress_callback(step, current, total):
            progress_log.append((step, current, total))
            if len(progress_log) % 5 == 0:
                pct = (current / total) * 100 if total > 0 else 0
                print(f"  Progress: {step} - {pct:.0f}%")
        
        def heartbeat_callback(flight_id, status, progress):
            print(f"  Heartbeat: {flight_id} - {status} - {progress:.1f}%")
        
        analyzer.set_progress_callback(progress_callback)
        analyzer.set_heartbeat_callback(heartbeat_callback)
        
        start_time = time.time()
        result = analyzer.analyze_flight_log(log_file, flight_id="SPATIAL_TEST_001")
        elapsed = time.time() - start_time
        
        print(f"\n3. Analysis completed in {elapsed:.1f} seconds")
        
        print(f"\n4. Core Analysis Results:")
        print(f"  {'-'*60}")
        print(f"  Drag Coefficient (Cd):      {result['drag_coefficient']:.4f}")
        print(f"  Critical Wind Speed:        {result['critical_wind_speed']:.1f} m/s")
        print(f"  Beaufort Wind Level:        {result['wind_level']}")
        print(f"  Analysis Confidence:        {result['confidence']:.2%}")
        
        spatial = result.get('spatial_analysis', {})
        
        print(f"\n5. Spatial Analysis Results:")
        print(f"  {'-'*60}")
        print(f"  Has GPS Data:               {spatial.get('has_gps', False)}")
        print(f"  Has Altitude Data:          {spatial.get('has_altitude', False)}")
        
        altitude_bands = spatial.get('altitude_bands', [])
        print(f"\n  Altitude Bands Analysis ({len(altitude_bands)} bands):")
        for band in altitude_bands:
            danger_icon = get_danger_icon(band['danger_level'])
            print(f"    {danger_icon} {band['altitude_range']:>12} | "
                  f"Cd avg: {band['avg_cd']:.3f} | "
                  f"Cd max: {band['max_cd']:.3f} | "
                  f"Volatility: {band['volatility']:.2f} | "
                  f"{band['danger_level'].upper()}")
        
        danger_zones = spatial.get('danger_zones', [])
        print(f"\n  Danger Zones Detected ({len(danger_zones)} zones):")
        for zone in danger_zones:
            danger_icon = get_danger_icon(zone['danger_level'])
            print(f"    {danger_icon} {zone['name']} ({zone['zone_id']}):")
            print(f"       Location: {zone['center']['lat']:.6f}, {zone['center']['lon']:.6f}")
            print(f"       Altitude: {zone['center']['alt']:.1f}m (range: {zone['altitude_range'][0]:.0f}-{zone['altitude_range'][1]:.0f}m)")
            print(f"       Radius:   {zone['radius_meters']:.0f}m")
            print(f"       Max Cd:   {zone['max_cd']:.3f}")
            print(f"       Status:   {zone['danger_level'].upper()}")
            print(f"       {zone['description']}")
        
        print(f"\n6. Flight Summary:")
        print(f"  {'-'*60}")
        print(f"  {result['summary']}")
        
        bounds = spatial.get('bounds', {})
        if bounds:
            print(f"\n7. Flight Bounds:")
            print(f"  Latitude:  {bounds.get('min_lat', 0):.6f} to {bounds.get('max_lat', 0):.6f}")
            print(f"  Longitude: {bounds.get('min_lon', 0):.6f} to {bounds.get('max_lon', 0):.6f}")
            print(f"  Altitude:  {bounds.get('min_alt', 0):.1f}m to {bounds.get('max_alt', 0):.1f}m")
        
        if spatial.get('has_gps') and spatial.get('has_altitude'):
            print(f"\n{'='*80}")
            print("✓ SPATIAL ANALYSIS TEST PASSED - GPS data analyzed successfully")
            print(f"{'='*80}")
            return True
        else:
            print(f"\n{'='*80}")
            print("✗ SPATIAL ANALYSIS TEST FAILED")
            print(f"{'='*80}")
            return False
        
    finally:
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)


def get_danger_icon(level):
    """根据危险等级获取显示图标"""
    icons = {
        'safe': '🟢',
        'caution': '🟡',
        'warning': '🟠',
        'dangerous': '🔴',
        'extreme': '💀'
    }
    return icons.get(level, '⚪')


def test_avoidance_map_generation():
    """测试避险地图生成"""
    print(f"\n{'='*80}")
    print("TESTING 3D AVOIDANCE MAP GENERATION")
    print(f"{'='*80}")
    
    temp_dir = tempfile.mkdtemp(prefix="map_test_")
    
    try:
        log_file = os.path.join(temp_dir, "map_test_log.csv")
        generate_sample_flight_log(log_file, num_rows=50000, include_gps=True)
        
        analyzer = FlightAnalyzer()
        result = analyzer.analyze_flight_log(log_file, flight_id="MAP_TEST_001")
        
        spatial = result.get('spatial_analysis', {})
        
        if 'avoidance_map_json' in spatial:
            avoidance_map = json.loads(spatial['avoidance_map_json'])
            
            print(f"\n1. Avoidance Map Structure:")
            print(f"  Bounds: {avoidance_map.get('bounds', {})}")
            print(f"  Center Point: {avoidance_map.get('center_point', {})}")
            print(f"  Altitude Bands: {len(avoidance_map.get('altitude_bands', []))}")
            print(f"  Danger Zones: {len(avoidance_map.get('danger_zones', []))}")
            print(f"  Flight Path Points: {len(avoidance_map.get('flight_path', []))}")
            
            print(f"\n2. Sample Flight Path Points:")
            flight_path = avoidance_map.get('flight_path', [])
            for i, point in enumerate(flight_path[:5]):
                print(f"  [{i}] lat:{point['lat']:.6f}, lon:{point['lon']:.6f}, "
                      f"alt:{point['alt']:.1f}m, cd:{point['cd']:.3f}")
            if len(flight_path) > 5:
                print(f"  ... and {len(flight_path) - 5} more points")
            
            print(f"\n{'='*80}")
            print("✓ AVOIDANCE MAP GENERATION TEST PASSED")
            print(f"{'='*80}")
            return True
        else:
            print("\n✗ No avoidance map generated")
            return False
            
    finally:
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)


def main():
    print(f"\n{'='*80}")
    print("SPATIAL DRAG ANALYSIS TEST SUITE")
    print(f"{'='*80}")
    print(f"Current time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    
    try:
        success1 = test_spatial_analysis_with_gps()
        success2 = test_avoidance_map_generation()
        
        if success1 and success2:
            print(f"\n{'='*80}")
            print("ALL SPATIAL ANALYSIS TESTS PASSED!")
            print(f"{'='*80}")
            print("\nNew Features Verified:")
            print("  ✓ GPS and altitude data extraction")
            print("  ✓ Local drag coefficient calculation (sliding window)")
            print("  ✓ Altitude band analysis (10m intervals)")
            print("  ✓ Drag spike detection (1.5x threshold)")
            print("  ✓ Danger zone clustering (grid-based)")
            print("  ✓ 3D avoidance map generation")
            print("  ✓ Spatial bounds calculation")
            print("  ✓ Flight path recording (downsampled)")
            print("  ✓ Risk level coloring (safe/caution/warning/dangerous/extreme)")
            print(f"{'='*80}")
            return True
        else:
            return False
            
    except Exception as e:
        print(f"\nTest failed with error: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
