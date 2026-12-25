// pages/create/create.js — 多宠物管理 + 真实 Canvas 卡通化 + 自定义行为
const {
  LOCAL_BUILDER_API,
  POPO_SPRITE_SET,
  POSE_PREVIEW_LIST,
  SPECIES_OPTIONS,
  OUTFIT_OPTIONS,
  getOutfitMeta,
  PERSONALITY_OPTIONS,
  HOBBY_OPTIONS,
  STYLE_OPTIONS,
  CUSTOM_TRIGGER_OPTIONS,
  CUSTOM_POSE_OPTIONS,
  SHIFT_INTERVAL_OPTIONS,
  createBlankPet,
  createDefaultTeam,
  getPetSprite,
  compilePetBehaviors,
} = require('../../utils/petEngine');
const { generateCartoonPosesFromPhoto } = require('../../utils/cartoonizer');

Page({
  data: {
    pets: [],
    activePetIndex: 0,
    activePet: {},
    activePetLabel: '宠物 1',
    multiMode: 'together',
    shiftMinutes: 60,
    shiftOptions: SHIFT_INTERVAL_OPTIONS,

    styleOptions: STYLE_OPTIONS,
    speciesOptions: SPECIES_OPTIONS,
    outfitOptions: OUTFIT_OPTIONS,
    activePhotoUrls: [],
    poseThumbs: [],
    previewPoseKey: 'idle_sit',
    previewPoseSrc: '',

    personalityList: [],
    hobbyList: [],
    behaviors: [],

    generating: false,
    genProgress: 0,
    genStatusText: '',

    // 自定义行为表单
    showCustomForm: false,
    triggerOptions: CUSTOM_TRIGGER_OPTIONS,
    poseOptions: CUSTOM_POSE_OPTIONS,
    cfTitle: '',
    cfTrigger: CUSTOM_TRIGGER_OPTIONS[0],
    cfPoseKey: 'happy_pet',
    cfSpeech: '',
  },

  _team: null,

  onLoad() {
    const app = getApp();
    const srcTeam = (app && app.globalData && app.globalData.currentTeam) || createDefaultTeam(false);
    this._team = JSON.parse(JSON.stringify(srcTeam));
    if (!this._team.pets || this._team.pets.length === 0) {
      this._team.pets = [createBlankPet(1)];
      this._team.activePetIndex = 0;
    }
    this._refreshUI();
  },

  _currentPet() {
    return this._team.pets[this._team.activePetIndex] || this._team.pets[0];
  },

  _refreshUI(keepPoseKey) {
    const pet = this._currentPet();
    const pSet = new Set(pet.personalityIds || []);
    const hSet = new Set(pet.hobbyIds || []);

    const personalityList = PERSONALITY_OPTIONS.map((o) =>
      Object.assign({}, o, { selected: pSet.has(o.id) })
    );
    const hobbyList = HOBBY_OPTIONS.map((o) =>
      Object.assign({}, o, { selected: hSet.has(o.id) })
    );

    const compiled = compilePetBehaviors(pet);
    const poseThumbs = POSE_PREVIEW_LIST.map((item) => ({
      key: item.key,
      label: item.label,
      src: getPetSprite(pet, item.key),
    }));

    const poseKey = keepPoseKey || this.data.previewPoseKey || 'idle_sit';
    const previewPoseSrc = getPetSprite(pet, poseKey);

    const petsView = this._team.pets.map((p, idx) =>
      Object.assign({}, p, {
        displayName: p.name || ('宠物' + (idx + 1)),
        thumbSrc: p.sprites ? p.sprites.idle_sit : p.photoUrl || '',
      })
    );
    const activePetLabel = pet.name || ('宠物 ' + (this._team.activePetIndex + 1));
    const activePhotoUrls = Array.isArray(pet.photoUrls) && pet.photoUrls.length > 0
      ? pet.photoUrls
      : (pet.photoUrl ? [pet.photoUrl] : []);
    if (!pet.outfitId) pet.outfitId = 'none';

    this.setData({
      pets: petsView,
      activePetIndex: this._team.activePetIndex,
      activePet: pet,
      activePetLabel,
      activePhotoUrls,
      multiMode: this._team.multiMode || 'together',
      shiftMinutes: this._team.shiftMinutes != null ? this._team.shiftMinutes : 60,
      personalityList,
      hobbyList,
      behaviors: compiled.behaviors,
      poseThumbs,
      previewPoseKey: poseKey,
      previewPoseSrc,
    });
  },

  // --- 多宠物切换 / 添加 / 删除 ---

  onSwitchPet(e) {
    const idx = Number(e.currentTarget.dataset.index);
    if (idx === this._team.activePetIndex) return;
    this._team.activePetIndex = idx;
    this.setData({ showCustomForm: false });
    this._refreshUI('idle_sit');
  },

  onAddPet() {
    if (this._team.pets.length >= 5) {
      wx.showToast({ title: '最多支持 5 只桌宠', icon: 'none' });
      return;
    }
    const newPet = createBlankPet(this._team.pets.length + 1);
    this._team.pets.push(newPet);
    this._team.activePetIndex = this._team.pets.length - 1;
    this.setData({ showCustomForm: false });
    this._refreshUI('idle_sit');
    wx.showToast({ title: '已新增宠物位，上传照片吧', icon: 'none' });
  },

  onRemovePet(e) {
    const idx = Number(e.currentTarget.dataset.index);
    if (this._team.pets.length <= 1) return;
    this._team.pets.splice(idx, 1);
    if (this._team.activePetIndex >= this._team.pets.length) {
      this._team.activePetIndex = this._team.pets.length - 1;
    }
    this._refreshUI('idle_sit');
  },

  onSelectMultiMode(e) {
    this._team.multiMode = e.currentTarget.dataset.mode;
    this._refreshUI();
  },

  onSelectShiftMinutes(e) {
    this._team.shiftMinutes = Number(e.currentTarget.dataset.val);
    this._refreshUI();
  },

  // --- 多图上传 (1~4张) + 2D全身融合渲染 + 换衣服 ---

  onChoosePhoto() {
    wx.chooseMedia({
      count: 4,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const files = (res.tempFiles || []).map((f) => f.tempFilePath).filter(Boolean);
        if (files.length === 0) return;
        const pet = this._currentPet();
        pet.photoUrls = files.slice(0, 4);
        pet.photoUrl = pet.photoUrls[0];
        pet.usingSamplePhoto = false;
        pet.outfitCache = {};
        this._uploadPhotoBatch(pet, pet.photoUrls, true);
      },
    });
  },

  onAddMorePhoto() {
    const pet = this._currentPet();
    const cur = Array.isArray(pet.photoUrls) ? pet.photoUrls.slice() : (pet.photoUrl ? [pet.photoUrl] : []);
    const remain = Math.max(1, 4 - cur.length);
    wx.chooseMedia({
      count: remain,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const added = (res.tempFiles || []).map((f) => f.tempFilePath).filter(Boolean);
        if (added.length === 0) return;
        pet.photoUrls = cur.concat(added).slice(0, 4);
        pet.photoUrl = pet.photoUrls[0];
        pet.usingSamplePhoto = false;
        pet.outfitCache = {};
        this._uploadPhotoBatch(pet, added, false);
      },
    });
  },

  onRemoveRefPhoto(e) {
    const idx = Number(e.currentTarget.dataset.index);
    const pet = this._currentPet();
    const cur = Array.isArray(pet.photoUrls) ? pet.photoUrls.slice() : [];
    if (cur.length <= 1 || idx < 0 || idx >= cur.length) return;
    cur.splice(idx, 1);
    pet.photoUrls = cur;
    pet.photoUrl = cur[0];
    pet.outfitCache = {};
    if (pet.serverPetId && pet.serverPetId !== 'sample_popo') {
      this._restyleOnServer(pet, { removeIndex: idx });
    } else {
      this._refreshUI();
    }
  },

  onUseSamplePhoto() {
    const pet = this._currentPet();
    pet.photoUrl = '/assets/popo/avatar_wink.jpg';
    pet.photoUrls = ['/assets/popo/avatar_wink.jpg'];
    pet.usingSamplePhoto = true;
    pet.serverPetId = 'sample_popo';
    pet.species = 'cat';
    pet.outfitId = 'none';
    pet.analysisTip = '示范猫 Popo · 8 套衣橱已就绪，点下方衣服即可试穿';
    pet.sprites = Object.assign({}, POPO_SPRITE_SET);
    pet.outfitCache = { none: Object.assign({}, POPO_SPRITE_SET) };
    if (!pet.name) pet.name = 'Popo';
    this._refreshUI('idle_sit');
    wx.showToast({ title: '已载入示范猫 Popo', icon: 'none' });
  },

  onRegenerateAvatar() {
    const pet = this._currentPet();
    if (!pet.photoUrl) return;
    if (pet.usingSamplePhoto) {
      this._applyOutfitForPet(pet, pet.outfitId || 'none');
      return;
    }
    if (pet.serverPetId) {
      this._restyleOnServer(pet, {});
    } else {
      const files = Array.isArray(pet.photoUrls) && pet.photoUrls.length > 0 ? pet.photoUrls : [pet.photoUrl];
      this._uploadPhotoBatch(pet, files, true);
    }
  },

  _uploadOnePhoto(filePath, pet, isReset) {
    return new Promise((resolve, reject) => {
      wx.uploadFile({
        url: LOCAL_BUILDER_API + '/api/upload-pet',
        filePath: filePath,
        name: 'file',
        formData: {
          petId: isReset ? '' : (pet.serverPetId || ''),
          reset: isReset ? '1' : '0',
          styleId: pet.styleId || 'sticker',
          species: pet.species || 'auto',
          outfitId: pet.outfitId || 'none',
        },
        success: (res) => {
          try {
            const data = JSON.parse(res.data || '{}');
            if (res.statusCode === 200 && data.ok && data.sprites) {
              resolve(data);
              return;
            }
            reject(new Error(data.error || 'upload failed'));
          } catch (e) {
            reject(e);
          }
        },
        fail: (err) => reject(err),
      });
    });
  },

  _uploadPhotoBatch(pet, files, resetFirst) {
    if (!files || files.length === 0) return;
    this.setData({
      generating: true,
      genProgress: 20,
      genStatusText: files.length > 1
        ? `正在融合 ${files.length} 张多角度照片特征...`
        : '正在提取毛色四肢特征并构建 2D 完整模型...',
    });

    let chain = Promise.resolve(null);
    files.forEach((fp, i) => {
      chain = chain.then(() => {
        const pct = Math.min(90, 25 + Math.round(((i + 1) / files.length) * 65));
        this.setData({ genProgress: pct });
        return this._uploadOnePhoto(fp, pet, resetFirst && i === 0).then((data) => {
          pet.serverPetId = data.petId;
          pet.sprites = data.sprites;
          if (!pet.outfitCache) pet.outfitCache = {};
          pet.outfitCache[data.outfitId || pet.outfitId || 'none'] = data.sprites;
          if (data.analysis && data.analysis.tip) {
            pet.analysisTip = data.analysis.tip;
          }
          return data;
        });
      });
    });

    chain
      .then(() => {
        this.setData({ genProgress: 100, genStatusText: '2D 全身模型生成完成！' });
        setTimeout(() => {
          this.setData({ generating: false });
          this._refreshUI('idle_sit');
        }, 160);
      })
      .catch(() => {
        this.setData({ genProgress: 65, genStatusText: '本地构建服务未连接，切换离线渲染...' });
        return generateCartoonPosesFromPhoto(this, pet.photoUrl, pet.styleId || 'sticker')
          .then((result) => {
            pet.serverPetId = '';
            pet.sprites = result.sprites;
            pet.analysisTip = '离线基础模式（启动本地打包服务可解锁 2D 全身与 8 套衣橱）';
            this.setData({ genProgress: 100, genStatusText: '离线渲染完成' });
            setTimeout(() => {
              this.setData({ generating: false });
              this._refreshUI('idle_sit');
            }, 160);
          })
          .catch(() => {
            this.setData({ generating: false });
            this._refreshUI('idle_sit');
          });
      });
  },

  _restyleOnServer(pet, extra) {
    this.setData({
      generating: true,
      genProgress: 45,
      genStatusText: '正在刷新 2D 模型体型与花色...',
    });
    const body = Object.assign(
      {
        petId: pet.serverPetId || 'sample_popo',
        styleId: pet.styleId || 'sticker',
        species: pet.species || 'auto',
        outfitId: pet.outfitId || 'none',
      },
      extra || {}
    );
    wx.request({
      url: LOCAL_BUILDER_API + '/api/restyle-pet',
      method: 'POST',
      header: { 'content-type': 'application/json' },
      data: body,
      success: (res) => {
        const data = res.data || {};
        if (res.statusCode === 200 && data.ok && data.sprites) {
          pet.sprites = data.sprites;
          pet.outfitCache = {};
          pet.outfitCache[data.outfitId || pet.outfitId || 'none'] = data.sprites;
          if (data.analysis && data.analysis.tip) pet.analysisTip = data.analysis.tip;
        }
        this.setData({ generating: false, genProgress: 100 });
        this._refreshUI();
      },
      fail: () => {
        this.setData({ generating: false });
        this._refreshUI();
      },
    });
  },

  onSelectOutfit(e) {
    const outfitId = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    if (!pet.photoUrl) {
      wx.showToast({ title: '先上传宠物照片再试穿衣服哦', icon: 'none' });
      return;
    }
    if (pet.outfitId === outfitId) return;
    this._applyOutfitForPet(pet, outfitId);
  },

  _applyOutfitForPet(pet, outfitId) {
    pet.outfitId = outfitId;
    if (pet.outfitCache && pet.outfitCache[outfitId]) {
      pet.sprites = pet.outfitCache[outfitId];
      this._refreshUI();
      wx.showToast({ title: '已换上：' + getOutfitMeta(outfitId).name, icon: 'none' });
      return;
    }
    wx.showLoading({ title: '正在换衣服...', mask: false });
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
          pet.sprites = data.sprites;
          if (!pet.outfitCache) pet.outfitCache = {};
          pet.outfitCache[outfitId] = data.sprites;
          this._refreshUI();
          wx.showToast({ title: '已换上：' + getOutfitMeta(outfitId).name, icon: 'none' });
        } else {
          wx.showToast({ title: '换装服务未连接', icon: 'none' });
        }
      },
      fail: () => {
        wx.hideLoading();
        wx.showToast({ title: '请先启动本地打包服务体验换装', icon: 'none' });
      },
    });
  },

  onSelectSpecies(e) {
    const species = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    if (pet.species === species) return;
    pet.species = species;
    pet.outfitCache = {};
    if (pet.photoUrl && !pet.usingSamplePhoto) {
      if (pet.serverPetId) this._restyleOnServer(pet, {});
      else this._uploadPhotoBatch(pet, pet.photoUrls && pet.photoUrls.length ? pet.photoUrls : [pet.photoUrl], true);
    } else {
      this._refreshUI();
    }
  },

  onSelectStyle(e) {
    const styleId = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    if (pet.styleId === styleId) return;
    pet.styleId = styleId;
    pet.outfitCache = {};
    if (pet.photoUrl && !pet.usingSamplePhoto) {
      if (pet.serverPetId) this._restyleOnServer(pet, {});
      else this._uploadPhotoBatch(pet, pet.photoUrls && pet.photoUrls.length ? pet.photoUrls : [pet.photoUrl], true);
    } else {
      this._refreshUI();
    }
  },

  onSelectPose(e) {
    this.setData({
      previewPoseKey: e.currentTarget.dataset.key,
      previewPoseSrc: e.currentTarget.dataset.src,
    });
  },

  onInputName(e) {
    this._currentPet().name = e.detail.value;
    this._refreshUI();
  },

  onInputAge(e) {
    this._currentPet().age = e.detail.value;
  },

  onTogglePersonality(e) {
    const id = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    const list = (pet.personalityIds || []).slice();
    const pos = list.indexOf(id);
    if (pos >= 0) list.splice(pos, 1);
    else list.push(id);
    pet.personalityIds = list;
    this._refreshUI();
  },

  onToggleHobby(e) {
    const id = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    const list = (pet.hobbyIds || []).slice();
    const pos = list.indexOf(id);
    if (pos >= 0) list.splice(pos, 1);
    else list.push(id);
    pet.hobbyIds = list;
    this._refreshUI();
  },

  onInputDesc(e) {
    this._currentPet().customDesc = e.detail.value;
    this._refreshUI();
  },

  // --- 自定义行为 ---

  onToggleCustomForm() {
    this.setData({ showCustomForm: !this.data.showCustomForm });
  },

  onCfTitle(e) {
    this.setData({ cfTitle: e.detail.value });
  },

  onSelectCfTrigger(e) {
    this.setData({ cfTrigger: e.currentTarget.dataset.val });
  },

  onSelectCfPose(e) {
    this.setData({ cfPoseKey: e.currentTarget.dataset.key });
  },

  onCfSpeech(e) {
    this.setData({ cfSpeech: e.detail.value });
  },

  onSaveCustomBehavior() {
    const title = (this.data.cfTitle || '').trim();
    if (!title) {
      wx.showToast({ title: '先给这条行为起个名字吧', icon: 'none' });
      return;
    }
    const pet = this._currentPet();
    if (!Array.isArray(pet.customBehaviors)) pet.customBehaviors = [];
    pet.customBehaviors.push({
      id: 'cb_' + Date.now(),
      title,
      trigger: this.data.cfTrigger,
      poseKey: this.data.cfPoseKey,
      speech: (this.data.cfSpeech || '').trim(),
    });
    this.setData({
      showCustomForm: false,
      cfTitle: '',
      cfSpeech: '',
    });
    this._refreshUI();
    wx.showToast({ title: '已添加自定义行为', icon: 'success' });
  },

  onDeleteCustomBehavior(e) {
    const id = e.currentTarget.dataset.id;
    const pet = this._currentPet();
    pet.customBehaviors = (pet.customBehaviors || []).filter((b) => b.id !== id);
    this._refreshUI();
  },

  // --- 进入试玩预览 ---

  onGoPreview() {
    const validPets = this._team.pets.filter((p) => !!p.photoUrl);
    if (validPets.length === 0) {
      wx.showModal({
        title: '请先上传至少一只宠物照片',
        content: '上传你家毛孩子的照片，或点「用 Popo 示范」立即体验？',
        confirmText: '用Popo示范',
        cancelText: '去上传',
        success: (res) => {
          if (res.confirm) {
            this.onUseSamplePhoto();
            this._commitAndGoPreview();
          }
        },
      });
      return;
    }
    this._team.pets = validPets;
    this._team.activePetIndex = 0;
    this._commitAndGoPreview();
  },

  _commitAndGoPreview() {
    const app = getApp();
    this._team.pets.forEach((p, idx) => {
      if (!p.name || !p.name.trim()) p.name = `毛孩子${idx + 1}号`;
    });
    app.saveTeamToHistory(this._team);
    wx.navigateTo({ url: '/pages/preview/preview' });
  },
});
