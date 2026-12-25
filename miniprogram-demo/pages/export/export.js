// pages/export/export.js — 真实调用本地 Inno Setup 打包服务，编译用户专属 .exe！
const {
  LOCAL_BUILDER_API,
  buildTeamExportConfig,
  getPetSprite,
} = require('../../utils/petEngine');

Page({
  data: {
    building: true,
    buildError: '',
    buildPct: 16,
    buildStepText: '正在将你的 2D 宠物模型与行为配置提交给打包引擎...',
    coverSprite: '/assets/popo/idle_sit.png',
    petCovers: [],
    installerName: '',
    sizeMB: 33.5,
    downloadUrl: '',
    localPath: '',
    petCount: 1,
    petNamesText: '',
    modeLabel: '',
    outfitSummary: '',
    totalBehaviors: 0,
    customCount: 0,
  },

  _exportConfig: null,
  _progressTimer: null,

  onLoad() {
    const app = getApp();
    const team = app.globalData.currentTeam;
    const cfg = buildTeamExportConfig(team);
    this._exportConfig = cfg;

    const petCovers = (team.pets || []).map((p) => ({
      id: p.id,
      sprite: getPetSprite(p, 'idle_sit'),
    }));
    const totalBehaviors = cfg.pets.reduce((acc, p) => acc + p.behaviors.length, 0);
    const customCount = cfg.pets.reduce((acc, p) => acc + p.custom_behaviors.length, 0);
    const outfitSummary = cfg.pets.map((p) => p.outfit_name || '原生毛绒').join(' / ');

    this.setData({
      coverSprite: petCovers[0] ? petCovers[0].sprite : '/assets/popo/idle_sit.png',
      petCovers,
      installerName: cfg.installer_filename,
      petCount: cfg.pets.length,
      petNamesText: cfg.pets.map((p) => p.name).join('、'),
      modeLabel: cfg.multi_pet.mode_label,
      outfitSummary,
      totalBehaviors,
      customCount,
    });

    this._triggerRealBuild();
  },

  onUnload() {
    this._clearProgressTimer();
  },

  _clearProgressTimer() {
    if (this._progressTimer) {
      clearInterval(this._progressTimer);
      this._progressTimer = null;
    }
  },

  _triggerRealBuild() {
    this._clearProgressTimer();
    this.setData({
      building: true,
      buildError: '',
      buildPct: 18,
      buildStepText: '正在拷贝 Windows 桌面宠内核并写入你的 2D 模型...',
    });

    const stepHints = [
      { pct: 38, text: '正在写入自定义行为、多宠规则与专属图标...' },
      { pct: 64, text: '正在调用 Inno Setup 编译专属一键安装 .exe（约 10~15 秒）...' },
      { pct: 86, text: '正在压缩打包安装程序，即将完成...' },
    ];
    let hintIdx = 0;
    this._progressTimer = setInterval(() => {
      if (hintIdx < stepHints.length) {
        this.setData({
          buildPct: stepHints[hintIdx].pct,
          buildStepText: stepHints[hintIdx].text,
        });
        hintIdx += 1;
      }
    }, 3200);

    wx.request({
      url: LOCAL_BUILDER_API + '/api/build-exe',
      method: 'POST',
      timeout: 120000,
      header: { 'content-type': 'application/json' },
      data: this._exportConfig,
      success: (res) => {
        this._clearProgressTimer();
        const data = res.data || {};
        if (res.statusCode === 200 && data.ok && data.downloadUrl) {
          this.setData({
            building: false,
            buildError: '',
            buildPct: 100,
            installerName: data.filename,
            sizeMB: data.sizeMB || 33.5,
            downloadUrl: data.downloadUrl,
            localPath: data.localPath || '',
          });
          wx.showToast({ title: '专属 EXE 编译完成！', icon: 'success' });
        } else {
          this.setData({
            building: false,
            buildError: data.error || '编译返回异常，请检查打包服务日志',
          });
        }
      },
      fail: () => {
        this._clearProgressTimer();
        this.setData({
          building: false,
          buildError:
            '请先双击运行项目根目录的「启动桌宠工坊服务.bat」，然后点下方「重新编译」即可生成属于你自己的真实 .exe 安装包。',
        });
      },
    });
  },

  onRetryBuild() {
    this._triggerRealBuild();
  },

  onCopyExeLink() {
    if (!this.data.downloadUrl) return;
    wx.setClipboardData({
      data: this.data.downloadUrl,
      success: () => {
        wx.showModal({
          title: '专属下载链接已复制',
          content: `已复制 ${this.data.installerName} 的真实下载链接，在电脑浏览器粘贴回车即可直接下载并双击安装！`,
          showCancel: false,
          confirmText: '好的',
        });
      },
    });
  },

  onCopyLocalPath() {
    if (!this.data.localPath) return;
    wx.setClipboardData({
      data: this.data.localPath,
      success: () => {
        wx.showToast({ title: '本机路径已复制', icon: 'success' });
      },
    });
  },

  onCopyProfileJson() {
    wx.setClipboardData({
      data: JSON.stringify(this._exportConfig, null, 2),
      success: () => {
        wx.showToast({ title: '配置 JSON 已复制', icon: 'success' });
      },
    });
  },

  onBackHome() {
    wx.reLaunch({ url: '/pages/index/index' });
  },

  onShareAppMessage() {
    return {
      title: `我做了 ${this.data.petNamesText} 的专属电脑桌宠，快来试试！`,
      path: '/pages/index/index',
      imageUrl: '/assets/popo/avatar_wink.jpg',
    };
  },
});
