"""Camera, DeepStream detection and preview. This process never opens PWM."""
import os
from types import SimpleNamespace
import time

import rclpy
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import Float64MultiArray, Int64, Int64MultiArray

from facestalker import FaceStalker, build_tracking_parser
from face_tracking import select_face
from view_camera_deepstream import DeepStreamPreview, Gst, GLib


class CameraNode(DeepStreamPreview):
    def __init__(self, args, node):
        self.node = node
        self.targets = node.create_publisher(
            Int64MultiArray, '/facestalker/target',
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT))
        self.commands = node.create_publisher(Int64, '/facestalker/control_key', 10)
        node.create_subscription(
            Float64MultiArray, '/facestalker/state', self.receive_state, 1)
        self.trackers = [
            SimpleNamespace(pulse=1500, direction=args.servo_direction),
            SimpleNamespace(pulse=1500, direction=args.tilt_direction)]
        self.pid_enabled = True
        super().__init__(args)
        self.window = 'FaceStalker ROS 2 (F: fullscreen, P / Space: PID, R: pan, T: tilt, Q / Esc: exit)'

    def process_faces(self, faces):
        # Both processes run on this Jetson and share its monotonic clock.
        # A timestamp-only message means a fresh frame without a detected face.
        target = select_face(faces)
        self.targets.publish(Int64MultiArray(data=[time.monotonic_ns(), *(target or ())]))

    def receive_state(self, message):
        if len(message.data) != 5:
            return
        pan, tilt, pan_direction, tilt_direction, pid = message.data
        self.trackers[0].pulse, self.trackers[0].direction = pan, int(pan_direction)
        self.trackers[1].pulse, self.trackers[1].direction = tilt, int(tilt_direction)
        self.pid_enabled = bool(pid)

    annotate = FaceStalker.annotate

    def handle_key(self, key):
        if key in (ord('f'), ord('F')):
            FaceStalker.handle_key(self, key)
        elif key in (ord('p'), ord('P'), ord(' '), ord('r'), ord('R'), ord('t'), ord('T')):
            self.commands.publish(Int64(data=key))

    def spin_ros(self):
        # Keep ROS state callbacks on the same thread that draws the preview.
        rclpy.spin_once(self.node, timeout_sec=0)
        return True

    def run(self):
        timer = GLib.timeout_add(10, self.spin_ros)
        try:
            super().run()
        finally:
            if GLib.MainContext.default().find_source_by_id(timer):
                GLib.source_remove(timer)


def main():
    parser = build_tracking_parser()
    args = parser.parse_args()
    if min(args.width, args.height, args.fps, args.timeout) < 1 or min(args.check_frames, args.face_class_id) < 0:
        parser.error('Invalid camera or detection settings')
    if not args.check_frames and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        parser.error('Run the FaceStalker ROS 2 desktop shortcut.')
    Gst.init(None)
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('facestalker_camera')
    try:
        CameraNode(args, node).run()
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
