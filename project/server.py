# Ping Pong Server (Tkinter) - P1 host, P2 client over LAN
# -*- coding: utf-8 -*-
import socket, threading, json, time, queue, random
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

HOST = "0.0.0.0"
PORT = 50008

W, H = 800, 480
PADDLE_W, PADDLE_H = 14, 90
BALL_R = 8
P1_X = 40
P2_X = W - 40

FPS = 60
STATE_HZ = 30  # send to client 30 fps

def get_local_ip():
    ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            pass
    return ip

def jd(obj):
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")

class Game:
    def __init__(self):
        self.reset()

    def reset(self):
        self.p1_y = H//2
        self.p2_y = H//2
        self.ball_x = W//2
        self.ball_y = H//2
        self.ball_vx = random.choice([-1, 1]) * 6
        self.ball_vy = random.choice([-4, -3, 3, 4])
        self.s1 = 0
        self.s2 = 0
        self.running = True
        self.winner = None

    def step(self):
        if not self.running:
            return
        # move ball
        self.ball_x += self.ball_vx
        self.ball_y += self.ball_vy

        # top/bottom bounce
        if self.ball_y - BALL_R <= 0 and self.ball_vy < 0:
            self.ball_vy *= -1
            self.ball_y = BALL_R
        if self.ball_y + BALL_R >= H and self.ball_vy > 0:
            self.ball_vy *= -1
            self.ball_y = H - BALL_R

        # paddles rects
        def in_paddle(px, py):
            return (px - PADDLE_W/2, py - PADDLE_H/2, px + PADDLE_W/2, py + PADDLE_H/2)

        # collision with P1
        l,t,r,b = in_paddle(P1_X, self.p1_y)
        if l <= self.ball_x - BALL_R <= r and t <= self.ball_y <= b and self.ball_vx < 0:
            self.ball_vx *= -1
            self.ball_vy += (self.ball_y - self.p1_y) * 0.05

        # collision with P2
        l,t,r,b = in_paddle(P2_X, self.p2_y)
        if l <= self.ball_x + BALL_R <= r and t <= self.ball_y <= b and self.ball_vx > 0:
            self.ball_vx *= -1
            self.ball_vy += (self.ball_y - self.p2_y) * 0.05

        # scoring
        if self.ball_x < -20:
            self.s2 += 1
            self._serve(right=True)
        elif self.ball_x > W + 20:
            self.s1 += 1
            self._serve(right=False)

        if self.s1 >= 10 or self.s2 >= 10:
            self.running = False
            self.winner = "P1" if self.s1 > self.s2 else "P2"

    def _serve(self, right=True):
        self.ball_x = W//2
        self.ball_y = H//2
        self.ball_vx = 6 if right else -6
        self.ball_vy = random.choice([-4, -3, 3, 4])

    def to_dict(self):
        return {
            "type":"state",
            "ball":[self.ball_x, self.ball_y],
            "p1_y": self.p1_y,
            "p2_y": self.p2_y,
            "score":[self.s1, self.s2],
            "running": self.running,
            "winner": self.winner
        }

