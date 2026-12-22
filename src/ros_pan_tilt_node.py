"""Independent PID and hardware PWM node. No camera or DeepStream imports."""
import argparse
import json
import math
import os
from contextlib import ExitStack
from pathlib import Path
from threading import Lock
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.parameter import Parameter
from rcl_interfaces.msg import SetParametersResult
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Float64MultiArray, Int64, Int64MultiArray

from face_control import FaceControl
from face_tracking import FaceTracker, CONTROL_INTERVAL_MS, PID_KP, PID_KI, PID_KD
from face_tracking import SIMPLE_SPEED_DEG_S, TRACKING_SPEED_DEG_S
from servo_control import ServoController


DIRECTION_PARAMETERS = ('pan_direction', 'tilt_direction')


class PanTiltNode(FaceControl):
    def __init__(self, args, node, servos):
        self.args, self.node, self.servos = args, node, servos
        self.lock = Lock()
        self.target = self.frame_time = None
        self.pid_enabled = True
        self.tick_time = self.started = time.monotonic()
        config_dir = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
        self.directions_path = config_dir / 'facestalker' / 'directions.json'
        directions = self.load_directions(args.servo_direction, args.tilt_direction)
        self.trackers = tuple(
            FaceTracker(servo.calibration, direction, args.pid_kp, args.pid_ki, args.pid_kd)
            for servo, direction in zip(servos, directions))
        node.declare_parameters('', [
            ('kp', args.pid_kp), ('ki', args.pid_ki), ('kd', args.pid_kd),
            ('pid_speed', TRACKING_SPEED_DEG_S), ('simple_speed', SIMPLE_SPEED_DEG_S),
            *zip(DIRECTION_PARAMETERS, directions),
            ('pid_enabled', True),
        ])
        node.add_on_set_parameters_callback(self.validate_settings)
        node.add_post_set_parameters_callback(self.apply_settings)
        self.states = node.create_publisher(Float64MultiArray, '/facestalker/state', 1)
        node.create_subscription(
            Int64MultiArray, '/facestalker/target', self.receive_target,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT))
        node.create_subscription(
            Int64, '/facestalker/control_key',
            self.receive_key, 10)
        node.create_timer(CONTROL_INTERVAL_MS / 1000, self.control_tick)
        node.create_timer(0.1, self.publish_state)

    def load_directions(self, pan, tilt):
        try:
            data = json.loads(self.directions_path.read_text(encoding='utf-8'))
            directions = tuple(data[name] for name in DIRECTION_PARAMETERS)
            if any(type(value) is not int or value not in (-1, 1) for value in directions):
                raise ValueError('Directions must be -1 or +1')
            return directions
        except FileNotFoundError:
            return pan, tilt
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.node.get_logger().warning(f'Cannot load saved directions: {error}')
            return pan, tilt

    def validate_settings(self, parameters):
        current_directions = {name: self.node.get_parameter(name).value
                              for name in DIRECTION_PARAMETERS}
        directions = current_directions.copy()
        for parameter in parameters:
            name, value = parameter.name, parameter.value
            if name in ('kp', 'ki', 'kd', 'pid_speed', 'simple_speed'):
                if not isinstance(value, float) or not math.isfinite(value) or value < 0:
                    return SetParametersResult(successful=False, reason=f'{name}: expected a finite nonnegative number')
            if name.endswith('_speed') and value > TRACKING_SPEED_DEG_S:
                return SetParametersResult(successful=False, reason=f'{name}: maximum {TRACKING_SPEED_DEG_S:g} deg/s')
            if name in directions:
                if type(value) is not int or value not in (-1, 1):
                    return SetParametersResult(successful=False, reason=f'{name}: expected -1 or +1')
                directions[name] = value
            if name == 'pid_enabled' and type(value) is not bool:
                return SetParametersResult(successful=False, reason='pid_enabled: expected a boolean')
        if directions != current_directions:
            # Save before accepting the change so a failed write leaves the live values intact.
            try:
                self.directions_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.directions_path.with_suffix('.tmp')
                with temporary.open('w', encoding='utf-8') as stream:
                    json.dump(directions, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.replace(self.directions_path)
            except OSError as error:
                return SetParametersResult(successful=False, reason=f'Cannot save directions: {error}')
        return SetParametersResult(successful=True)

    def apply_settings(self, parameters):
        changed = {parameter.name for parameter in parameters}
        for tracker, direction in zip(self.trackers, DIRECTION_PARAMETERS):
            names = ('kp', 'ki', 'kd', 'pid_speed', 'simple_speed', direction, 'pid_enabled')
            if changed.intersection(names):
                for name in names[:-2]:
                    setattr(tracker, name, self.node.get_parameter(name).value)
                tracker.direction = self.node.get_parameter(direction).value
                tracker.reset()
        self.pid_enabled = self.node.get_parameter('pid_enabled').value

    def receive_key(self, message):
        if not 0 <= message.data < 128:
            return
        key = chr(message.data).lower()
        name = {'p': 'pid_enabled', ' ': 'pid_enabled',
                'r': 'pan_direction', 't': 'tilt_direction'}.get(key)
        if name:
            value = self.node.get_parameter(name).value
            result = self.node.set_parameters_atomically([
                Parameter(name, value=not value if name == 'pid_enabled' else -value)])
            if not result.successful:
                self.node.get_logger().error(result.reason)

    def receive_target(self, message):
        data = message.data
        if len(data) not in (1, 5) or not 0 < data[0] <= time.monotonic_ns():
            return
        if len(data) == 5 and (data[3] <= 0 or data[4] <= 0):
            return
        sample_time = data[0] / 1_000_000_000
        # Reject reordered messages. Receiving a delayed frame never makes it fresh.
        if self.frame_time is None or sample_time > self.frame_time:
            if self.frame_time is None:
                self.node.get_logger().info('Receiving camera targets through ROS 2')
            self.frame_time = sample_time
            self.target = tuple(data[1:]) or None

    def control_tick(self):
        if self.frame_time is None and time.monotonic() - self.started > self.args.timeout:
            raise RuntimeError('No camera targets arrived before startup timeout.')
        # Shared control logic holds position after 0.2 s without fresh frames
        # and raises after 2 s. ExitStack then disables both PWM outputs.
        self.tick()

    def publish_state(self):
        pan, tilt = self.trackers
        self.states.publish(Float64MultiArray(data=[
            float(pan.pulse), float(tilt.pulse), float(pan.direction),
            float(tilt.direction), float(self.pid_enabled)]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--height', type=int, default=360)
    parser.add_argument('--timeout', type=int, default=300)
    parser.add_argument('--servo-direction', type=int, choices=(-1, 1), default=-1)
    parser.add_argument('--tilt-direction', type=int, choices=(-1, 1), default=-1)
    parser.add_argument('--pid-kp', type=float, default=PID_KP)
    parser.add_argument('--pid-ki', type=float, default=PID_KI)
    parser.add_argument('--pid-kd', type=float, default=PID_KD)
    args = parser.parse_args()
    if min(args.width, args.height, args.timeout) < 1:
        parser.error('Dimensions and timeout must be positive')
    with ExitStack() as stack:
        rclpy.init(args=[])
        stack.callback(rclpy.try_shutdown)
        node = rclpy.create_node('facestalker_pan_tilt')
        stack.callback(node.destroy_node)
        servos = tuple(stack.enter_context(ServoController(pin=pin)) for pin in (15, 33))
        PanTiltNode(args, node, servos)
        # One executor serializes targets, key commands and the PID timer.
        try:
            rclpy.spin(node)
        except (KeyboardInterrupt, ExternalShutdownException):
            pass


if __name__ == '__main__':
    main()
