// pages/index/index.js
const { createDefaultTeam, getPetSprite } = require('../../utils/petEngine');

const MASCOT_STATES = [
  { sprite: '/assets/popo/work_desk_type_l.png', speech: '传张照片，就能把你的毛孩子请上电脑桌面~' },
  { sprite: '/assets/popo/winter_sweater.png', speech: '支持多只宠物哦，可以一起出现也能定时换班！' },
  { sprite: '/assets/popo/nibble_bite.png', speech: '还能自定义专属行为和台词，比如温柔轻咬♡' },
];

Page({
  data: {
    mascotIdx: 0,
    mascotSprite: MASCOT_STATES[0].sprite,
    mascotSpeech: MASCOT_STATES[0].speech,
    savedTeams: [],
  },

  onShow() {
    const app = getApp();
    const list = (app.globalData.savedTeams || []).map((team) => {
      const pets = team.pets || [];
      const names = pets.map((p, i) => p.name || `宠物${i + 1}`).join(' & ');
      const coverSprite = pets[0] ? getPetSprite(pets[0], 'idle_sit') : '/assets/popo/avatar_wink.jpg';
      const modeText =
        pets.length <= 1
          ? '单宠陪伴'
          : team.multiMode === 'shift'
          ? `${pets.length}只 · 轮流换班`
          : `${pets.length}只 · 一起出现`;
      return {
        id: team.id,
        displayTitle: names || '我的桌宠',
        coverSprite,
        modeText,
        updatedAt: team.updatedAt || '',
      };
    });
    this.setData({ savedTeams: list });
  },

  onTapMascot() {
    const nextIdx = (this.data.mascotIdx + 1) % MASCOT_STATES.length;
    this.setData({
      mascotIdx: nextIdx,
      mascotSprite: MASCOT_STATES[nextIdx].sprite,
      mascotSpeech: MASCOT_STATES[nextIdx].speech,
    });
  },

  onStartNew() {
    const app = getApp();
    app.setCurrentTeam(createDefaultTeam(false));
    wx.navigateTo({ url: '/pages/create/create' });
  },

  onTryPopoSample() {
    const app = getApp();
    app.setCurrentTeam(createDefaultTeam(true));
    wx.navigateTo({ url: '/pages/create/create' });
  },

  onOpenSavedTeam(e) {
    const idx = e.currentTarget.dataset.index;
    const app = getApp();
    const team = app.globalData.savedTeams[idx];
    if (!team) return;
    app.setCurrentTeam(JSON.parse(JSON.stringify(team)));
    wx.navigateTo({ url: '/pages/preview/preview' });
  },

  onShareAppMessage() {
    return {
      title: '给你的毛孩子做一只会敲键盘的电脑桌宠吧！',
      path: '/pages/index/index',
      imageUrl: '/assets/popo/avatar_wink.jpg',
    };
  },
});
