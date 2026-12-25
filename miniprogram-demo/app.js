// app.js — 多宠物小队全局状态与本地保存
const { createDefaultTeam } = require('./utils/petEngine');

const STORAGE_KEY = 'popo_workshop_teams_v2';

App({
  globalData: {
    currentTeam: createDefaultTeam(true),
    savedTeams: [],
  },

  onLaunch() {
    try {
      const saved = wx.getStorageSync(STORAGE_KEY);
      if (Array.isArray(saved) && saved.length > 0) {
        this.globalData.savedTeams = saved;
      }
    } catch (e) {
      this.globalData.savedTeams = [];
    }
  },

  setCurrentTeam(team) {
    this.globalData.currentTeam = team;
  },

  saveTeamToHistory(team) {
    const list = this.globalData.savedTeams.filter((item) => item.id !== team.id);
    const stamped = Object.assign({}, team, {
      updatedAt: formatTime(new Date()),
    });
    list.unshift(stamped);
    const trimmed = list.slice(0, 6);
    this.globalData.savedTeams = trimmed;
    this.globalData.currentTeam = stamped;
    try {
      wx.setStorageSync(STORAGE_KEY, trimmed);
    } catch (e) {
      // ignore storage errors in simulator
    }
  },
});

function formatTime(date) {
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  const hh = String(date.getHours()).padStart(2, '0');
  const mm = String(date.getMinutes()).padStart(2, '0');
  return `${m}-${d} ${hh}:${mm}`;
}
