import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from generate_sample_log import generate_sample_flight_log
from aerodynamics.flight_analyzer import FlightAnalyzer


def test_full_analysis_pipeline():
    print("=" * 60)
    print("Testing Full Flight Analysis Pipeline")
    print("=" * 60)
    
    sample_file = os.path.join(os.path.dirname(__file__), '..', 'data', 'raw', 'test_flight_log.csv')
    
    print("\n1. Generating sample flight log...")
    generate_sample_flight_log(sample_file, num_rows=10000)
    
    print("\n2. Running flight analysis...")
    analyzer = FlightAnalyzer()
    
    result = analyzer.analyze_flight_log(sample_file)
    
    print("\n3. Analysis Results:")
    print("-" * 60)
    print(f"  Drag Coefficient (Cd):      {result['drag_coefficient']:.4f}")
    print(f"  Critical Wind Speed:        {result['critical_wind_speed']:.1f} m/s")
    print(f"  Beaufort Wind Level:        {result['wind_level']}")
    print(f"  Analysis Confidence:        {result['confidence']:.2%}")
    print("\n  Tilt Analysis:")
    print(f"    - Max Tilt Angle:         {result['tilt_analysis']['max_tilt']:.1f}°")
    print(f"    - Mean Tilt:              {result['tilt_analysis']['mean_tilt']:.1f}°")
    print(f"    - Stability Score:        {result['tilt_analysis']['stability_score']:.2f}")
    print(f"    - Flight Trend:           {result['tilt_analysis']['trend']}")
    
    print("\n  Summary:")
    print(f"    {result['summary']}")
    
    print("\n" + "=" * 60)
    print("Test Completed Successfully!")
    print("=" * 60)
    
    return result


def test_drag_coefficient_calculation():
    print("\n" + "=" * 60)
    print("Testing Drag Coefficient Calculation")
    print("=" * 60)
    
    from aerodynamics.drag_analysis import DragCoefficientAnalyzer
    import numpy as np
    
    analyzer = DragCoefficientAnalyzer()
    
    accelerations = np.random.normal(0, 2, 1000)
    motor_thrusts = np.random.normal(20, 5, 1000)
    
    cd, curve = analyzer.calculate_drag_coefficient(accelerations, motor_thrusts)
    
    print(f"\nCalculated Cd: {cd:.4f}")
    print(f"Curve length: {len(curve)}")
    print(f"Valid Cd range check: {0.1 <= cd <= 2.0}")
    
    return cd


def test_tilt_risk_analysis():
    print("\n" + "=" * 60)
    print("Testing Tilt Risk Analysis")
    print("=" * 60)
    
    from aerodynamics.drag_analysis import TiltRiskAnalyzer
    import numpy as np
    
    analyzer = TiltRiskAnalyzer(max_tilt_angle=45.0)
    
    roll = np.random.normal(0, 5, 1000)
    pitch = np.random.normal(0, 3, 1000)
    
    result = analyzer.analyze_tilt_trend(roll, pitch)
    
    print(f"\nMax Tilt: {result['max_tilt']:.1f}°")
    print(f"Mean Tilt: {result['mean_tilt']:.1f}°")
    print(f"Stability Score: {result['stability_score']:.2f}")
    print(f"Trend: {result['trend']}")
    
    critical_speed, wind_level, curve = analyzer.calculate_critical_wind_speed(
        cd=0.5, tilt_analysis=result
    )
    
    print(f"\nCritical Wind Speed: {critical_speed:.1f} m/s (Level {wind_level})")
    print(f"Tilt curve points: {len(curve)}")
    
    return result


if __name__ == "__main__":
    try:
        test_full_analysis_pipeline()
        test_drag_coefficient_calculation()
        test_tilt_risk_analysis()
        
        print("\n" + "=" * 60)
        print("All tests passed!")
        print("=" * 60)
    except Exception as e:
        print(f"\nTest failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
