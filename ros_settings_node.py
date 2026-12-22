"""ROS 2 node with a window for live pan/tilt settings."""
import time
import tkinter as tk
from tkinter import ttk

import rclpy
from rclpy.parameter import Parameter, parameter_value_to_python
from rclpy.signals import SignalHandlerOptions
from rcl_interfaces.srv import GetParameters, SetParametersAtomically


FIELDS = {
    'kp': 'PID Kp', 'ki': 'PID Ki', 'kd': 'PID Kd',
    'pid_speed': 'Макс. скорость PID, °/с',
    'simple_speed': 'Скорость простого режима, °/с',
    'pan_direction': 'Направление поворота',
    'tilt_direction': 'Направление наклона',
    'pid_enabled': 'Режим PID',
}


class SettingsWindow:
    def __init__(self, root, node):
        self.root, self.node = root, node
        self.pending = None
        self.reader = node.create_client(GetParameters, '/facestalker_pan_tilt/get_parameters')
        self.writer = node.create_client(SetParametersAtomically, '/facestalker_pan_tilt/set_parameters_atomically')
        self.values = {}
        root.title('FaceStalker ROS 2 — настройки слежения')
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill='both', expand=True)
        for row, (name, label) in enumerate(FIELDS.items()):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', pady=3)
            if name == 'pid_enabled':
                value = tk.BooleanVar()
                field = ttk.Checkbutton(panel, text='Включён', variable=value)
            else:
                value = tk.StringVar()
                if name.endswith('_direction'):
                    field = ttk.Combobox(panel, textvariable=value, values=('-1', '1'), state='readonly', width=12)
                else:
                    field = ttk.Entry(panel, textvariable=value, width=15)
            self.values[name] = value
            field.grid(row=row, column=1, sticky='w', padx=8)
        row = len(FIELDS)
        self.read_button = ttk.Button(panel, text='Считать', command=self.read)
        self.apply_button = ttk.Button(panel, text='Применить', command=self.apply, state='disabled')
        self.read_button.grid(row=row, column=0, sticky='w', pady=8)
        self.apply_button.grid(row=row, column=1, sticky='w')
        self.status = tk.StringVar(value='Считайте текущие параметры контроллера.')
        ttk.Label(panel, textvariable=self.status, wraplength=410).grid(row=row+1, columnspan=2, sticky='w')
        root.after(100, self.poll)

    def send(self, client, request, on_response):
        if self.pending is not None or not client.service_is_ready():
            self.status.set('Контроллер недоступен. Запустите узел Pan/Tilt.')
            return
        self.pending = (client.call_async(request), on_response, time.monotonic() + 3)
        self.read_button.state(['disabled'])
        self.apply_button.state(['disabled'])

    def read(self):
        def show(response):
            if any(value.type == 0 for value in response.values):
                self.status.set('Контроллер не предоставил все параметры.')
                return
            for field, value in zip(self.values.values(), response.values):
                field.set(parameter_value_to_python(value))
            self.status.set('Текущие параметры загружены.')
            self.apply_button.state(['!disabled'])

        self.send(self.reader, GetParameters.Request(names=list(self.values)), show)

    def apply(self):
        try:
            parameters = []
            for name, field in self.values.items():
                convert = bool if name == 'pid_enabled' else int if name.endswith('_direction') else float
                parameters.append(Parameter(name, value=convert(field.get())).to_parameter_msg())
        except ValueError:
            self.status.set('Проверьте числа в полях настроек.')
            return

        def show(response):
            self.status.set('Параметры применены.' if response.result.successful else response.result.reason)
            self.apply_button.state(['!disabled'])

        self.send(self.writer, SetParametersAtomically.Request(parameters=parameters), show)

    def poll(self):
        rclpy.spin_once(self.node, timeout_sec=0)
        if self.pending is not None:
            future, show, deadline = self.pending
            if future.done() or time.monotonic() >= deadline:
                self.pending = None
                self.read_button.state(['!disabled'])
                if future.done() and future.exception() is None:
                    show(future.result())
                else:
                    future.cancel()
                    self.status.set('Нет ответа от контроллера. Считайте параметры повторно.')
        self.root.after(50, self.poll)


def main():
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('facestalker_settings')
    try:
        root = tk.Tk()
        SettingsWindow(root, node)
        root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
