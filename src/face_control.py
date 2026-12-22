"""Shared control logic for the standalone and ROS 2 applications."""
import time


class FaceControl:
    def apply_control_key(self, key):
        if key in (ord('p'), ord('P'), ord(' ')):
            self.pid_enabled = not self.pid_enabled
            for tracker in self.trackers:
                tracker.reset()
            print('PID tracking' if self.pid_enabled else 'Simple tracking (PID off)', flush=True)
            return
        if key in (ord('r'), ord('R')):
            axis = 0
        elif key in (ord('t'), ord('T')):
            axis = 1
        else:
            return
        tracker = self.trackers[axis]
        tracker.direction *= -1
        tracker.reset()
        print(f'Pin {self.servos[axis].pin} direction: {tracker.direction:+d}', flush=True)

    def tick(self):
        now = time.monotonic()
        dt, self.tick_time = now - self.tick_time, now
        with self.lock:
            target, frame_time = self.target, self.frame_time
        if frame_time is None:
            return
        if now - frame_time > 2:
            raise RuntimeError('Camera frames stopped; stopping FaceStalker.')
        if now - frame_time > 0.2:
            for tracker in self.trackers:
                tracker.reset()
            return
        for axis, (servo, tracker, extent) in enumerate(zip(
                self.servos, self.trackers, (self.args.width, self.args.height))):
            try:
                if not servo.started:
                    servo.set_pulse_us(tracker.pulse)
                    continue
                previous = tracker.pulse
                tracker.update_target(target, extent, dt, frame_time, axis=axis,
                                      use_pid=self.pid_enabled)
                if abs(tracker.pulse - previous) > 0.01:
                    servo.set_pulse_us(tracker.pulse)
            except Exception as error:
                raise RuntimeError(f'Servo on pin {servo.pin}: {error}') from error
