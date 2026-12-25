"""Application entry controller, system tray icon, rich context menu, and single-instance lock."""

from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .brain import PopoBrain
from .config import (
    ASSETS_DIR,
    OutfitMode,
    PetSettings,
    SeasonMode,
    is_autostart_enabled,
    season_label_cn,
    set_autostart_enabled,
)
from .dialogue import pick_line
from .pet_window import PopoPetWindow
from .sprites import SpriteBank

IPC_SERVER_NAME = "PopoDesktopPet_SingleInstance_v1"


class PopoAppController(QObject):
    """Coordinates Popo's window, system tray icon, context menus, and persisted settings."""

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.settings = PetSettings.load()
        self.sprites = SpriteBank(ASSETS_DIR)
        self.brain = PopoBrain(self.settings)
        self.window = PopoPetWindow(
            sprites=self.sprites,
            brain=self.brain,
            settings=self.settings,
            menu_builder=self.build_menu,
        )

        # System tray icon so Popo is always controllable even in Click-Through mode!
        self.tray = QSystemTrayIcon(self.sprites.make_tray_icon(), self)
        self.tray.setToolTip("Popo 桌面宠物（右键菜单 / 双击呼唤）")
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self.tray.show()

        # Single-instance listener
        self._server = QLocalServer(self)
        QLocalServer.removeServer(IPC_SERVER_NAME)
        self._server.listen(IPC_SERVER_NAME)
        self._server.newConnection.connect(self._on_second_instance)

        self.window.show()

    def _on_second_instance(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn is not None:
            conn.close()
            conn.deleteLater()
        self.window.show()
        self.window.raise_()
        self.window.say("我在这里陪着你呀~", 2.8)
        self.window.spawn_particle("heart", 2)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Context:
            self._rebuild_tray_menu()
        elif reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            if self.settings.click_through:
                # Clicking tray icon when in click-through mode makes it super easy to recover!
                self._toggle_click_through(False)
            elif not self.window.isVisible():
                self.window.show()
            else:
                self.window.raise_()
                self.window.say("喵~ 我在呢！", 2.2)

    def _rebuild_tray_menu(self) -> None:
        menu = self.build_menu()
        self.tray.setContextMenu(menu)

    def build_menu(self) -> QMenu:
        menu = QMenu()
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #FFFBF4;
                color: #3D2F2A;
                border: 1.5px solid #CBB9AA;
                border-radius: 10px;
                padding: 6px;
                font-family: "Microsoft YaHei UI";
                font-size: 9.5pt;
            }
            QMenu::item {
                padding: 6px 22px 6px 14px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #F4E6D6;
                color: #2B1F1B;
            }
            QMenu::item:disabled {
                color: #8C7769;
                font-weight: bold;
            }
            QMenu::separator {
                height: 1px;
                background: #E6D8CB;
                margin: 5px 8px;
            }
            """
        )

        # Live status header
        season_text = season_label_cn(self.brain.season)
        mood = int(round(self.brain.mood))
        patience = int(round(self.brain.patience))
        header = QAction(f"🐱 Popo (3岁) · {season_text}", menu)
        header.setEnabled(False)
        menu.addAction(header)

        outfit_badge = "🧥 小棉袄" if self.settings.should_wear_sweater() else "🐱 原毛毛"
        stats = QAction(f"   心情 {mood}  |  耐心 {patience}  |  {outfit_badge}", menu)
        stats.setEnabled(False)
        menu.addAction(stats)
        menu.addSeparator()

        # Quick one-click outfit toggle (works immediately in ALL modes & seasons!)
        act_wear_now = QAction("🧥 穿上橘棕色小棉袄", menu)
        act_wear_now.setCheckable(True)
        act_wear_now.setChecked(self.settings.should_wear_sweater())
        act_wear_now.triggered.connect(self._toggle_wear_sweater_now)
        menu.addAction(act_wear_now)
        menu.addSeparator()

        # Fun interactive actions
        act_treat = QAction("🍖 抛一颗冻干 (双击Popo也可)", menu)
        act_treat.triggered.connect(self.window.toss_treat_near_popo)
        menu.addAction(act_treat)

        act_pet = QAction("✋ 顺毛摸摸头", menu)
        act_pet.triggered.connect(self.window.trigger_pet)
        menu.addAction(act_pet)

        act_bite = QAction("🦷 伸手逗逗她 (小心轻咬)", menu)
        act_bite.triggered.connect(self.window.trigger_gentle_bite)
        menu.addAction(act_bite)
        menu.addSeparator()

        # Work companion modes
        act_sync = QAction("⌨️ 一起办公 (全身敲键盘 + 动鼠标同步)", menu)
        act_sync.setCheckable(True)
        act_sync.setChecked(self.settings.work_sync_mode)
        act_sync.triggered.connect(self._toggle_work_sync)
        menu.addAction(act_sync)

        act_peek = QAction("👀 监工模式 (任务栏边暗中观察)", menu)
        act_peek.setCheckable(True)
        act_peek.setChecked(self.settings.work_peek_mode)
        act_peek.triggered.connect(self._toggle_work_peek)
        menu.addAction(act_peek)

        act_gaze = QAction("👁️ 眼神和头跟随鼠标", menu)
        act_gaze.setCheckable(True)
        act_gaze.setChecked(self.settings.follow_cursor_gaze)
        act_gaze.triggered.connect(self._toggle_cursor_gaze)
        menu.addAction(act_gaze)

        act_quiet = QAction("🤫 安静陪伴 (工作时不乱跑)", menu)
        act_quiet.setCheckable(True)
        act_quiet.setChecked(self.settings.quiet_companion)
        act_quiet.triggered.connect(self._toggle_quiet)
        menu.addAction(act_quiet)

        act_pass = QAction("🖱️ 鼠标穿透 (防误触，托盘点我恢复)", menu)
        act_pass.setCheckable(True)
        act_pass.setChecked(self.settings.click_through)
        act_pass.triggered.connect(self._toggle_click_through)
        menu.addAction(act_pass)

        act_top = QAction("📌 始终置顶", menu)
        act_top.setCheckable(True)
        act_top.setChecked(self.settings.always_on_top)
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_bubbles = QAction("💬 显示对话气泡", menu)
        act_bubbles.setCheckable(True)
        act_bubbles.setChecked(self.settings.show_bubbles)
        act_bubbles.triggered.connect(self._toggle_bubbles)
        menu.addAction(act_bubbles)
        menu.addSeparator()

        # Season & Outfit submenu
        season_menu = menu.addMenu("🌤️ 季节与穿搭")
        season_group = QActionGroup(season_menu)
        season_group.setExclusive(True)
        season_choices: list[tuple[SeasonMode, str]] = [
            ("auto", f"🗓️ 自动跟随现实季节 ({season_label_cn(PetSettings(season_mode='auto').effective_season())})"),
            ("winter", "❄️ 冬天模式（很粘人 · 爱被抱）"),
            ("summer", "☀️ 夏天模式（趴地板 · 拒绝被抱）"),
            ("mild", "🌸 春秋模式（3岁活泼日常）"),
        ]
        for mode, label in season_choices:
            act = QAction(label, season_menu)
            act.setCheckable(True)
            act.setChecked(self.settings.season_mode == mode)
            act.triggered.connect(lambda _chk=False, m=mode: self._set_season_mode(m))
            season_group.addAction(act)
            season_menu.addAction(act)

        season_menu.addSeparator()
        outfit_group = QActionGroup(season_menu)
        outfit_group.setExclusive(True)
        outfit_choices: list[tuple[OutfitMode, str]] = [
            ("auto", "🗓️ 冬天自动穿小棉袄（其他季节不穿）"),
            ("always", "🧡 一直穿着橘棕色小棉袄（全季节）"),
            ("never", "🐱 暂不穿衣服（展示原毛毛）"),
        ]
        cur_outfit = self.settings.outfit_mode
        for omode, olabel in outfit_choices:
            act = QAction(olabel, season_menu)
            act.setCheckable(True)
            act.setChecked(cur_outfit == omode)
            act.triggered.connect(lambda _chk=False, m=omode: self._set_outfit_mode(m))
            outfit_group.addAction(act)
            season_menu.addAction(act)

        # Size submenu
        size_menu = menu.addMenu("🔍 体型大小")
        size_group = QActionGroup(size_menu)
        size_group.setExclusive(True)
        for val, label in ((0.75, "小号（紧凑办公）"), (1.0, "中号（推荐）"), (1.25, "大号（清晰吸猫）")):
            act = QAction(label, size_menu)
            act.setCheckable(True)
            act.setChecked(abs(self.settings.scale - val) < 0.05)
            act.triggered.connect(lambda _chk=False, v=val: self._set_scale(v))
            size_group.addAction(act)
            size_menu.addAction(act)

        # Break reminder submenu
        rem_menu = menu.addMenu("⏰ 工作护眼/喝水提醒")
        rem_group = QActionGroup(rem_menu)
        rem_group.setExclusive(True)
        for mins, label in ((0, "关闭提醒"), (30, "每 30 分钟"), (45, "每 45 分钟（推荐）"), (60, "每 60 分钟")):
            act = QAction(label, rem_menu)
            act.setCheckable(True)
            act.setChecked(self.settings.work_reminder_minutes == mins)
            act.triggered.connect(lambda _chk=False, m=mins: self._set_reminder(m))
            rem_group.addAction(act)
            rem_menu.addAction(act)

        menu.addSeparator()

        act_autostart = QAction("🚀 开机自动启动", menu)
        act_autostart.setCheckable(True)
        act_autostart.setChecked(is_autostart_enabled())
        act_autostart.triggered.connect(self._toggle_autostart)
        menu.addAction(act_autostart)

        act_reset = QAction("📍 回到屏幕右下角", menu)
        act_reset.triggered.connect(self.window.reset_to_corner)
        menu.addAction(act_reset)

        act_quit = QAction("👋 让Popo先去休息（退出）", menu)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)
        return menu

    # --- Menu Handlers ---

    def _set_season_mode(self, mode: SeasonMode) -> None:
        was_wearing = self.settings.should_wear_sweater()
        self.settings.season_mode = mode
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        if not self.settings.work_peek_mode and not self.settings.work_sync_mode:
            s = self.brain.season
            if s == "summer":
                self.brain.enter_state("summer_sploot", 15.0)
                self.window.say(pick_line("greet_summer"), 3.6)
            elif s == "winter":
                self.brain.enter_state("winter_clingy", 10.0)
                self.window.say(pick_line("greet_winter"), 3.6)
                self.window.spawn_particle("heart", 2)
            else:
                self.brain.enter_state("idle", 7.0)
                self.window.say(pick_line("greet_mild"), 3.2)
        elif self.settings.work_sync_mode:
            s = self.brain.season
            if s == "summer":
                self.window.say("已切到夏天模式！敲键盘可以，但不许抱我哦~", 3.4)
            elif s == "winter":
                self.window.say("已切到冬天模式！上班陪你敲键盘，抱我也开心~", 3.4)
            else:
                self.window.say("已切到春秋活泼模式！一起搬砖~", 3.0)
        if now_wearing and not was_wearing:
            self.window.spawn_particle("sparkle", 2)
        self.window.update()
        self._rebuild_tray_menu()

    def _toggle_wear_sweater_now(self, checked: bool) -> None:
        self.settings.set_wearing_sweater_now(checked)
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        self.window.say(pick_line("sweater_on" if now_wearing else "sweater_off"), 2.8)
        if now_wearing:
            self.window.spawn_particle("sparkle", 2)
        self.window.update()
        self._rebuild_tray_menu()

    def _set_outfit_mode(self, mode: OutfitMode) -> None:
        was_wearing = self.settings.should_wear_sweater()
        self.settings.set_outfit_mode(mode)
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        if now_wearing != was_wearing:
            self.window.say(pick_line("sweater_on" if now_wearing else "sweater_off"), 2.8)
            if now_wearing:
                self.window.spawn_particle("sparkle", 2)
        elif mode == "auto":
            self.window.say("好哒！已设为冬天自动穿小棉袄~", 2.6)
        elif mode == "always":
            self.window.say("好哒！四季都穿着橘棕色小棉袄陪你~", 2.8)
            self.window.spawn_particle("sparkle", 2)
        else:
            self.window.say("好哒！暂时都不穿衣服，展示原毛毛~", 2.6)
        self.window.update()
        self._rebuild_tray_menu()

    def _toggle_work_sync(self, checked: bool) -> None:
        self.settings.work_sync_mode = checked
        if checked:
            self.settings.work_peek_mode = False
        self.settings.save()
        if checked:
            self.brain.enter_state("work_desk_idle", 9999.0)
            self.window.refresh_settings(reposition_floor=True)
            self.window.say(pick_line("work_sync_on"), 3.4)
            self.window.spawn_particle("sparkle", 2)
        else:
            s = self.brain.season
            self.brain.enter_state("summer_sploot" if s == "summer" else "idle", 6.0)
            self.window.refresh_settings(reposition_floor=True)
            self.window.say(pick_line("work_sync_off"), 2.8)
        self._rebuild_tray_menu()

    def _toggle_work_peek(self, checked: bool) -> None:
        self.settings.work_peek_mode = checked
        if checked:
            self.settings.work_sync_mode = False
        self.settings.save()
        if checked:
            self.brain.enter_state("peek_work", 9999.0)
            self.window.refresh_settings(reposition_floor=True)
            self.window.say(pick_line("peek_work"), 3.4)
        else:
            s = self.brain.season
            self.brain.enter_state("summer_sploot" if s == "summer" else "idle", 6.0)
            self.window.refresh_settings(reposition_floor=True)
            self.window.say("跳出来活动一下！", 2.4)
        self._rebuild_tray_menu()

    def _toggle_quiet(self, checked: bool) -> None:
        self.settings.quiet_companion = checked
        self.settings.save()
        self.window.say("好哒，我安安静静陪你工作~" if checked else "好耶，可以自由溜达啦！", 2.8)
        self._rebuild_tray_menu()

    def _toggle_cursor_gaze(self, checked: bool) -> None:
        self.settings.follow_cursor_gaze = checked
        self.settings.save()
        self.window.say("盯住你的鼠标啦！头和眼睛都会跟着转~" if checked else "好哒，先专心看前面~", 2.8)
        self.window.update()
        self._rebuild_tray_menu()

    def _toggle_click_through(self, checked: bool) -> None:
        self.settings.click_through = checked
        self.settings.save()
        self.window.refresh_settings(reposition_floor=False)
        if checked:
            self.tray.showMessage(
                "Popo 鼠标穿透已开启",
                "鼠标可以直接穿透Popo点击后方窗口。单击右下角托盘里的Popo图标即可恢复互动~",
                self.sprites.make_tray_icon(),
                3500,
            )
        else:
            self.window.say("恢复互动啦！快来摸摸我~", 2.6)
        self._rebuild_tray_menu()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.settings.always_on_top = checked
        self.settings.save()
        self.window.refresh_settings(reposition_floor=False)
        self._rebuild_tray_menu()

    def _toggle_bubbles(self, checked: bool) -> None:
        self.settings.show_bubbles = checked
        self.settings.save()
        if checked:
            self.window.say("又可以跟你聊天啦~", 2.4)
        else:
            self.window.update()
        self._rebuild_tray_menu()

    def _set_scale(self, val: float) -> None:
        self.settings.scale = val
        self.settings.save()
        self.sprites.clear_scale_cache()
        self.window.refresh_settings(reposition_floor=True)
        self._rebuild_tray_menu()

    def _set_reminder(self, mins: int) -> None:
        self.settings.work_reminder_minutes = mins
        self.brain.work_timer = 0.0
        self.settings.save()
        if mins > 0:
            self.window.say(f"记住啦！每 {mins} 分钟提醒你喝水护眼~", 2.8)
        else:
            self.window.say("已关闭定时提醒，专心工作吧~", 2.4)
        self._rebuild_tray_menu()

    def _toggle_autostart(self, checked: bool) -> None:
        ok = set_autostart_enabled(checked)
        if ok:
            self.window.say("开机就能见到我啦~" if checked else "已取消开机自启", 2.6)
        self._rebuild_tray_menu()

    def _quit(self) -> None:
        self.tray.hide()
        self.window.close()
        self.app.quit()


def _ping_existing_instance() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(IPC_SERVER_NAME)
    if sock.waitForConnected(250):
        sock.disconnectFromServer()
        return True
    return False


def run_app() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("PopoDesktopPet")

    if _ping_existing_instance():
        return 0

    controller = PopoAppController(app)
    # Keep reference alive
    app._popo_controller = controller  # type: ignore[attr-defined]
    return app.exec()
