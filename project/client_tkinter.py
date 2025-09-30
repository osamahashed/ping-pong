# Ping Pong Client (Tkinter) - Arabic UI
# -*- coding: utf-8 -*-
import socket, threading, json, time, queue
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText

HOST = "127.0.0.1"
PORT = 50008

W, H = 800, 480
PADDLE_W, PADDLE_H = 14, 90
BALL_R = 8
P1_X = 40
P2_X = W - 40

FPS = 60
SEND_HZ = 30  # send paddle position 30 fps

def jd(obj):
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")

class ClientCore:
    def __init__(self, app):
        self.app = app
        self.sock = None
        self.buffer = ""
        self.connected = False
        self.q = queue.Queue()
        self.reader = None
        self.last_send = 0

    def connect(self, ip):
        if self.connected:
            self.disconnect()
        
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((ip, PORT))
            self.sock.settimeout(1.0)
            self.connected = True
            self.app.set_status(f"متصل بـ {ip}:{PORT}")
            self.reader = threading.Thread(target=self._read_loop, daemon=True)
            self.reader.start()
            return True
        except OSError as e:
            self.app.set_status("فشل الاتصال")
            messagebox.showerror("خطأ في الاتصال", f"تعذر الاتصال: {e}")
            return False

    def disconnect(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
        self.sock = None
        self.app.set_status("غير متصل")

    def _read_loop(self):
        try:
            while self.connected and self.sock:
                try:
                    data = self.sock.recv(4096)
                    if not data:#اذا عاد بايت فارغة معناه اعلق الاتصال 
                        break
                    self.buffer += data.decode("utf-8", errors="ignore")#نحويل البايتس الى نص والحاثها بالمخزم الموقت 
                    while "\n" in self.buffer:#يفصل اول سطر ويبقى الباقي في buffer
                        line, self.buffer = self.buffer.split("\n", 1)
                        if not line.strip():
                            continue
                        try:
                            msg = json.loads(line)#فك ال json للاسطر 
                            self.q.put(msg)
                        except json.JSONDecodeError:
                            pass
                except socket.timeout:
                    continue
        except Exception:
            pass
        self.app.set_status("انقطع الاتصال")
        self.connected = False

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()#قراءة الؤسال والحصول على رسالة دون حجب 
                self._handle(msg)
        except queue.Empty:#اذا الطابور فارغ يخرج 
            pass

    def _handle(self, msg):
        t = msg.get("type")
        if t == "state":
            self.app.update_game_state(msg)
        elif t == "chat":#اذا كانت محادصة يقراء 
            sender = msg.get("from", "?")
            text = msg.get("text", "")
            self.app.append_chat(f"{sender}: {text}")

    def send(self, obj):
        if not self.sock or not self.connected:
            return
        try:
            self.sock.sendall(jd(obj))#تحول الكائن الى json 
        except Exception:
            self.app.set_status("تعذر الإرسال")

    def maybe_send_paddle(self, target_y):#ارسال موقع المضؤب بطريقة محدوده
        if not self.connected:
            return
        now = time.time()#يقرا الوقت الحالي 
        if now - self.last_send >= 1.0/SEND_HZ:#يسمح بالارسال فقط 
            self.last_send = now
            self.send({"type": "paddle", "p2_y": target_y})

class AppTk:
    def __init__(self, root):
        self.root = root
        root.title("Ping Pong Client (P2) - عميل بينغ بونغ")
        root.geometry("1000x600")

        # Game state
        self.ball_x = W//2
        self.ball_y = H//2
        self.p1_y = H//2
        self.p2_y = H//2
        self.score = [0, 0]#نقاط اللاعب 
        self.running = True
        self.winner = None#سم اللاعب
        self.target_y = H//2

        # Network
        self.net = ClientCore(self)

        self._build_ui()#واجهة المستخدم
        self._loop()
        self._poll()#الرسائل المستلمة

    def _build_ui(self):
        # Top frame - Connection
        top = ttk.Frame(self.root)
        top.pack(side=tk.TOP, fill=tk.X, padx=10, pady=8)

        ttk.Label(top, text="عنوان IP للخادم:").pack(side=tk.LEFT)
        self.ip_var = tk.StringVar(value="127.0.0.1")
        self.ip_entry = ttk.Entry(top, textvariable=self.ip_var, width=15)
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        
        ttk.Button(top, text="اتصال", command=self.connect_server).pack(side=tk.LEFT, padx=5)
        
        self.status_var = tk.StringVar(value="غير متصل")
        ttk.Label(top, textvariable=self.status_var, foreground="#555").pack(side=tk.LEFT, padx=20)

        # Score and controls frame
        score_frame = ttk.Frame(self.root)
        score_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=5)

        self.score_var = tk.StringVar(value="النتيجة: 0 - 0")
        ttk.Label(score_frame, textvariable=self.score_var, font=("Segoe UI", 12)).pack(side=tk.LEFT)

        self.state_var = tk.StringVar(value="في انتظار الاتصال")
        ttk.Label(score_frame, textvariable=self.state_var, foreground="#666").pack(side=tk.LEFT, padx=20)

        ttk.Button(score_frame, text="لعبة جديدة", command=self.new_game).pack(side=tk.RIGHT)

        # Main content frame
        mid = ttk.Frame(self.root)
        mid.pack(fill=tk.BOTH, expand=True)

        # Left side - Game canvas
        left = ttk.Frame(mid)#اطار
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.canvas = tk.Canvas(left, width=W, height=H, bg="white", highlightthickness=1, highlightbackground="#ccc")
        self.canvas.pack()

        # Canvas mouse bindings (تبقى مفعلة، ويمكن إزالتها إن رغبت)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)

        # Controls frame
        controls = ttk.Frame(left)
        controls.pack(fill=tk.X, pady=5)

        ttk.Button(controls, text="فوق", command=lambda: self.nudge(-40)).pack(side=tk.LEFT, padx=5)
        ttk.Button(controls, text="تحت", command=lambda: self.nudge(40)).pack(side=tk.LEFT, padx=5)

        # Right side - Chat
        right = ttk.Frame(mid, width=280)#اطار الدردشة
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=5, pady=5)

        ttk.Label(right, text="المحادثة").pack(anchor="w")
        self.chat = ScrolledText(right, width=36, height=24, state="disabled", wrap="word")
        self.chat.pack(fill=tk.BOTH, expand=True, pady=4)

        # Chat input
        chat_row = ttk.Frame(right)
        chat_row.pack(fill=tk.X)
        self.chat_entry = ttk.Entry(chat_row)
        self.chat_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.chat_entry.bind("<Return>", self._on_chat_enter)
        ttk.Button(chat_row, text="إرسال", command=self.send_chat).pack(side=tk.LEFT, padx=4)

        # Legend
        legend = ttk.Label(
            self.root,
            text="التحكم: مفاتيح ↑/↓ لتحريك مضرب اللاعب 2 (والسحب بالماوس متاح أيضًا)",
            foreground="#666"
        )
        legend.pack(side=tk.BOTTOM, pady=6)

        # Keyboard bindings (تحريك مضرب اللاعب 2 بمفاتيح ↑/↓)
        self.root.bind_all("<Up>", self._on_key_up)
        self.root.bind_all("<Down>", self._on_key_down)

        self._draw()

    def set_status(self, status):
        self.status_var.set(status)

    def connect_server(self):
        ip = self.ip_var.get().strip()
        if not ip:
            messagebox.showerror("خطأ", "يرجى إدخال عنوان IP للخادم")
            return
        
        self.set_status("جاري الاتصال...")
        if self.net.connect(ip):
            self.state_var.set("متصل")

    def new_game(self):
        self.net.send({"type": "new"})

    def nudge(self, dy):
        self.target_y = max(PADDLE_H//2, min(H - PADDLE_H//2, self.target_y + dy))

    def _on_canvas_click(self, event):
        # Only respond to clicks on the right half (P2 side)
        if event.x > W//2:
            self.target_y = max(PADDLE_H//2, min(H - PADDLE_H//2, event.y))

    def _on_canvas_drag(self, event):
        # Only respond to drags on the right half (P2 side)
        if event.x > W//2:
            self.target_y = max(PADDLE_H//2, min(H - PADDLE_H//2, event.y))

    def _on_key_up(self, event):
        # تجاهل إن كان التركيز على خانة الدردشة حتى لا يزعج الكتابة
        if self.root.focus_get() is self.chat_entry:
            return
        self.nudge(-40)  # تحريك لأعلى

    def _on_key_down(self, event):
        if self.root.focus_get() is self.chat_entry:
            return
        self.nudge(40)   # تحريك لأسفل

    def _on_chat_enter(self, event):
        self.send_chat()

    def send_chat(self):
        txt = self.chat_entry.get().strip()
        if not txt:
            return
        self.chat_entry.delete(0, tk.END)
        self.append_chat(f"P2: {txt}")
        self.net.send({"type": "chat", "text": txt})

    def append_chat(self, line):
        self.chat.config(state="normal")
        self.chat.insert("end", line + "\n")
        self.chat.see("end")
        self.chat.config(state="disabled")

    def update_game_state(self, msg):
        self.ball_x, self.ball_y = msg.get("ball", [W//2, H//2])
        self.p1_y = msg.get("p1_y", H//2)
        self.p2_y = msg.get("p2_y", H//2)
        self.score = msg.get("score", [0, 0])
        self.running = msg.get("running", True)
        self.winner = msg.get("winner")

        # Update UI
        self.score_var.set(f"النتيجة: {self.score[0]} - {self.score[1]}")
        if self.winner:
            winner_text = "🎉 فاز اللاعب 2!" if self.winner == "P2" else "🎉 فاز اللاعب 1!"
            self.state_var.set(f"انتهت اللعبة: {winner_text}")
        else:
            self.state_var.set("اللعبة قيد التشغيل")

    def _draw(self):
        self.canvas.delete("all")
        
        # Background
        self.canvas.create_rectangle(0, 0, W, H, fill="#f9f9f9", outline="")
        
        # Center line
        for y in range(0, H, 20):
            self.canvas.create_line(W//2, y, W//2, y+10, fill="#ddd", width=3)

        # Paddles
        self.canvas.create_rectangle(P1_X-PADDLE_W//2, self.p1_y-PADDLE_H//2,
                                     P1_X+PADDLE_W//2, self.p1_y+PADDLE_H//2,
                                     fill="#1976d2", outline="")
        self.canvas.create_rectangle(P2_X-PADDLE_W//2, self.p2_y-PADDLE_H//2,
                                     P2_X+PADDLE_W//2, self.p2_y+PADDLE_H//2,
                                     fill="#e53935", outline="")

        # Ball
        self.canvas.create_oval(self.ball_x-BALL_R, self.ball_y-BALL_R, 
                               self.ball_x+BALL_R, self.ball_y+BALL_R, 
                               fill="#333", outline="")

        # Scores
        self.canvas.create_text(W*0.25, 40, text=str(self.score[0]), 
                               font=("Segoe UI", 26), fill="#1976d2")
        self.canvas.create_text(W*0.75, 40, text=str(self.score[1]), 
                               font=("Segoe UI", 26), fill="#e53935")

        # Winner message
        if self.winner:
            txt = "🎉 فاز اللاعب 1!" if self.winner == "P1" else "🎉 فاز اللاعب 2!"
            self.canvas.create_text(W/2, H/2, text=txt, font=("Segoe UI", 28), fill="#333")

    def _loop(self):
        self._draw()
        self.net.maybe_send_paddle(self.target_y)
        self.root.after(int(1000/FPS), self._loop)

    def _poll(self):
        self.net.poll()
        self.root.after(30, self._poll)

def main():
    root = tk.Tk()
    app = AppTk(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.net.disconnect(), root.destroy()))
    root.mainloop()

if __name__ == "__main__":
    main()
