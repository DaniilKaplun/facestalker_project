"""ROS 2 task manager for the local FaceStalker processes."""
import signal
import subprocess
import tkinter as tk
from tkinter import ttk

import rclpy
from rclpy.signals import SignalHandlerOptions


LABELS = {
    'camera': 'Камера и предпросмотр',
    'controller': 'Контроллер Pan/Tilt',
    'settings': 'Настройки следования',
}


class TaskWindow:
    def __init__(self, root, node, commands):
        self.root, self.node, self.commands = root, node, commands
        self.processes = {}
        self.stopping = set()
        self.rows = {}
        self.closing = False
        root.title('FaceStalker ROS 2 — диспетчер задач')
        root.protocol('WM_DELETE_WINDOW', self.close)
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill='both', expand=True)
        for row, (name, label) in enumerate(LABELS.items()):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', padx=4)
            status = tk.StringVar(value='Выключен')
            ttk.Label(panel, textvariable=status, width=21).grid(row=row, column=1, padx=4)
            start = ttk.Button(panel, text='Запустить', command=lambda key=name: self.start(key))
            stop = ttk.Button(panel, text='Остановить', command=lambda key=name: self.stop(key), state='disabled')
            start.grid(row=row, column=2, padx=4, pady=4)
            stop.grid(row=row, column=3, padx=4, pady=4)
            self.rows[name] = (status, start, stop)
        self.start('controller')
        self.start('camera')
        root.after(100, self.poll)

    def start(self, name):
        if self.closing or name in self.processes:
            return
        status, start, stop = self.rows[name]
        try:
            self.processes[name] = subprocess.Popen(self.commands[name], start_new_session=True)
        except OSError as error:
            status.set('Ошибка запуска')
            self.node.get_logger().error(str(error))
            return
        status.set(f'PID {self.processes[name].pid}')
        start.state(['disabled'])
        stop.state(['!disabled'])

    def stop(self, name):
        process = self.processes.get(name)
        if process is not None and name not in self.stopping:
            self.stopping.add(name)
            # SIGINT lets each node release its resources, including PWM.
            process.send_signal(signal.SIGINT)
            status, _, stop = self.rows[name]
            status.set('Останавливается…')
            stop.state(['disabled'])

    def close(self):
        self.closing = True
        for name in self.processes:
            self.stop(name)

    def poll(self):
        rclpy.spin_once(self.node, timeout_sec=0)
        for name, process in list(self.processes.items()):
            code = process.poll()
            if code is None:
                continue
            status, start, stop = self.rows[name]
            status.set(f'Ошибка ({code})' if code and name not in self.stopping else 'Выключен')
            del self.processes[name]
            self.stopping.discard(name)
            if not self.closing:
                start.state(['!disabled'])
            stop.state(['disabled'])
        if self.closing and not self.processes:
            self.root.destroy()
        else:
            self.root.after(100, self.poll)


def run_task_manager(commands):
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('facestalker_task_manager')
    try:
        root = tk.Tk()
        window = TaskWindow(root, node, commands)
        previous = signal.signal(signal.SIGINT, lambda *_: window.close())
        try:
            root.mainloop()
        finally:
            signal.signal(signal.SIGINT, previous)
            window.close()
            for process in window.processes.values():
                process.wait()
    finally:
        node.destroy_node()
        rclpy.shutdown()
