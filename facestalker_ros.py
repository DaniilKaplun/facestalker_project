"""Run camera and pan/tilt as separate processes under ROS 2 launch."""
from pathlib import Path
import sys

from launch import LaunchDescription, LaunchService
from launch.actions import EmitEvent, ExecuteProcess, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown

from facestalker import build_tracking_parser


def main():
    parser = build_tracking_parser()
    parser.add_argument('--task-manager', action='store_true', help='Open the node manager window')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    controller_args = []
    for name in ('width', 'height', 'timeout', 'servo_direction', 'tilt_direction',
                 'pid_kp', 'pid_ki', 'pid_kd'):
        controller_args.extend(('--' + name.replace('_', '-'), str(getattr(args, name))))
    commands = {
        'camera': [sys.executable, str(root / 'ros_camera_node.py'),
                   *(arg for arg in sys.argv[1:] if arg != '--task-manager')],
        'controller': [sys.executable, str(root / 'ros_pan_tilt_node.py'), *controller_args],
        'settings': [sys.executable, str(root / 'ros_settings_node.py')],
    }
    if args.task_manager:
        from ros_task_manager_node import run_task_manager

        run_task_manager(commands)
        return 0
    camera = ExecuteProcess(cmd=commands['camera'], output='screen')
    controller = ExecuteProcess(cmd=commands['controller'], output='screen')
    service = LaunchService()
    exit_codes = []

    def stop_group(event, context):
        # Closing the preview or losing either node shuts down the whole group.
        # Launch sends SIGINT, allowing the controller to release hardware PWM.
        exit_codes.append(event.returncode)
        return [EmitEvent(event=Shutdown(reason='FaceStalker node exited'))]

    service.include_launch_description(LaunchDescription([
        RegisterEventHandler(OnProcessExit(on_exit=stop_group)),
        controller, camera,
    ]))
    result = service.run()
    return result or int(any(code != 0 for code in exit_codes))


if __name__ == '__main__':
    raise SystemExit(main())