class ServerCore:
    def __init__(self, app):
        self.app = app
        self.sock = None
        self.client = None
        self.addr = None
        self.reader = None
        self.q = queue.Queue()
        self.buffer = ""
        self.running = False
        self.last_send = 0

    def start(self):
        if self.running: return
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((HOST, PORT))
        self.sock.listen(1)
        self.running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self):
        self.app.set_status("في انتظار اتصال اللاعب 2...")
        try:
            conn, addr = self.sock.accept()
            self.client = conn
            self.addr = addr
            self.app.set_status(f"متصل بـ {addr[0]}:{addr[1]}")
            self.reader = threading.Thread(target=self._read_loop, daemon=True)
            self.reader.start()
        except OSError:
            return

    def _read_loop(self):
        c = self.client
        c.settimeout(1.0)
        try:
            while self.running:
                try:
                    data = c.recv(4096)
                    if not data: break
                    self.buffer += data.decode("utf-8", errors="ignore")
                    while "\n" in self.buffer:
                        line, self.buffer = self.buffer.split("\n", 1)
                        if not line.strip(): continue
                        try:
                            msg = json.loads(line)
                            self.q.put(msg)
                        except json.JSONDecodeError:
                            pass
                except socket.timeout:
                    continue
        except Exception:
            pass
        self.app.set_status("انقطع اتصال اللاعب 2")
        try: c.close()
        except Exception: pass
        self.client = None

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                self._handle(msg)
        except queue.Empty:
            pass

    def _handle(self, msg):
        t = msg.get("type")
        if t == "paddle":
            y = msg.get("p2_y")
            if isinstance(y, (int,float)):
                self.app.game.p2_y = max(PADDLE_H//2, min(H - PADDLE_H//2, int(y)))
        elif t == "chat":
            txt = msg.get("text","")
            self.app.append_chat(f"P2: {txt}")
            self.send({"type":"chat","from":"P2","text":txt})
        elif t == "new":
            self.app.game.reset()
            self.send(self.app.game.to_dict())

    def send(self, obj):
        if not self.client: return
        try:
            self.client.sendall(jd(obj))
        except Exception:
            self.app.set_status("تعذر الإرسال إلى العميل")

    def maybe_send_state(self):
        if not self.client: return
        now = time.time()
        if now - self.last_send >= 1.0/STATE_HZ:
            self.last_send = now
            self.send(self.app.game.to_dict())

    def stop(self):
        self.running = False
        try:
            if self.client: self.client.close()
        except Exception: pass
        try:
            if self.sock: self.sock.close()
        except Exception: pass

class AppTk:
    def __init__(self, root):
        self.root = root
        root.title("Ping Pong Server (P1)")
        root.geometry("1000x600")

        self.game = Game()
        self.net = ServerCore(self)

        self._build_ui()

        self.root.bind("<KeyPress-w>", lambda e: self._move_p1(-30))
        self.root.bind("<KeyPress-s>", lambda e: self._move_p1(30))
        self.root.bind("<KeyPress-Up>", lambda e: self._move_p1(-30))
        self.root.bind("<KeyPress-Down>", lambda e: self._move_p1(30))

        self._loop()
        self._poll()

    def _build_ui(self):
        top = ttk.Frame(self.root)
        top.pack(side=tk.TOP, fill=tk.X, padx=10, pady=8)

        ip = get_local_ip()
        ttk.Label(top, text=f"IP المحلي: {ip}:{PORT}").pack(side=tk.LEFT)
        self.status_var = tk.StringVar(value="الخادم متوقف")
        ttk.Label(top, textvariable=self.status_var, foreground="#555").pack(side=tk.LEFT, padx=20)
        ttk.Button(top, text="ابدأ الخادم", command=self.start_server).pack(side=tk.RIGHT)
        ttk.Button(top, text="لعبة جديدة", command=self.new_game).pack(side=tk.RIGHT, padx=5)

        mid = ttk.Frame(self.root)
        mid.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(mid)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.canvas = tk.Canvas(left, width=W, height=H, bg="white", highlightthickness=1, highlightbackground="#ccc")
        self.canvas.pack()

        right = ttk.Frame(mid, width=280)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=5, pady=5)

        ttk.Label(right, text="المحادثة").pack(anchor="w")
        self.chat = ScrolledText(right, width=36, height=24, state="disabled", wrap="word")
        self.chat.pack(fill=tk.BOTH, expand=True, pady=4)
        row = ttk.Frame(right)
        row.pack(fill=tk.X)
        self.entry = ttk.Entry(row)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(row, text="إرسال", command=self.send_chat).pack(side=tk.LEFT, padx=4)

        legend = ttk.Label(self.root, text="Controls: W/S أو ↑/↓ لتحريك مضرب اللاعب 1", foreground="#666")
        legend.pack(side=tk.BOTTOM, pady=6)

        self._draw()

    def set_status(self, s):
        self.status_var.set(s)

    def start_server(self):
        self.net.start()
        self.set_status("الخادم يعمل")

    def new_game(self):
        self.game.reset()

    def _move_p1(self, dy):
        self.game.p1_y = max(PADDLE_H//2, min(H - PADDLE_H//2, self.game.p1_y + dy))

    def send_chat(self):
        txt = self.entry.get().strip()
        if not txt: return
        self.entry.delete(0, tk.END)
        self.append_chat(f"P1: {txt}")
        self.net.send({"type":"chat","text":txt})

    def append_chat(self, line):
        self.chat.config(state="normal")
        self.chat.insert("end", line + "\n")
        self.chat.see("end")
        self.chat.config(state="disabled")

    def _draw(self):
        self.canvas.delete("all")
        self.canvas.create_rectangle(0,0,W,H, fill="#f9f9f9", outline="")
        for y in range(0, H, 20):
            self.canvas.create_line(W//2, y, W//2, y+10, fill="#ddd", width=3)

        self.canvas.create_rectangle(P1_X-PADDLE_W//2, self.game.p1_y-PADDLE_H//2,
                                     P1_X+PADDLE_W//2, self.game.p1_y+PADDLE_H//2,
                                     fill="#1976d2", outline="")
        self.canvas.create_rectangle(P2_X-PADDLE_W//2, self.game.p2_y-PADDLE_H//2,
                                     P2_X+PADDLE_W//2, self.game.p2_y+PADDLE_H//2,
                                     fill="#e53935", outline="")
        x,y = self.game.ball_x, self.game.ball_y
        self.canvas.create_oval(x-BALL_R, y-BALL_R, x+BALL_R, y+BALL_R, fill="#333", outline="")

        self.canvas.create_text(W*0.25, 40, text=str(self.game.s1), font=("Segoe UI", 26), fill="#1976d2")
        self.canvas.create_text(W*0.75, 40, text=str(self.game.s2), font=("Segoe UI", 26), fill="#e53935")

        if self.game.winner:
            txt = "🎉 فاز اللاعب 1!" if self.game.winner == "P1" else "🎉 فاز اللاعب 2!"
            self.canvas.create_text(W/2, H/2, text=txt, font=("Segoe UI", 28), fill="#333")

    def _loop(self):
        self.game.step()
        self._draw()
        self.net.maybe_send_state()
        self.root.after(int(1000/FPS), self._loop)

    def _poll(self):
        self.net.poll()
        self.root.after(30, self._poll)

def main():
    root = tk.Tk()
    app = AppTk(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.net.stop(), root.destroy()))
    root.mainloop()

if __name__ == "__main__":
    main()
