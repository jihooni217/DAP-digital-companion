import json
import os
import sqlite3
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import webbrowser

import qrcode

from api import Server
from errors import Problem
from localnet import local_addresses
from service import Service
from storage import Storage

BG = '#f7f6ee'
INK = '#172f29'
MUTED = '#4b6258'
GREEN = '#245943'
YELLOW = '#f4cb54'
PALE = '#e6eee4'
ALERT = '#9b3d23'
FONT = 'Malgun Gothic' if os.name == 'nt' else 'Noto Sans CJK KR'


class Desktop:
    def __init__(self, root):
        self.service = Service(Storage(root))
        self.server = Server(self.service)
        self.server.start()
        self.window = tk.Tk()
        self.window.title('한 걸음 0.5.1 · 컴퓨터')
        self.window.geometry('640x780')
        self.window.minsize(465, 450)
        self.window.configure(bg=BG)
        if os.name == 'nt':
            self.window.iconbitmap(str(Path(__file__).with_name('hangeoreum.ico')))
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.report_callback_exception = lambda *_: self.show_issue(Problem('startup'))
        self.qr_value, self.issue = '', None
        self.icons = {}
        self.addr = tk.StringVar()
        self.remember = tk.BooleanVar(value=os.name == 'nt')
        self.key = tk.StringVar()
        self.status = tk.StringVar()
        self.phone_status = tk.StringVar()
        self.ai_status = tk.StringVar()
        self.stage = tk.StringVar()
        self.detail = tk.StringVar()
        self.mode_text = tk.StringVar()
        self._layout()
        self.refresh_addresses()
        self.new_qr()
        self.refresh()

    def _layout(self):
        scroller = tk.Canvas(self.window, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.window, command=scroller.yview)
        scroller.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        scroller.pack(side='left', expand=True, fill='both')
        body = tk.Frame(scroller, bg=BG, padx=24, pady=15)
        item = scroller.create_window(0, 0, window=body, anchor='nw')
        body.bind('<Configure>', lambda e: scroller.configure(scrollregion=scroller.bbox('all')))
        scroller.bind('<Configure>', lambda e: scroller.itemconfigure(item, width=e.width))
        self.window.bind_all('<MouseWheel>', lambda e: scroller.yview_scroll(int(-e.delta / 120), 'units'))
        self.window.bind_all('<Button-4>', lambda e: scroller.yview_scroll(-3, 'units'))
        self.window.bind_all('<Button-5>', lambda e: scroller.yview_scroll(3, 'units'))

        self.label(body, '한 걸음', 24, weight='bold')
        self.label(body, '1. 휴대폰 연결', 17, weight='bold', pady=(12, 1))
        self.label(body, self.phone_status, 13, GREEN, weight='bold')
        self.label(body, self.status, 10, MUTED)
        self.label(body, '같은 와이파이에 연결한 뒤, 앱에서 QR을 찍어 주세요.', 11)
        cluster = tk.Frame(body, bg=BG)
        cluster.pack(fill='x', pady=6)
        self.qr = tk.Canvas(cluster, width=224, height=224, bg='white', highlightthickness=0)
        self.qr.pack(side='left', padx=(0, 14))
        side = tk.Frame(cluster, bg=BG)
        side.pack(side='left', fill='x', expand=True)
        self.addresses = ttk.Combobox(side, textvariable=self.addr, state='readonly', width=16)
        self.addresses.pack(anchor='w', fill='x', pady=4)
        self.addresses.bind('<<ComboboxSelected>>', lambda _: self.new_qr())
        self.button(side, '새 QR 띄우기', 'qr', self.new_qr, primary=True)
        self.button(side, '연결 글 복사', 'clipboard', self.copy_link)
        self.button(side, '와이파이 다시 찾기', 'wifi', self.refresh_network)
        self.button(side, '연결한 휴대폰 정리', 'unlink', self.revoke)

        self.label(body, '2. AI 쓰기', 17, weight='bold', pady=(11, 1))
        self.label(body, self.ai_status, 12, GREEN)
        self.label(body, self.stage, 11, MUTED)
        keyrow = tk.Frame(body, bg=BG)
        keyrow.pack(fill='x', pady=4)
        tk.Entry(keyrow, textvariable=self.key, show='•', font=(FONT, 13), relief='solid',
                 highlightthickness=1, highlightbackground=PALE).pack(side='left', fill='x', expand=True, ipady=6)
        self.button(keyrow, '붙여넣기', 'clipboard', self.paste_key, side='right', pad=(6, 0))
        if os.name == 'nt':
            tk.Checkbutton(body, text='이 컴퓨터에 키 기억하기', variable=self.remember, bg=BG,
                           activebackground=BG, fg=INK, font=(FONT, 11)).pack(anchor='w')
        actions = tk.Frame(body, bg=BG)
        actions.pack(fill='x')
        self.check_button = self.button(actions, 'AI 시험하기', 'play', self.start_check, primary=True, side='left')
        self.button(actions, '키 받기', 'back', lambda: webbrowser.open('https://aistudio.google.com/apikey'), side='left')
        self.button(actions, '기억한 키 지우기', 'close', self.remove_key, side='left')
        self.label(body, '준비된 시험 사진을 Google에 최대 두 번 보내요.', 10, MUTED, pady=(2, 4))

        self.detail_label = self.label(body, self.detail, 11, ALERT)
        self.button(body, '문제 내용 복사', 'info', self.copy_issue)
        self.label(body, self.mode_text, 12, GREEN, pady=(9, 1))
        modes = tk.Frame(body, bg=BG)
        modes.pack(fill='x')
        self.button(modes, '연습 켜기', 'play', lambda: self.change_mode('practice'), side='left')
        self.button(modes, 'AI로 도움받기', 'home', lambda: self.change_mode('live'), side='left')
        self.button(modes, '기록 파일로 받기', 'download', self.export, side='left')

    def label(self, parent, value, size, color=INK, weight='normal', pady=0):
        data = {'textvariable': value} if isinstance(value, tk.Variable) else {'text': value}
        node = tk.Label(parent, **data, font=(FONT, size, weight), bg=BG, fg=color,
                        anchor='w', justify='left', wraplength=426)
        node.pack(fill='x', pady=pady)
        return node

    def button(self, parent, value, icon, command, primary=False, side='top', pad=(0, 4)):
        color = YELLOW if primary else PALE
        if icon not in self.icons:
            self.icons[icon] = tk.PhotoImage(file=str(Path(__file__).with_name('icons') / (icon + '.png')))
        node = tk.Button(parent, text=value, image=self.icons[icon], compound='left',
                         command=command, bg=color, fg=INK,
                         activebackground=color, activeforeground=INK,
                         relief='flat', padx=11, pady=5, font=(FONT, 10))
        if side == 'top':
            node.pack(fill='x', pady=pad)
        else:
            node.pack(side=side, padx=pad, pady=3)
        return node

    def refresh_addresses(self):
        addresses = local_addresses()
        self.addresses['values'] = addresses
        if self.addr.get() not in addresses:
            self.addr.set(addresses[0] if addresses else '')

    def refresh_network(self):
        self.refresh_addresses()
        self.new_qr()

    def new_qr(self):
        ip = self.addr.get()
        self.qr.delete('all')
        self.qr_value = ''
        if not ip:
            self.status.set('컴퓨터를 와이파이에 연결한 뒤 다시 찾아 주세요.')
            return
        secret = self.service.new_pair()
        self.qr_value = f'HG4|{ip}|{self.server.server_port}|{self.server.fingerprint}|{secret}'
        image = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
        image.add_data(self.qr_value)
        matrix = image.get_matrix()
        scale = 224 // len(matrix)
        origin = (224 - len(matrix) * scale) // 2
        for y, line in enumerate(matrix):
            for x, dot in enumerate(line):
                if dot:
                    left, top = origin + x * scale, origin + y * scale
                    self.qr.create_rectangle(left, top, left + scale, top + scale, width=0, fill='black')
        self.status.set('컴퓨터 켜짐 · QR은 3분 동안 쓸 수 있어요.')

    def copy(self, text):
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        self.window.update_idletasks()

    def copy_link(self):
        if self.qr_value and self.service.pair_open():
            self.copy(self.qr_value)
            self.status.set('연결 글을 복사했어요.')
        else:
            self.status.set('새 QR 띄우기를 눌러 주세요.')

    def revoke(self):
        if messagebox.askyesno('휴대폰 연결 정리', '연결한 휴대폰을 모두 다시 연결할까요?'):
            self.service.revoke()
            self.new_qr()

    def show_issue(self, exc):
        self.issue = exc.payload()
        self.refresh_status()

    def paste_key(self):
        try:
            value = self.window.clipboard_get()
        except tk.TclError:
            self.show_issue(Problem('key_missing', stage='key'))
            return
        self.key.set(value)
        self.issue = None
        self.refresh_status()

    def save_key(self):
        value = self.key.get()
        try:
            self.service.set_key(value, self.remember.get())
        except Problem as exc:
            self.show_issue(exc)
            return False
        self.key.set('')
        self.issue = None
        return True

    def start_check(self):
        if self.key.get() and not self.save_key():
            return
        try:
            self.service.start_check()
        except Problem as exc:
            self.show_issue(exc)
            return
        self.issue = None
        self.refresh_status()

    def remove_key(self):
        if not messagebox.askyesno('AI 키 지우기', '이 컴퓨터에서 AI 키를 지울까요?'):
            return
        try:
            self.service.clear_key()
            self.key.set('')
            self.issue = None
        except Problem as exc:
            self.show_issue(exc)
        self.refresh_status()

    def change_mode(self, mode):
        self.service.set_mode(mode)
        self.refresh_status()

    def refresh_status(self):
        self.phone_status.set({
            'waiting': '휴대폰 연결 대기 중',
            'pair_received': 'QR 연결 요청을 받았어요. 휴대폰 응답을 확인 중이에요.',
            'confirmed': '휴대폰이 연결됐어요.',
            'stale': '휴대폰 앱을 열어 연결을 다시 확인해 주세요.',
        }[self.service.phone_connection()])
        state = self.service.health()
        self.ai_status.set({
            'missing': 'AI 키를 넣어 주세요.',
            'unchecked': 'AI 키가 있어요. 시험을 해 주세요.',
            'checking': 'AI 시험 중',
            'ready': 'AI 준비 완료',
            'failed': 'AI 시험을 다시 해 주세요.',
        }[state['ai']])
        self.check_button.configure(state='disabled' if state['ai'] == 'checking' else 'normal')
        stage = {'models': '1/2 · 키와 AI 목록 확인', 'image': '2/2 · 시험 사진 확인',
                 'image_retry': '2/2 · 다른 AI로 시험 사진 다시 확인',
                 'guide': '휴대폰 사진 확인'}.get(state['stage'], '')
        if stage and state['model']:
            stage += ' · ' + state['model'].removeprefix('models/')
        self.stage.set(stage if state['ai'] == 'checking' else '')
        issue = self.issue or state['diagnostic']
        if issue:
            step = {'key': '키 붙여넣기', 'models': 'AI 목록 확인',
                    'image': '시험 사진 확인', 'guide': '휴대폰 사진 확인'}.get(issue.get('stage'), '')
            status = issue.get('http_status')
            code = issue['code'] + (f' · Google HTTP {status}' if status else '')
            model = issue.get('model')
            if step and model:
                step += ' · ' + model.removeprefix('models/')
            self.detail.set('\n'.join(filter(None, (issue['message'], step, f'문제 번호 {code}'))))
        else:
            self.detail.set('')
        self.mode_text.set('현재 · 연습' if state['mode'] == 'practice' else '현재 · AI 도움')

    def copy_issue(self):
        data = self.issue or self.service.health()['diagnostic']
        if data:
            self.copy(json.dumps(data, ensure_ascii=False, indent=2))
            self.status.set('문제 내용을 복사했어요.')
        else:
            self.status.set('복사할 문제가 없어요.')

    def export(self):
        target = filedialog.asksaveasfilename(title='한 걸음 기록 저장', initialfile='hangeoreum-records.json',
                                             defaultextension='.json', filetypes=[('JSON', '*.json')])
        if not target:
            return
        try:
            self.service.storage.export_records(target)
            self.status.set('기록 파일을 저장했어요.')
        except (OSError, sqlite3.Error):
            self.show_issue(Problem('storage'))

    def refresh(self):
        if self.qr_value and not self.service.pair_open():
            self.qr.delete('all')
            self.qr_value = ''
            waiting = self.service.phone_connection() == 'waiting'
            self.status.set('QR 시간이 지났어요. 새 QR을 띄워 주세요.' if waiting
                            else '다른 휴대폰은 새 QR로 연결해 주세요.')
        self.refresh_status()
        self.window.after(350, self.refresh)

    def run(self):
        self.window.mainloop()

    def close(self):
        self.window.destroy()
        self.server.shutdown()
        self.server.server_close()
