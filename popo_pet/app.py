"""Application controller supporting single Popo OR custom multi-pet squads (together / shift + custom behaviors)."""

from __future__ import annotations

import hashlib
import sys

from PySide6.QtCore import QObject, QTimer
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
from .profile import CustomBehaviorSpec, PetSpec, TeamProfile, load_team_profile
from .sprites import OUTFIT_SPEECH_MAP, SpriteBank


def _ipc_name_for_profile(profile: TeamProfile) -> str:
    if not profile.is_custom:
        return "PopoDesktopPet_SingleInstance_v1"
    h = hashlib.md5(profile.app_title.encode("utf-8")).hexdigest()[:10]
    return f"CustomDesktopPet_Instance_{h}"


class PopoAppController(QObject):
    """Coordinates desktop pet window(s), multi-pet shift/co-appear, custom behaviors, and system tray."""

    def __init__(self, app: QApplication, profile: TeamProfile, ipc_name: str) -> None:
        super().__init__()
        self.app = app
        self.profile = profile
        self.settings = PetSettings.load()

        # Instantiate SpriteBank (with saved/default outfit!), PopoBrain, and PopoPetWindow for every pet!
        self.pet_specs: list[PetSpec] = profile.pets
        self.sprite_banks: list[SpriteBank] = [
            SpriteBank(
                spec.sprites_dir,
                initial_outfit=self.settings.pet_outfits.get(spec.name, spec.default_outfit),
            )
            for spec in self.pet_specs
        ]
        self.brains: list[PopoBrain] = [
            PopoBrain(self.settings, pet_name=spec.name, custom_dialogues=spec.dialogues)
            for spec in self.pet_specs
        ]
        self.windows: list[PopoPetWindow] = [
            PopoPetWindow(
                sprites=self.sprite_banks[idx],
                brain=self.brains[idx],
                settings=self.settings,
                menu_builder=lambda i=idx: self.build_menu(i),
                start_offset_x=idx * 210,
            )
            for idx in range(len(self.pet_specs))
        ]
        self.active_shift_idx: int = 0
        self.multi_mode: str = profile.multi_mode  # 'single' | 'together' | 'shift'

        # Compatibility aliases (primary pet = index 0)
        self.sprites = self.sprite_banks[0]
        self.brain = self.brains[0]
        self.window = self.windows[0]

        # System tray icon uses the lead pet's own face!
        self.tray = QSystemTrayIcon(self.sprite_banks[0].make_tray_icon(), self)
        self.tray.setToolTip(f"{profile.app_title}（右键菜单 / 双击呼唤）")
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self.tray.show()

        # Automatic shift-rotation timer when multiple pets are in 'shift' mode
        self._shift_timer = QTimer(self)
        self._shift_timer.timeout.connect(self._rotate_shift)
        self._sync_shift_timer()

        # Single-instance listener
        self._server = QLocalServer(self)
        QLocalServer.removeServer(ipc_name)
        self._server.listen(ipc_name)
        self._server.newConnection.connect(self._on_second_instance)

        self._apply_visibility()

    def _visible_windows(self) -> list[PopoPetWindow]:
        if len(self.windows) <= 1 or self.multi_mode == "together":
            return self.windows
        return [self.windows[self.active_shift_idx % len(self.windows)]]

    def _apply_visibility(self) -> None:
        visible_set = set(self._visible_windows())
        for w in self.windows:
            if w in visible_set:
                w.show()
                w.raise_()
            else:
                w.hide()

    def _sync_shift_timer(self) -> None:
        self._shift_timer.stop()
        if len(self.windows) > 1 and self.multi_mode == "shift" and self.profile.shift_minutes > 0:
            self._shift_timer.start(self.profile.shift_minutes * 60 * 1000)

    def _rotate_shift(self) -> None:
        if len(self.windows) <= 1:
            return
        prev_name = self.pet_specs[self.active_shift_idx].name
        self.active_shift_idx = (self.active_shift_idx + 1) % len(self.windows)
        next_spec = self.pet_specs[self.active_shift_idx]
        self._apply_visibility()
        w = self.windows[self.active_shift_idx]
        w.say(f"{prev_name} 下班啦，换 {next_spec.name} 来值班陪你~", 3.4)
        w.spawn_particle("sparkle", 2)
        self._rebuild_tray_menu()

    def _on_second_instance(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn is not None:
            conn.close()
            conn.deleteLater()
        self._apply_visibility()
        for w in self._visible_windows():
            w.say("我在这里陪着你呀~", 2.8)
            w.spawn_particle("heart", 2)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Context:
            self._rebuild_tray_menu()
        elif reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            if self.settings.click_through:
                self._toggle_click_through(False)
            else:
                self._apply_visibility()
                for w in self._visible_windows():
                    w.say(f"{w.brain.pet_name} 在呢~", 2.2)

    def _rebuild_tray_menu(self) -> None:
        self.tray.setContextMenu(self.build_menu(self.active_shift_idx))

    def build_menu(self, pet_idx: int = 0) -> QMenu:
        idx = pet_idx % len(self.pet_specs)
        spec = self.pet_specs[idx]
        win = self.windows[idx]
        brain = self.brains[idx]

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

        season_text = season_label_cn(brain.season)
        header = QAction(f"🐾 {spec.name} ({spec.age}) · {season_text}", menu)
        header.setEnabled(False)
        menu.addAction(header)

        mood = int(round(brain.mood))
        patience = int(round(brain.patience))
        outfit_badge = "🧥 小棉袄" if self.settings.should_wear_sweater() else "🐱 原毛毛"
        stats = QAction(f"   心情 {mood}  |  耐心 {patience}  |  {outfit_badge}", menu)
        stats.setEnabled(False)
        menu.addAction(stats)
        menu.addSeparator()

        # Multi-pet controls when squad has 2+ pets!
        if len(self.pet_specs) > 1:
            act_tog = QAction("👯 多宠一起同屏出现", menu)
            act_tog.setCheckable(True)
            act_tog.setChecked(self.multi_mode == "together")
            act_tog.triggered.connect(lambda _c=False: self._set_multi_mode("together"))
            menu.addAction(act_tog)

            act_sh = QAction("🔄 多宠轮流换班模式", menu)
            act_sh.setCheckable(True)
            act_sh.setChecked(self.multi_mode == "shift")
            act_sh.triggered.connect(lambda _c=False: self._set_multi_mode("shift"))
            menu.addAction(act_sh)

            if self.multi_mode == "shift":
                act_next = QAction("⏭️ 立刻换下一位值班", menu)
                act_next.triggered.connect(self._rotate_shift)
                menu.addAction(act_next)
            menu.addSeparator()

        # Quick one-click sweater toggle (works immediately in ALL modes & seasons!)
        act_wear_now = QAction("🧥 穿上橘棕色小棉袄", menu)
        act_wear_now.setCheckable(True)
        act_wear_now.setChecked(self.settings.should_wear_sweater())
        act_wear_now.triggered.connect(self._toggle_wear_sweater_now)
        menu.addAction(act_wear_now)
        menu.addSeparator()

        # User's custom behaviors right inside the menu!
        if spec.custom_behaviors:
            for cb in spec.custom_behaviors:
                act_cb = QAction(f"✨ {cb.title}", menu)
                act_cb.triggered.connect(
                    lambda _c=False, w=win, c=cb: w.trigger_custom_behavior(
                        c.pose, c.speech or f"{spec.name} 执行了「{c.title}」~"
                    )
                )
                menu.addAction(act_cb)
            menu.addSeparator()

        act_treat = QAction("🍖 抛一颗零食 (双击也可)", menu)
        act_treat.triggered.connect(win.toss_treat_near_popo)
        menu.addAction(act_treat)

        act_pet = QAction("✋ 顺毛摸摸头", menu)
        act_pet.triggered.connect(win.trigger_pet)
        menu.addAction(act_pet)

        act_bite = QAction("🦷 伸手逗逗它 (小心轻咬)", menu)
        act_bite.triggered.connect(win.trigger_gentle_bite)
        menu.addAction(act_bite)

        # Live Wardrobe / 换衣服 submenu whenever outfits are bundled for this pet!
        sb = self.sprite_banks[idx]
        outfits = sb.available_outfits()
        if outfits:
            wardrobe_menu = menu.addMenu(f"👗 给 {spec.name} 换衣服")
            wardrobe_group = QActionGroup(wardrobe_menu)
            wardrobe_group.setExclusive(True)
            for oid, olabel in outfits:
                act_o = QAction(olabel, wardrobe_menu)
                act_o.setCheckable(True)
                act_o.setChecked(sb.current_outfit == oid)
                act_o.triggered.connect(lambda _chk=False, p_i=idx, o_id=oid: self._set_pet_outfit(p_i, o_id))
                wardrobe_group.addAction(act_o)
                wardrobe_menu.addAction(act_o)

        menu.addSeparator()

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

        season_menu = menu.addMenu("🌤️ 季节与穿搭")
        season_group = QActionGroup(season_menu)
        season_group.setExclusive(True)
        season_choices: list[tuple[SeasonMode, str]] = [
            ("auto", f"🗓️ 自动跟随现实季节 ({season_label_cn(PetSettings(season_mode='auto').effective_season())})"),
            ("winter", "❄️ 冬天模式（很粘人 · 爱被抱）"),
            ("summer", "☀️ 夏天模式（趴地板 · 拒绝被抱）"),
            ("mild", "🌸 春秋模式（活泼日常）"),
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

        size_menu = menu.addMenu("🔍 体型大小")
        size_group = QActionGroup(size_menu)
        size_group.setExclusive(True)
        for val, label in ((0.75, "小号（紧凑办公）"), (1.0, "中号（推荐）"), (1.25, "大号（清晰吸宠）")):
            act = QAction(label, size_menu)
            act.setCheckable(True)
            act.setChecked(abs(self.settings.scale - val) < 0.05)
            act.triggered.connect(lambda _chk=False, v=val: self._set_scale(v))
            size_group.addAction(act)
            size_menu.addAction(act)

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
        act_reset.triggered.connect(self._reset_all_corners)
        menu.addAction(act_reset)

        act_quit = QAction(f"👋 让 {self.profile.app_title} 先休息（退出）", menu)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)
        return menu

    # --- Menu Handlers ---

    def _set_pet_outfit(self, pet_idx: int, outfit_id: str) -> None:
        idx = pet_idx % len(self.pet_specs)
        spec = self.pet_specs[idx]
        sb = self.sprite_banks[idx]
        win = self.windows[idx]
        if sb.set_outfit(outfit_id):
            self.settings.pet_outfits[spec.name] = outfit_id
            self.settings.save()
            win.update()
            win.spawn_particle("sparkle", 3)
            win.say(OUTFIT_SPEECH_MAP.get(outfit_id, f"{spec.name} 换上新衣服啦~"), 3.2)
            if idx == 0:
                self.tray.setIcon(sb.make_tray_icon())
            self._rebuild_tray_menu()

    def _set_multi_mode(self, mode: str) -> None:
        self.multi_mode = mode
        self._apply_visibility()
        self._sync_shift_timer()
        for w in self._visible_windows():
            w.say("全员集合一起陪你上班~" if mode == "together" else f"轮流换班模式，当前由 {w.brain.pet_name} 值班！", 2.8)
        self._rebuild_tray_menu()

    def _reset_all_corners(self) -> None:
        for idx, w in enumerate(self.windows):
            w.reset_to_corner()
            if idx > 0:
                w.brain.x = max(20.0, w.brain.x - idx * 200.0)
                w._sync_window_pos()

    def _set_season_mode(self, mode: SeasonMode) -> None:
        was_wearing = self.settings.should_wear_sweater()
        self.settings.season_mode = mode
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        for w, b in zip(self.windows, self.brains):
            if not self.settings.work_peek_mode and not self.settings.work_sync_mode:
                s = b.season
                if s == "summer":
                    b.enter_state("summer_sploot", 15.0)
                    w.say(b._line("greet_summer", "summer_sploot"), 3.6)
                elif s == "winter":
                    b.enter_state("winter_clingy", 10.0)
                    w.say(b._line("greet_winter", "greet"), 3.6)
                    w.spawn_particle("heart", 2)
                else:
                    b.enter_state("idle", 7.0)
                    w.say(b._line("greet_mild", "greet"), 3.2)
            elif self.settings.work_sync_mode:
                s = b.season
                if s == "summer":
                    w.say("已切到夏天模式！敲键盘可以，但不许抱我哦~", 3.4)
                elif s == "winter":
                    w.say("已切到冬天模式！上班陪你敲键盘，抱我也开心~", 3.4)
                else:
                    w.say("已切到春秋活泼模式！一起搬砖~", 3.0)
            if now_wearing and not was_wearing:
                w.spawn_particle("sparkle", 2)
            w.update()
        self._rebuild_tray_menu()

    def _toggle_wear_sweater_now(self, checked: bool) -> None:
        self.settings.set_wearing_sweater_now(checked)
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        for w in self._visible_windows():
            w.say(pick_line("sweater_on" if now_wearing else "sweater_off"), 2.8)
            if now_wearing:
                w.spawn_particle("sparkle", 2)
            w.update()
        self._rebuild_tray_menu()

    def _set_outfit_mode(self, mode: OutfitMode) -> None:
        was_wearing = self.settings.should_wear_sweater()
        self.settings.set_outfit_mode(mode)
        self.settings.save()
        now_wearing = self.settings.should_wear_sweater()
        for w in self._visible_windows():
            if now_wearing != was_wearing:
                w.say(pick_line("sweater_on" if now_wearing else "sweater_off"), 2.8)
                if now_wearing:
                    w.spawn_particle("sparkle", 2)
            elif mode == "auto":
                w.say("好哒！已设为冬天自动穿小棉袄~", 2.6)
            elif mode == "always":
                w.say("好哒！四季都穿着橘棕色小棉袄陪你~", 2.8)
                w.spawn_particle("sparkle", 2)
            else:
                w.say("好哒！暂时都不穿衣服，展示原毛毛~", 2.6)
            w.update()
        self._rebuild_tray_menu()

    def _toggle_work_sync(self, checked: bool) -> None:
        self.settings.work_sync_mode = checked
        if checked:
            self.settings.work_peek_mode = False
        self.settings.save()
        for w, b in zip(self.windows, self.brains):
            if checked:
                b.enter_state("work_desk_idle", 9999.0)
                w.refresh_settings(reposition_floor=True)
                w.say(b._line("work_sync_on", "greet"), 3.4)
                w.spawn_particle("sparkle", 2)
            else:
                s = b.season
                b.enter_state("summer_sploot" if s == "summer" else "idle", 6.0)
                w.refresh_settings(reposition_floor=True)
                w.say(pick_line("work_sync_off"), 2.8)
        self._apply_visibility()
        self._rebuild_tray_menu()

    def _toggle_work_peek(self, checked: bool) -> None:
        self.settings.work_peek_mode = checked
        if checked:
            self.settings.work_sync_mode = False
        self.settings.save()
        for w, b in zip(self.windows, self.brains):
            if checked:
                b.enter_state("peek_work", 9999.0)
                w.refresh_settings(reposition_floor=True)
                w.say(b._line("peek_work"), 3.4)
            else:
                s = b.season
                b.enter_state("summer_sploot" if s == "summer" else "idle", 6.0)
                w.refresh_settings(reposition_floor=True)
                w.say("跳出来活动一下！", 2.4)
        self._apply_visibility()
        self._rebuild_tray_menu()

    def _toggle_quiet(self, checked: bool) -> None:
        self.settings.quiet_companion = checked
        self.settings.save()
        for w in self._visible_windows():
            w.say("好哒，我安安静静陪你工作~" if checked else "好耶，可以自由溜达啦！", 2.8)
        self._rebuild_tray_menu()

    def _toggle_cursor_gaze(self, checked: bool) -> None:
        self.settings.follow_cursor_gaze = checked
        self.settings.save()
        for w in self._visible_windows():
            w.say("盯住你的鼠标啦！头和眼睛都会跟着转~" if checked else "好哒，先专心看前面~", 2.8)
            w.update()
        self._rebuild_tray_menu()

    def _toggle_click_through(self, checked: bool) -> None:
        self.settings.click_through = checked
        self.settings.save()
        for w in self.windows:
            w.refresh_settings(reposition_floor=False)
        self._apply_visibility()
        if checked:
            self.tray.showMessage(
                f"{self.profile.app_title} 鼠标穿透已开启",
                "鼠标可以直接穿透桌宠点击后方窗口。单击右下角托盘图标即可恢复互动~",
                self.sprite_banks[0].make_tray_icon(),
                3500,
            )
        else:
            for w in self._visible_windows():
                w.say("恢复互动啦！快来摸摸我~", 2.6)
        self._rebuild_tray_menu()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.settings.always_on_top = checked
        self.settings.save()
        for w in self.windows:
            w.refresh_settings(reposition_floor=False)
        self._apply_visibility()
        self._rebuild_tray_menu()

    def _toggle_bubbles(self, checked: bool) -> None:
        self.settings.show_bubbles = checked
        self.settings.save()
        for w in self._visible_windows():
            if checked:
                w.say("又可以跟你聊天啦~", 2.4)
            else:
                w.update()
        self._rebuild_tray_menu()

    def _set_scale(self, val: float) -> None:
        self.settings.scale = val
        self.settings.save()
        for sb in self.sprite_banks:
            sb.clear_scale_cache()
        for w in self.windows:
            w.refresh_settings(reposition_floor=True)
        self._apply_visibility()
        self._rebuild_tray_menu()

    def _set_reminder(self, mins: int) -> None:
        self.settings.work_reminder_minutes = mins
        for b in self.brains:
            b.work_timer = 0.0
        self.settings.save()
        for w in self._visible_windows():
            w.say(f"记住啦！每 {mins} 分钟提醒你喝水护眼~" if mins > 0 else "已关闭定时提醒，专心工作吧~", 2.6)
        self._rebuild_tray_menu()

    def _toggle_autostart(self, checked: bool) -> None:
        if set_autostart_enabled(checked):
            for w in self._visible_windows():
                w.say("开机就能见到我啦~" if checked else "已取消开机自启", 2.6)
        self._rebuild_tray_menu()

    def _quit(self) -> None:
        self._shift_timer.stop()
        self.tray.hide()
        for w in self.windows:
            w.close()
        self.app.quit()


def _ping_existing_instance(ipc_name: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(ipc_name)
    if sock.waitForConnected(250):
        sock.disconnectFromServer()
        return True
    return False


def run_app() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    profile = load_team_profile(ASSETS_DIR)
    app.setApplicationName(profile.app_title)
    ipc_name = _ipc_name_for_profile(profile)

    if _ping_existing_instance(ipc_name):
        return 0

    controller = PopoAppController(app, profile, ipc_name)
    app._popo_controller = controller  # type: ignore[attr-defined]
    return app.exec()
