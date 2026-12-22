# FaceStalker

FaceStalker uses DeepStream and YuNet on a Jetson Orin Nano to detect the largest face in view. Two servos pan and tilt the camera to keep that face centered.

## Install on Jetson

This setup requires Ubuntu 24.04, Jetson Linux L4T 39.2, and Python 3.12. Clone the repository to the path used by the desktop shortcuts, then run the dependency installer.

```bash
git clone https://github.com/DaniilKaplun/facestalker_project.git ~/facestalker_project
cd ~/facestalker_project
bash install_dependencies.sh
```

The installer sets up and verifies ROS 2 Jazzy, DeepStream, and the YuNet model. Copy the shortcuts to your desktop. If GNOME prompts you to trust a shortcut, right-click it and select **Allow Launching**.

```bash
install -m 755 desktop/facestalker-ros.desktop ~/Desktop/
install -m 755 desktop/install-facestalker-dependencies.desktop ~/Desktop/
```

See the [hardware guide](docs/components.md) for servo wiring, hardware PWM on physical pins 15 and 33, and calibration.

## Run FaceStalker

- The **FaceStalker ROS 2** shortcut opens the task manager and starts the camera and controller. Use the task manager to start or stop each process and open the tracking settings. The terminal equivalent is `bash run_facestalker_ros.sh --task-manager`.
- `bash run_facestalker_ros.sh` starts the camera and controller through ROS 2 Launch. Add `--check-frames 120` to test without opening the preview window.
- `bash run_facestalker.sh` starts the standalone version.

In the preview, press `F` to toggle fullscreen, `P` or Space to switch between PID and simple tracking, `R` to reverse pan, and `T` to reverse tilt. Press `Q` or Esc to close the preview.

In the settings window, click **Read** (*Считать*), edit the values, and click **Apply** (*Применить*). The controller saves the directions in `~/.config/facestalker/directions.json`, or under `$XDG_CONFIG_HOME/facestalker` when that variable is set. PID gains and speed settings entered in the window last until the controller restarts.

## ROS 2 nodes

| Node | Responsibility |
|---|---|
| `facestalker_camera` | Processes frames and displays the preview. Publishes the target on `/facestalker/target` and keyboard commands on `/facestalker/control_key`. |
| `facestalker_pan_tilt` | Drives both PWM channels, publishes feedback on `/facestalker/state`, and accepts changes through ROS 2 parameter services. |
| `facestalker_settings` | Provides controls for PID and simple tracking. |
| `facestalker_task_manager` | Starts and stops the camera, controller, and settings processes. |

Each node runs in a separate process on the Jetson. If frames stop arriving, the controller stops adjusting the servo positions after 0.2 seconds. It exits and disables PWM after 2 seconds.

## Repository layout

| Path | Contents |
|---|---|
| [`src/`](src/) | Application code, ROS 2 nodes, frame processing, and servo control. |
| [`deepstream/`](deepstream/) | Detector configuration, labels, and the YuNet C++ parser. |
| [`desktop/`](desktop/) | Jetson desktop shortcuts for installation, launch, and diagnostics. |
| [`docs/`](docs/) | Hardware setup, calibration, and troubleshooting. |
| [`tests/`](tests/) | Automated tracking tests. |

The installer and launch scripts are in the repository root so installed desktop shortcuts can use their existing paths. On the Jetson, run the tracking tests with `PYTHONPATH=src python3 -m unittest discover -s tests`. Run the hardware servo diagnostic with `bash run_servo_smooth.sh`.
