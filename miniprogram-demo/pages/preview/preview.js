// pages/preview/preview.js — 真正活起来的动态模拟桌面（自动溜达、连敲键盘、滑鼠跟随、抛零食冲刺、飘浮粒子、夏天挣扎落地）
const {
  LOCAL_BUILDER_API,
  OUTFIT_OPTIONS,
  getOutfitMeta,
  compilePetBehaviors,
  getPetSprite,
} = require('../../utils/petEngine');

Page({
  data: {
    pets: [],
    multiMode: 'together',
    modeBadge: '单宠模式',
    season: 'winter',
    focusedIndex: 0,
    focusedPetName: 'Popo',
    focusedOutfitId: 'none',
    outfitOptions: OUTFIT_OPTIONS,
    visibleActors: [],
    speech: '',
    activityStatus: '悠闲散步中',
    customBehaviors: [],
    customCatchphrase: '',
    defaultGreet: '',

    // 动态效果状态
    fxList: [],
    treatVisible: false,
    treatFalling: false,
    treatX: 75,
    cursorVisible: false,
    cursorX: 60,
    cursorY: 46,
    isTypingLoop: false,
    isMouseLoop: false,
  },

  _team: null,
  _petStates: [],
  _typeLeft: true,
  _roamTimer: null,
  _loopTimer: null,
  _actionTimer: null,
  _fxSeq: 0,

  onLoad() {
    const app = getApp();
    this._team = JSON.parse(JSON.stringify(app.globalData.currentTeam));
    const count = this._team.pets.length;

    this._petStates = this._team.pets.map((p, idx) => {
      const compiled = compilePetBehaviors(p);
      // 多只宠物均匀排布在桌面上
      const initX = count === 1 ? 50 : Math.round(22 + (idx * 56) / Math.max(1, count - 1));
      return {
        poseKey: 'winter_sweater',
        animClass: 'anim-breathe',
        posX: initX,
        posY: 4,
        flipX: false,
        petCount: 0,
        pokeCount: 0,
        compiled,
      };
    });

    this._syncView();
    this._startAutoRoam();
  },

  onUnload() {
    this._stopAllTimers();
  },

  _stopAllTimers() {
    if (this._roamTimer) {
      clearInterval(this._roamTimer);
      this._roamTimer = null;
    }
    this._stopActiveLoops();
  },

  _stopActiveLoops() {
    if (this._loopTimer) {
      clearInterval(this._loopTimer);
      this._loopTimer = null;
    }
    if (this._actionTimer) {
      clearTimeout(this._actionTimer);
      this._actionTimer = null;
    }
    this.setData({
      isTypingLoop: false,
      isMouseLoop: false,
      cursorVisible: false,
    });
  },

  /**
   * 自主活跃漫游：让桌宠每隔 3.4 秒自己左右踱步 / 好奇转身，不再是一张静态图片！
   */
  _startAutoRoam() {
    if (this._roamTimer) clearInterval(this._roamTimer);
    this._roamTimer = setInterval(() => {
      if (this.data.isTypingLoop || this.data.isMouseLoop || this.data.treatVisible) return;
      if (this.data.season === 'summer') return; // 夏天偷懒趴着不动

      const indices =
        this._team.multiMode === 'together'
          ? this._petStates.map((_, i) => i)
          : [this.data.focusedIndex];

      indices.forEach((idx) => {
        const st = this._petStates[idx];
        if (st.posY > 10) return;
        const delta = (Math.random() > 0.5 ? 1 : -1) * (12 + Math.floor(Math.random() * 14));
        const nextX = Math.max(18, Math.min(82, st.posX + delta));
        st.flipX = nextX < st.posX;
        st.posX = nextX;
        st.poseKey = 'walk_1';
        st.animClass = 'anim-walk';
      });
      this._syncView();

      // 真实四条腿交替迈步 walk_1 -> walk_2 -> walk_1 -> idle_sit！
      setTimeout(() => {
        if (this.data.isTypingLoop || this.data.isMouseLoop || this.data.treatVisible) return;
        indices.forEach((idx) => {
          if (this._petStates[idx].animClass === 'anim-walk') this._petStates[idx].poseKey = 'walk_2';
        });
        this._syncView();
      }, 260);
      setTimeout(() => {
        if (this.data.isTypingLoop || this.data.isMouseLoop || this.data.treatVisible) return;
        indices.forEach((idx) => {
          if (this._petStates[idx].animClass === 'anim-walk') this._petStates[idx].poseKey = 'walk_1';
        });
        this._syncView();
      }, 540);
      setTimeout(() => {
        if (this.data.isTypingLoop || this.data.isMouseLoop || this.data.treatVisible) return;
        const restPose = this.data.season === 'winter' ? 'winter_sweater' : 'idle_sit';
        this._petStates.forEach((st) => {
          if (st.animClass === 'anim-walk') {
            st.poseKey = restPose;
            st.animClass = 'anim-breathe';
          }
        });
        this._syncView();
      }, 900);
    }, 3400);
  },

  _spawnFx(text, posX, topPct) {
    const id = 'fx_' + (++this._fxSeq);
    const left = Math.max(12, Math.min(88, (posX || 50) + (Math.random() * 16 - 8)));
    const top = topPct != null ? topPct : 36 + Math.floor(Math.random() * 12);
    const list = this.data.fxList.slice(-4);
    list.push({ id, text, left, top });
    this.setData({ fxList: list });
    setTimeout(() => {
      this.setData({
        fxList: this.data.fxList.filter((item) => item.id !== id),
      });
    }, 980);
  },

  _syncView(overrideSpeech, statusText) {
    const pets = this._team.pets;
    const multiMode = this._team.multiMode || 'together';
    const focusedIndex = Math.min(this.data.focusedIndex, pets.length - 1);
    const focusedPet = pets[focusedIndex];
    const focusedState = this._petStates[focusedIndex];

    const modeBadge =
      pets.length <= 1
        ? '单宠模式'
        : multiMode === 'shift'
        ? `换班 ${focusedIndex + 1}/${pets.length}`
        : `${pets.length} 只一起出现`;

    let visibleActors = [];
    if (pets.length === 1 || multiMode === 'shift') {
      visibleActors = [
        {
          id: focusedPet.id,
          petIndex: focusedIndex,
          name: focusedPet.name || '小宝贝',
          sprite: getPetSprite(focusedPet, focusedState.poseKey),
          animClass: focusedState.animClass,
          posX: focusedState.posX,
          posY: focusedState.posY,
          flipX: focusedState.flipX,
          isFocused: true,
        },
      ];
    } else {
      visibleActors = pets.map((p, idx) => {
        const st = this._petStates[idx];
        return {
          id: p.id,
          petIndex: idx,
          name: p.name || `宠物${idx + 1}`,
          sprite: getPetSprite(p, st.poseKey),
          animClass: st.animClass,
          posX: st.posX,
          posY: st.posY,
          flipX: st.flipX,
          isFocused: idx === focusedIndex,
        };
      });
    }

    const customBehaviors = (focusedState.compiled.behaviors || []).filter((b) => b.isCustom);

    const patch = {
      pets,
      multiMode,
      modeBadge,
      focusedIndex,
      focusedPetName: focusedPet.name || '小宝贝',
      focusedOutfitId: focusedPet.outfitId || 'none',
      visibleActors,
      customBehaviors,
      customCatchphrase: focusedPet.customCatchphrase || '',
      defaultGreet: focusedState.compiled.dialogues.greet,
      speech: overrideSpeech != null ? overrideSpeech : this.data.speech || focusedState.compiled.dialogues.greet,
    };
    if (statusText) patch.activityStatus = statusText;
    this.setData(patch);
  },

  onSwitchMultiMode(e) {
    this._stopActiveLoops();
    const mode = e.currentTarget.dataset.mode;
    this._team.multiMode = mode;
    const count = this._team.pets.length;
    this._petStates.forEach((st, idx) => {
      st.posY = 4;
      st.posX = mode === 'shift' ? 50 : Math.round(22 + (idx * 56) / Math.max(1, count - 1));
      st.animClass = 'anim-jump';
    });
    const msg =
      mode === 'together'
        ? `全员到齐！${count} 只毛孩子一起陪你上班~`
        : `轮流换班模式：现在由 ${this.data.focusedPetName} 值班！`;
    this._syncView(msg, mode === 'together' ? '全员同屏' : '轮岗值班中');
  },

  onNextShift() {
    this._stopActiveLoops();
    const pets = this._team.pets;
    if (pets.length <= 1) return;
    const prevName = pets[this.data.focusedIndex].name || '上一位';
    const nextIdx = (this.data.focusedIndex + 1) % pets.length;
    const nextName = pets[nextIdx].name || '下一位';
    const st = this._petStates[nextIdx];
    st.posX = 50;
    st.posY = 4;
    st.animClass = 'anim-jump';
    this.setData({ focusedIndex: nextIdx });
    this._spawnFx('✨ 交接班', 50, 32);
    this._syncView(`${prevName} 下班休息啦，换 ${nextName} 来值班！`, `${nextName} 值班中`);
  },

  onTapActor(e) {
    const idx = Number(e.currentTarget.dataset.idx);
    if (idx !== this.data.focusedIndex) {
      this.setData({ focusedIndex: idx });
      const st = this._petStates[idx];
      st.animClass = 'anim-jump';
      this._spawnFx('👋', st.posX, 34);
      this._syncView(`切换到与 ${this._team.pets[idx].name} 互动~`);
    } else {
      this.onActPoke();
    }
  },

  onSwitchSeason(e) {
    this._stopActiveLoops();
    const season = e.currentTarget.dataset.season;
    const poseKey =
      season === 'winter' ? 'winter_sweater' : season === 'summer' ? 'summer_sploot' : 'work_desk_idle';
    this._petStates.forEach((st) => {
      st.poseKey = poseKey;
      st.posY = 4;
      st.flipX = false;
      st.animClass = season === 'summer' ? 'anim-breathe' : 'anim-jump';
    });
    const st0 = this._petStates[this.data.focusedIndex];
    const d = st0.compiled.dialogues;
    const msg =
      season === 'winter'
        ? `穿上暖冬外套啦，冬天最喜欢贴贴~`
        : season === 'summer'
        ? d.summer_sploot
        : d.greet;
    this.setData({ season });
    this._spawnFx(season === 'winter' ? '❄️ 暖冬' : season === 'summer' ? '💧 降温' : '✨ 办公', st0.posX, 34);
    this._syncView(msg, season === 'summer' ? '趴地板降温中' : '悠闲陪伴中');
  },

  onActPet() {
    this._stopActiveLoops();
    const st = this._petStates[this.data.focusedIndex];
    st.posY = 4;
    st.petCount += 1;
    st.pokeCount = 0;

    if (st.petCount >= 3) {
      st.petCount = 0;
      st.poseKey = 'nibble_bite';
      st.animClass = 'anim-chomp';
      this._spawnFx('🦷 轻咬♡', st.posX + 8, 32);
      this._syncView(st.compiled.dialogues.nibble, '温柔轻咬提醒');
      return;
    }

    st.poseKey = 'happy_pet';
    st.animClass = 'anim-purr';
    this._spawnFx('💗', st.posX - 8, 38);
    setTimeout(() => this._spawnFx('💗', st.posX + 8, 30), 220);
    this._syncView(st.compiled.dialogues.pet, '开心呼噜中');
  },

  onActPoke() {
    this._stopActiveLoops();
    const st = this._petStates[this.data.focusedIndex];
    st.posY = 4;
    st.pokeCount += 1;
    st.petCount = 0;

    if (st.pokeCount === 1) {
      st.poseKey = 'happy_pet';
      st.animClass = 'anim-jump';
      this._spawnFx('✨', st.posX, 34);
      this._syncView(`叫 ${this.data.focusedPetName} 干嘛呀？`, '俏皮回应');
    } else if (st.pokeCount === 2) {
      st.poseKey = 'angry_airplane';
      st.animClass = 'anim-shake';
      this._spawnFx('💢 飞机耳', st.posX + 6, 30);
      this._syncView(st.compiled.dialogues.angry, '小脾气上线');
    } else {
      st.pokeCount = 0;
      st.poseKey = 'nibble_bite';
      st.animClass = 'anim-chomp';
      this._spawnFx('🦷 轻咬♡', st.posX + 8, 30);
      this._syncView(st.compiled.dialogues.nibble, '温柔轻咬警告');
    }
  },

  onActHold() {
    this._stopActiveLoops();
    const st = this._petStates[this.data.focusedIndex];
    if (this.data.season === 'summer') {
      // 夏天抱起 -> 悬空疯狂挣扎甩汗滴 -> 1.3s 后重力掉回地板变猫饼！
      st.poseKey = 'summer_struggle';
      st.posY = 82;
      st.animClass = 'anim-wiggle';
      this._spawnFx('💦 别抱我！', st.posX, 24);
      this._syncView(st.compiled.dialogues.summer_hold, '夏天拒抱挣扎中');

      this._actionTimer = setTimeout(() => {
        this._spawnFx('🦷 轻咬挣脱', st.posX, 34);
        st.poseKey = 'summer_sploot';
        st.posY = 4;
        st.animClass = 'anim-breathe';
        this._syncView(`挣脱成功！${this.data.focusedPetName} 滑回地板继续降温~`, '地板猫饼中');
      }, 1300);
    } else {
      st.poseKey = 'winter_clingy';
      st.posY = 64;
      st.animClass = 'anim-hold';
      this._spawnFx('💗 暖呼呼', st.posX, 26);
      this._syncView(st.compiled.dialogues.winter_hold, '怀里贴贴中');
      this._actionTimer = setTimeout(() => {
        st.posY = 4;
        st.animClass = 'anim-breathe';
        this._syncView();
      }, 2200);
    }
  },

  onActType() {
    if (this.data.isTypingLoop) {
      this._stopActiveLoops();
      this._petStates.forEach((s) => {
        s.poseKey = 'work_desk_idle';
        s.animClass = 'anim-breathe';
      });
      this._syncView('敲累啦，歇一秒~', '工位待命中');
      return;
    }

    this._stopActiveLoops();
    this.setData({ isTypingLoop: true });

    const stepType = () => {
      const isLeft = this._typeLeft;
      this._typeLeft = !this._typeLeft;
      const poseKey = isLeft ? 'work_desk_type_l' : 'work_desk_type_r';
      const targets =
        this._team.multiMode === 'together'
          ? this._petStates
          : [this._petStates[this.data.focusedIndex]];

      targets.forEach((s) => {
        s.posY = 4;
        s.flipX = false;
        s.poseKey = poseKey;
        s.animClass = 'anim-type';
      });
      const focusSt = this._petStates[this.data.focusedIndex];
      this._spawnFx(isLeft ? '✦' : '✧', focusSt.posX + (isLeft ? -10 : 6), 54);
      const d = focusSt.compiled.dialogues;
      this._syncView(isLeft ? d.type_l : d.type_r, '连敲键盘同步中');
    };

    stepType();
    this._loopTimer = setInterval(stepType, 240);
  },

  onActMouse() {
    if (this.data.isMouseLoop) {
      this._stopActiveLoops();
      this._petStates.forEach((s) => {
        s.poseKey = 'work_desk_idle';
        s.animClass = 'anim-breathe';
      });
      this._syncView('鼠标放好啦~', '工位待命中');
      return;
    }

    this._stopActiveLoops();
    this.setData({ isMouseLoop: true, cursorVisible: true });

    const points = [
      { x: 30, y: 38 },
      { x: 74, y: 34 },
      { x: 66, y: 58 },
      { x: 38, y: 52 },
    ];
    let ptIdx = 0;

    const stepMouse = () => {
      const pt = points[ptIdx % points.length];
      ptIdx += 1;
      const targets =
        this._team.multiMode === 'together'
          ? this._petStates
          : [this._petStates[this.data.focusedIndex]];
      targets.forEach((s) => {
        s.posY = 4;
        s.flipX = false;
        s.poseKey = 'work_desk_mouse';
        s.animClass = 'anim-mouse';
      });
      this.setData({ cursorX: pt.x, cursorY: pt.y });
      if (ptIdx % 2 === 0) {
        this._spawnFx('◉ 点击', pt.x, pt.y - 6);
      }
      this._syncView(this._petStates[this.data.focusedIndex].compiled.dialogues.mouse, '同步滑鼠标中');
    };

    stepMouse();
    this._loopTimer = setInterval(stepMouse, 520);
  },

  onActTreat() {
    this._stopActiveLoops();
    const st = this._petStates[this.data.focusedIndex];
    // 把零食抛到当前宠物的另一侧，让宠物真正冲刺跑过去吃掉！
    const targetX = st.posX > 50 ? 22 : 78;
    this.setData({
      treatVisible: true,
      treatFalling: true,
      treatX: targetX,
    });
    st.posY = 4;
    st.flipX = targetX < st.posX;
    st.poseKey = 'walk_1';
    st.animClass = 'anim-walk';
    this._syncView(`发现零食！${this.data.focusedPetName} 冲刺去吃！`, '追捕零食中');

    // 四条腿迈步冲刺动画
    setTimeout(() => {
      st.posX = targetX;
      st.poseKey = 'walk_2';
      this._syncView();
    }, 180);
    setTimeout(() => {
      st.poseKey = 'walk_1';
      this._syncView();
    }, 480);
    setTimeout(() => {
      st.poseKey = 'play_pounce';
      this._syncView();
    }, 760);

    // 950ms 后抵达扑食吃光 + 冒爱心！
    this._actionTimer = setTimeout(() => {
      this.setData({ treatVisible: false, treatFalling: false });
      st.flipX = false;
      st.poseKey = 'happy_pet';
      st.animClass = 'anim-jump';
      this._spawnFx('💗 吃光啦!', targetX, 34);
      this._syncView(st.compiled.dialogues.treat, '心满意足');
    }, 1020);
  },

  onSwitchOutfit(e) {
    const outfitId = e.currentTarget.dataset.id;
    const idx = this.data.focusedIndex;
    const pet = this._team.pets[idx];
    const st = this._petStates[idx];
    if (!pet || pet.outfitId === outfitId) return;

    const meta = getOutfitMeta(outfitId);
    const applyDone = (sprites) => {
      pet.outfitId = outfitId;
      if (sprites) {
        pet.sprites = sprites;
        if (!pet.outfitCache) pet.outfitCache = {};
        pet.outfitCache[outfitId] = sprites;
      }
      st.posY = 4;
      st.poseKey = 'idle_sit';
      st.animClass = 'anim-jump';
      this._spawnFx(meta.icon + ' ' + meta.name, st.posX, 30);
      this._syncView(meta.speech, '穿着：' + meta.name);
    };

    if (pet.outfitCache && pet.outfitCache[outfitId]) {
      applyDone(pet.outfitCache[outfitId]);
      return;
    }

    wx.showLoading({ title: '正在换装...', mask: false });
    wx.request({
      url: LOCAL_BUILDER_API + '/api/change-outfit',
      method: 'POST',
      header: { 'content-type': 'application/json' },
      data: {
        petId: pet.serverPetId || (pet.usingSamplePhoto ? 'sample_popo' : ''),
        outfitId: outfitId,
        styleId: pet.styleId || 'sticker',
        species: pet.species || 'auto',
      },
      success: (res) => {
        wx.hideLoading();
        const data = res.data || {};
        if (res.statusCode === 200 && data.ok && data.sprites) {
          applyDone(data.sprites);
        } else {
          wx.showToast({ title: '换装失败，请检查本地服务', icon: 'none' });
        }
      },
      fail: () => {
        wx.hideLoading();
        wx.showToast({ title: '本地换装服务未连接', icon: 'none' });
      },
    });
  },

  onRunCustomBehavior(e) {
    this._stopActiveLoops();
    const idx = Number(e.currentTarget.dataset.index);
    const cb = this.data.customBehaviors[idx];
    if (!cb) return;
    const st = this._petStates[this.data.focusedIndex];
    st.posY = 4;
    st.poseKey = cb.poseKey || 'happy_pet';
    st.animClass = 'anim-jump';
    this._spawnFx('✨ ' + cb.title, st.posX, 30);
    this._syncView(cb.speech || `${this.data.focusedPetName} 触发了「${cb.title}」`, `执行：${cb.title}`);
  },

  onInputCatchphrase(e) {
    const val = e.detail.value;
    this._team.pets[this.data.focusedIndex].customCatchphrase = val;
    this.setData({ customCatchphrase: val });
  },

  onBackCreate() {
    wx.navigateBack();
  },

  onGoExport() {
    this._stopAllTimers();
    const app = getApp();
    app.saveTeamToHistory(this._team);
    wx.navigateTo({ url: '/pages/export/export' });
  },
});
