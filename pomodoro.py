import customtkinter as ctk
import tkinter as tk
import json
import os
import winsound
import math
from datetime import date
from enum import Enum

# ── Apple liquid-glass palette ────────────────────────────────
BG = "#F0F0F3"
CARD_BG = "#FFFFFF"
TEXT_PRIMARY = "#1D1D1F"
TEXT_SECONDARY = "#8E8E93"
BORDER = "#E5E5EA"
GREEN = "#34C759"
BLUE = "#007AFF"
ORANGE = "#FF9500"
RED = "#FF3B30"

RING_RADIUS = 110
RING_WIDTH = 10
CANVAS_SIZE = 2 * (RING_RADIUS + RING_WIDTH + 10)

SETTINGS_FILE = "pomodoro_settings.json"
STATS_FILE = "pomodoro_stats.json"


class TimerState(Enum):
    IDLE = "待机"
    WORKING = "工作中"
    SHORT_BREAK = "短休息"
    LONG_BREAK = "长休息"


RING_COLORS = {
    TimerState.IDLE:        ("#D1D1D6", "#D1D1D6"),
    TimerState.WORKING:     (GREEN, "#D1D1D6"),
    TimerState.SHORT_BREAK: (BLUE, "#D1D1D6"),
    TimerState.LONG_BREAK:  (ORANGE, "#D1D1D6"),
}
PAUSED_COLOR = RED


class PomodoroApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("番茄钟")
        self.geometry("400x620")
        self.resizable(False, False)
        self.configure(fg_color=BG)

        # ── data ──────────────────────────────────────────
        self.settings = {"work_min": 25, "short_break_min": 5, "long_break_min": 15}
        self.stats = {"today_date": "", "completed_pomodoros": 0, "total_focus_seconds": 0}
        self.load_data()
        self.check_day_reset()

        # ── timer state ───────────────────────────────────
        self.timer_state = TimerState.IDLE
        self.paused = False
        self.remaining = self.settings["work_min"] * 60
        self._total_seconds = self.remaining     # denominator for ring progress
        self.cycle_round = 0
        self.timer_job = None

        # ── build UI ──────────────────────────────────────
        self.build_ui()
        self.update_display()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ══════════════════════════════════════════════════════════
    #  UI construction
    # ══════════════════════════════════════════════════════════

    def build_ui(self):
        # ── title ─────────────────────────────────────────
        self.title_label = ctk.CTkLabel(
            self, text="番茄钟",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.title_label.pack(pady=(24, 0))

        # ── ring timer ────────────────────────────────────
        self.canvas = tk.Canvas(
            self, width=CANVAS_SIZE, height=CANVAS_SIZE,
            bg=BG, highlightthickness=0,
        )
        self.canvas.pack(pady=(8, 0))

        cx = CANVAS_SIZE // 2
        cy = CANVAS_SIZE // 2
        r = RING_RADIUS
        x1, y1 = cx - r, cy - r
        x2, y2 = cx + r, cy + r

        # background track
        self.canvas.create_arc(
            x1, y1, x2, y2, start=90, extent=-359.9,
            outline="#D1D1D6", width=RING_WIDTH, style="arc",
            tags="bg_ring",
        )

        # progress arc
        self.progress_ring = self.canvas.create_arc(
            x1, y1, x2, y2, start=90, extent=-359.9,
            outline=GREEN, width=RING_WIDTH, style="arc",
        )

        # center time text
        self.time_text = self.canvas.create_text(
            cx, cy - 8,
            text="25:00",
            font=("Segoe UI", 40, "bold"),
            fill=TEXT_PRIMARY,
        )

        # center status text
        self.status_text = self.canvas.create_text(
            cx, cy + 30,
            text="准备就绪",
            font=("Segoe UI", 12),
            fill=TEXT_SECONDARY,
        )

        # ── round indicator ───────────────────────────────
        self.round_label = ctk.CTkLabel(
            self, text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
        )
        self.round_label.pack(pady=(4, 6))

        # ── control buttons ───────────────────────────────
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=4)

        btn_style = {"width": 72, "height": 36, "corner_radius": 18,
                     "font": ctk.CTkFont(family="Segoe UI", size=12)}

        self.start_btn = ctk.CTkButton(
            btn_frame, text="开始", fg_color=GREEN, hover_color="#2DA84D",
            command=self.on_start, **btn_style,
        )
        self.start_btn.pack(side="left", padx=4)

        self.pause_btn = ctk.CTkButton(
            btn_frame, text="暂停", fg_color="#AEAEB2", hover_color="#8E8E93",
            command=self.on_pause, state="disabled", **btn_style,
        )
        self.pause_btn.pack(side="left", padx=4)

        self.reset_btn = ctk.CTkButton(
            btn_frame, text="重置", fg_color="#AEAEB2", hover_color="#8E8E93",
            command=self.on_reset, **btn_style,
        )
        self.reset_btn.pack(side="left", padx=4)

        self.skip_btn = ctk.CTkButton(
            btn_frame, text="跳过", fg_color=ORANGE, hover_color="#E68600",
            command=self.on_skip, state="disabled", **btn_style,
        )
        self.skip_btn.pack(side="left", padx=4)

        # ── settings card ─────────────────────────────────
        self._build_card(
            "设置",
            [
                ("工作时长", "分钟", self.settings["work_min"], "work_entry"),
                ("短休息",   "分钟", self.settings["short_break_min"], "short_entry"),
                ("长休息",   "分钟", self.settings["long_break_min"], "long_entry"),
            ],
            save_btn=True,
        )

        # ── stats card ────────────────────────────────────
        self._build_card(
            "今日统计",
            [],
            save_btn=False,
        )
        self.stats_pomo_label = ctk.CTkLabel(
            self.stats_content, text="", font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
        )
        self.stats_pomo_label.pack(anchor="w", padx=16, pady=(0, 2))
        self.stats_focus_label = ctk.CTkLabel(
            self.stats_content, text="", font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
        )
        self.stats_focus_label.pack(anchor="w", padx=16, pady=(0, 12))

    def _build_card(self, title, rows, save_btn):
        card = ctk.CTkFrame(
            self, fg_color=CARD_BG, corner_radius=16,
            border_width=1, border_color=BORDER,
        )
        card.pack(pady=(10, 0), padx=24, fill="x")

        ctk.CTkLabel(
            card, text=title,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=16, pady=(12, 6))

        self.settings_entries = getattr(self, "settings_entries", {})
        for label, unit, val, attr in rows:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=2)
            ctk.CTkLabel(
                row, text=label, font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=TEXT_SECONDARY,
            ).pack(side="left")
            right = ctk.CTkFrame(row, fg_color="transparent")
            right.pack(side="right")
            entry = ctk.CTkEntry(
                right, width=52, height=28, corner_radius=8,
                border_color=BORDER, fg_color="#F9F9FB",
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=TEXT_PRIMARY,
            )
            entry.insert(0, str(val))
            entry.pack(side="left", padx=(0, 4))
            ctk.CTkLabel(
                right, text=unit, font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=TEXT_SECONDARY,
            ).pack(side="left")
            self.settings_entries[attr] = entry

        if save_btn:
            ctk.CTkButton(
                card, text="保存设置", width=80, height=28, corner_radius=14,
                fg_color="#AEAEB2", hover_color="#8E8E93",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=self.on_save_settings,
            ).pack(pady=(4, 12))
        else:
            self.stats_content = card

    # ══════════════════════════════════════════════════════════
    #  Display
    # ══════════════════════════════════════════════════════════

    def update_display(self):
        # ── ring ──────────────────────────────────────────
        fraction = self.remaining / max(self._total_seconds, 1)

        if self.paused:
            front_color = PAUSED_COLOR
        else:
            front_color = RING_COLORS[self.timer_state][0]

        self.canvas.itemconfig(
            self.progress_ring,
            outline=front_color,
            start=90,
            extent=-359.9 * fraction,
        )

        # time text
        mins, secs = divmod(self.remaining, 60)
        self.canvas.itemconfig(self.time_text, text=f"{mins:02d}:{secs:02d}")

        # status text
        if self.paused:
            status = "已暂停"
            status_color = PAUSED_COLOR
        else:
            status = self.timer_state.value
            status_color = RING_COLORS[self.timer_state][0]
            if self.timer_state == TimerState.IDLE:
                status_color = TEXT_SECONDARY

        self.canvas.itemconfig(self.status_text, text=status, fill=status_color)

        # ── round ─────────────────────────────────────────
        if self.timer_state in (TimerState.WORKING, TimerState.SHORT_BREAK, TimerState.LONG_BREAK) or self.paused:
            self.round_label.configure(
                text=f"第 {self.cycle_round + 1}/4 轮 · 完成后进入长休息"
            )
        else:
            self.round_label.configure(text="")

        # ── buttons ───────────────────────────────────────
        if self.timer_state == TimerState.IDLE:
            self.start_btn.configure(text="开始", fg_color=GREEN, state="normal")
            self.pause_btn.configure(state="disabled")
            self.skip_btn.configure(state="disabled")
        elif self.paused:
            self.start_btn.configure(text="继续", fg_color=GREEN, state="normal")
            self.pause_btn.configure(state="disabled")
            self.skip_btn.configure(state="normal" if self._paused_from_break() else "disabled")
        else:
            self.start_btn.configure(state="disabled")
            self.pause_btn.configure(state="normal")
            is_break = self.timer_state in (TimerState.SHORT_BREAK, TimerState.LONG_BREAK)
            self.skip_btn.configure(state="normal" if is_break else "disabled")

        # ── stats ─────────────────────────────────────────
        self.stats_pomo_label.configure(
            text=f"完成番茄: {self.stats['completed_pomodoros']} 个"
        )
        focus_min = self.stats["total_focus_seconds"] // 60
        self.stats_focus_label.configure(text=f"专注时长: {focus_min} 分钟")

    # ══════════════════════════════════════════════════════════
    #  Timer engine
    # ══════════════════════════════════════════════════════════

    def tick(self):
        if self.remaining > 0:
            self.remaining -= 1
            self.update_display()
            self.timer_job = self.after(1000, self.tick)
        else:
            self._on_timer_end()

    def _on_timer_end(self, notify=True):
        if notify:
            self._notify()

        if self.timer_state == TimerState.WORKING:
            self.stats["completed_pomodoros"] += 1
            self.stats["total_focus_seconds"] += self.settings["work_min"] * 60
            self.cycle_round += 1

            if self.cycle_round >= 4:
                self._transition_to(TimerState.LONG_BREAK)
            else:
                self._transition_to(TimerState.SHORT_BREAK)

        elif self.timer_state == TimerState.SHORT_BREAK:
            self._transition_to(TimerState.WORKING)

        elif self.timer_state == TimerState.LONG_BREAK:
            self.cycle_round = 0
            self._transition_to(TimerState.WORKING)

        self.save_data()
        self.update_display()

    def _transition_to(self, new_state: TimerState):
        self.timer_state = new_state
        self.paused = False
        if new_state == TimerState.WORKING:
            self.remaining = self.settings["work_min"] * 60
        elif new_state == TimerState.SHORT_BREAK:
            self.remaining = self.settings["short_break_min"] * 60
        elif new_state == TimerState.LONG_BREAK:
            self.remaining = self.settings["long_break_min"] * 60
        self._total_seconds = self.remaining
        self.timer_job = self.after(1000, self.tick)

    def _paused_from_break(self):
        return self.timer_state in (TimerState.SHORT_BREAK, TimerState.LONG_BREAK)

    def _notify(self):
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass

        if self.timer_state == TimerState.WORKING:
            msg = "工作时间结束！休息一下吧 ☕"
        elif self.timer_state == TimerState.SHORT_BREAK:
            msg = "休息结束，开始工作！💪"
        else:
            msg = "长休息结束，开始新一轮！🚀"

        popup = ctk.CTkToplevel(self)
        popup.title("番茄钟提醒")
        popup.geometry("280x120")
        popup.configure(fg_color=CARD_BG)
        popup.attributes("-topmost", True)
        popup.after(150, lambda: popup.lift())

        ctk.CTkLabel(
            popup, text=msg, font=ctk.CTkFont(family="Segoe UI", size=14),
            text_color=TEXT_PRIMARY, wraplength=240,
        ).pack(expand=True)

        ctk.CTkButton(
            popup, text="知道了", command=popup.destroy, width=80,
            corner_radius=14, fg_color=GREEN,
        ).pack(pady=(0, 16))

    # ══════════════════════════════════════════════════════════
    #  Button handlers
    # ══════════════════════════════════════════════════════════

    def on_start(self):
        if self.timer_state == TimerState.IDLE:
            self.remaining = self.settings["work_min"] * 60
            self._total_seconds = self.remaining
            self._transition_to(TimerState.WORKING)
        elif self.paused:
            self.paused = False
            self.timer_job = self.after(1000, self.tick)
        self.update_display()

    def on_pause(self):
        if not self.paused and self.timer_job is not None:
            self.after_cancel(self.timer_job)
            self.timer_job = None
            self.paused = True
            self.update_display()

    def on_reset(self):
        if self.timer_job is not None:
            self.after_cancel(self.timer_job)
            self.timer_job = None
        self.timer_state = TimerState.IDLE
        self.paused = False
        self.remaining = self.settings["work_min"] * 60
        self._total_seconds = self.remaining
        self.cycle_round = 0
        self.update_display()

    def on_skip(self):
        if self.paused and self._paused_from_break():
            self.paused = False
        if self.timer_state in (TimerState.SHORT_BREAK, TimerState.LONG_BREAK):
            if self.timer_job is not None:
                self.after_cancel(self.timer_job)
                self.timer_job = None
            self._on_timer_end(notify=False)

    def on_save_settings(self):
        entries = self.settings_entries
        try:
            w = int(entries["work_entry"].get())
            s = int(entries["short_entry"].get())
            l = int(entries["long_entry"].get())
            if w < 1 or s < 1 or l < 1:
                raise ValueError
        except ValueError:
            return

        self.settings["work_min"] = w
        self.settings["short_break_min"] = s
        self.settings["long_break_min"] = l

        if self.timer_state == TimerState.IDLE:
            self.remaining = w * 60
            self._total_seconds = self.remaining

        self.save_data()
        self.update_display()

    # ══════════════════════════════════════════════════════════
    #  Persistence
    # ══════════════════════════════════════════════════════════

    def load_data(self):
        for fname, target in [(SETTINGS_FILE, self.settings), (STATS_FILE, self.stats)]:
            if os.path.exists(fname):
                try:
                    with open(fname, "r", encoding="utf-8") as f:
                        target.update(json.load(f))
                except (json.JSONDecodeError, IOError):
                    pass

    def save_data(self):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, ensure_ascii=False, indent=2)
        with open(STATS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.stats, f, ensure_ascii=False, indent=2)

    def check_day_reset(self):
        today = str(date.today())
        if self.stats.get("today_date") != today:
            self.stats["today_date"] = today
            self.stats["completed_pomodoros"] = 0
            self.stats["total_focus_seconds"] = 0

    def on_close(self):
        if self.timer_job is not None:
            self.after_cancel(self.timer_job)
        self.save_data()
        self.destroy()


if __name__ == "__main__":
    app = PomodoroApp()
    app.mainloop()
