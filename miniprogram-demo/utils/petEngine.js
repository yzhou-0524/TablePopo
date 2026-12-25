// utils/petEngine.js — 多宠物小队管理、自定义行为编译、性格解析与 EXE 配置导出

const LOCAL_BUILDER_API = 'http://127.0.0.1:8765';

const POPO_SPRITE_SET = {
  idle_sit: '/assets/popo/idle_sit.png',
  walk_1: '/assets/popo/play_pounce.png',
  walk_2: '/assets/popo/idle_sit.png',
  work_desk_idle: '/assets/popo/work_desk_idle.png',
  work_desk_type_l: '/assets/popo/work_desk_type_l.png',
  work_desk_type_r: '/assets/popo/work_desk_type_r.png',
  work_desk_mouse: '/assets/popo/work_desk_mouse.png',
  winter_sweater: '/assets/popo/winter_sweater.png',
  winter_clingy: '/assets/popo/winter_clingy.png',
  summer_sploot: '/assets/popo/summer_sploot.png',
  summer_struggle: '/assets/popo/summer_struggle.png',
  nibble_bite: '/assets/popo/nibble_bite.png',
  angry_airplane: '/assets/popo/angry_airplane.png',
  happy_pet: '/assets/popo/happy_pet.png',
  play_pounce: '/assets/popo/play_pounce.png',
  peek_work: '/assets/popo/peek_work.png',
};

const POSE_PREVIEW_LIST = [
  { key: 'idle_sit', label: '坐姿' },
  { key: 'walk_1', label: '走路' },
  { key: 'work_desk_type_l', label: '敲键盘' },
  { key: 'work_desk_mouse', label: '滑鼠标' },
  { key: 'winter_sweater', label: '小棉袄' },
  { key: 'summer_sploot', label: '趴地板' },
  { key: 'summer_struggle', label: '拒抱踢腿' },
  { key: 'nibble_bite', label: '轻咬' },
  { key: 'angry_airplane', label: '飞机耳' },
];

const SPECIES_OPTIONS = [
  { id: 'auto', name: '自动识别' },
  { id: 'dog', name: '柯基/萌狗' },
  { id: 'cat', name: '萌猫体型' },
];

const OUTFIT_OPTIONS = [
  { id: 'none', name: '原生毛绒', icon: '🐾', speech: '脱掉衣服最自在，毛绒绒原生态~' },
  { id: 'bear_hoodie', name: '小熊卫衣', icon: '🧸', speech: '穿上焦糖小熊卫衣，暖呼呼超软萌！' },
  { id: 'sailor', name: '海军水手', icon: '⚓', speech: '水手领系好啦！今天也要元气出航~' },
  { id: 'strawberry', name: '草莓甜心', icon: '🍓', speech: '甜甜的草莓小毛衣，是不是超级可爱！' },
  { id: 'bee', name: '小蜜蜂装', icon: '🐝', speech: '嗡嗡嗡~ 勤劳小蜜蜂陪你努力搬砖！' },
  { id: 'work_tie', name: '打工领带', icon: '👔', speech: '领带工牌戴齐啦，今天也是模范打工人！' },
  { id: 'scarf', name: '红格围巾', icon: '🧣', speech: '围上红格子暖围巾，冬天完全不怕冷~' },
  { id: 'frog_cape', name: '青蛙斗篷', icon: '🐸', speech: '呱呱！披上小青蛙斗篷卖萌成功~' },
];

function getOutfitMeta(outfitId) {
  for (let i = 0; i < OUTFIT_OPTIONS.length; i += 1) {
    if (OUTFIT_OPTIONS[i].id === outfitId) return OUTFIT_OPTIONS[i];
  }
  return OUTFIT_OPTIONS[0];
}

const PERSONALITY_OPTIONS = [
  { id: 'lively', label: '活泼好动' },
  { id: 'sassy', label: '有小脾气' },
  { id: 'winter_clingy', label: '冬天粘人' },
  { id: 'summer_sploot', label: '夏天趴地拒抱' },
  { id: 'gentle_bite', label: '爱轻咬人' },
  { id: 'sweet_purr', label: '爱蹭蹭呼噜' },
];

const HOBBY_OPTIONS = [
  { id: 'work_sync', label: '敲键盘动鼠标' },
  { id: 'treat_lover', label: '贪吃零食' },
  { id: 'sweater_fan', label: '穿暖冬外套' },
  { id: 'work_peek', label: '暗中监工' },
  { id: 'nap_lover', label: '爱打盹睡觉' },
];

const STYLE_OPTIONS = [
  { id: 'sticker', name: '暖棕贴纸', desc: '清爽百搭' },
  { id: 'chibi', name: '粉嫩软萌', desc: '甜美Q版' },
  { id: 'cozy', name: '奶油手绘', desc: '温柔治愈' },
];

const CUSTOM_TRIGGER_OPTIONS = [
  '点击/摸它时',
  '敲键盘时',
  '每 30 分钟提醒',
  '冬天模式',
  '夏天模式',
  '下班时间',
];

const CUSTOM_POSE_OPTIONS = [
  { key: 'happy_pet', label: '开心卖萌' },
  { key: 'nibble_bite', label: '调皮轻咬' },
  { key: 'work_desk_type_l', label: '疯狂敲键盘' },
  { key: 'angry_airplane', label: '傲娇发脾气' },
  { key: 'summer_sploot', label: '躺平摸鱼' },
  { key: 'winter_sweater', label: '穿外套贴贴' },
];

const SHIFT_INTERVAL_OPTIONS = [
  { value: 30, label: '每 30 分钟换班' },
  { value: 60, label: '每 1 小时换班' },
  { value: 120, label: '每 2 小时换班' },
  { value: 0, label: '手动切换换班' },
];

function createPopoSamplePet() {
  return {
    id: 'pet_popo_sample',
    name: 'Popo',
    age: '3岁',
    photoUrl: '/assets/popo/avatar_wink.jpg',
    photoUrls: ['/assets/popo/avatar_wink.jpg'],
    usingSamplePhoto: true,
    serverPetId: 'sample_popo',
    species: 'cat',
    styleId: 'sticker',
    outfitId: 'none',
    analysisTip: '示范猫 Popo · 8 套衣橱已就绪，点下方衣服即可试穿',
    sprites: Object.assign({}, POPO_SPRITE_SET),
    outfitCache: { none: Object.assign({}, POPO_SPRITE_SET) },
    personalityIds: ['lively', 'sassy', 'winter_clingy', 'summer_sploot', 'gentle_bite'],
    hobbyIds: ['work_sync', 'treat_lover', 'sweater_fan'],
    customDesc: '3岁小猫，活泼有脾气，冬天很粘人，夏天趴地板不让抱，爱咬人但咬得很轻。',
    customBehaviors: [],
    customCatchphrase: '',
  };
}

function createBlankPet(seq = 1) {
  return {
    id: 'pet_' + Date.now() + '_' + Math.floor(Math.random() * 1000),
    name: seq > 1 ? `毛孩子${seq}号` : '',
    age: '2岁',
    photoUrl: '',
    photoUrls: [],
    usingSamplePhoto: false,
    serverPetId: '',
    species: 'auto',
    styleId: 'sticker',
    outfitId: 'none',
    analysisTip: '',
    sprites: null,
    outfitCache: {},
    personalityIds: ['lively', 'sweet_purr'],
    hobbyIds: ['work_sync', 'treat_lover'],
    customDesc: '',
    customBehaviors: [],
    customCatchphrase: '',
  };
}

function createDefaultTeam(useSample = false) {
  return {
    id: 'team_' + Date.now(),
    pets: [useSample ? createPopoSamplePet() : createBlankPet(1)],
    activePetIndex: 0,
    multiMode: 'together', // 'together' (一起出现) | 'shift' (轮流换班)
    shiftMinutes: 60,
    updatedAt: '',
  };
}

function getPetSprite(pet, poseKey) {
  if (pet && pet.sprites && pet.sprites[poseKey]) {
    return pet.sprites[poseKey];
  }
  if (pet && pet.sprites && pet.sprites.idle_sit) {
    return pet.sprites.idle_sit;
  }
  if (pet && pet.photoUrl) {
    return pet.photoUrl;
  }
  return POPO_SPRITE_SET[poseKey] || POPO_SPRITE_SET.idle_sit;
}

/**
 * 编译单只宠物的自动行为 + 用户自定义行为 + 专属台词
 */
function compilePetBehaviors(pet) {
  const name = (pet.name || '小宝贝').trim();
  const text = (pet.customDesc || '').toLowerCase();
  const pSet = new Set(pet.personalityIds || []);
  const hSet = new Set(pet.hobbyIds || []);

  if (/咬|啃|牙/.test(text)) pSet.add('gentle_bite');
  if (/夏|热|趴|地板|不.*抱/.test(text)) pSet.add('summer_sploot');
  if (/冬|冷|粘人|黏人|贴贴/.test(text)) pSet.add('winter_clingy');
  if (/脾气|飞机耳|凶|生气|傲娇/.test(text)) pSet.add('sassy');
  if (/活泼|好动|调皮|蹦/.test(text)) pSet.add('lively');
  if (/呼噜|蹭|撒娇|温柔/.test(text)) pSet.add('sweet_purr');

  if (/键盘|鼠标|工作|上班|办公/.test(text)) hSet.add('work_sync');
  if (/冻干|零食|吃|肉干|罐头/.test(text)) hSet.add('treat_lover');
  if (/棉袄|衣服|外套|围巾/.test(text)) hSet.add('sweater_fan');
  if (/盯|观察|监工/.test(text)) hSet.add('work_peek');

  const behaviors = [];

  if (hSet.has('work_sync')) {
    behaviors.push({
      id: 'work_sync',
      title: '全身键鼠同步',
      trigger: '打字 / 晃鼠标时',
      desc: `你敲键盘 ${name} 同步敲键盘，动鼠标一起滑鼠标`,
      poseKey: 'work_desk_type_l',
      sprite: getPetSprite(pet, 'work_desk_type_l'),
      isCustom: false,
    });
  }
  if (pSet.has('gentle_bite')) {
    behaviors.push({
      id: 'gentle_bite',
      title: '温柔轻咬',
      trigger: '摸太久 / 逗它时',
      desc: `${name} 会轻轻「啊呜」咬一口提示你，不留牙印`,
      poseKey: 'nibble_bite',
      sprite: getPetSprite(pet, 'nibble_bite'),
      isCustom: false,
    });
  }
  if (pSet.has('winter_clingy') || hSet.has('sweater_fan')) {
    behaviors.push({
      id: 'winter_clingy',
      title: '冬天粘人贴贴',
      trigger: '冬季 / 抱起时',
      desc: `主动靠近你手边蹭蹭，穿上暖冬外套，被抱很开心`,
      poseKey: 'winter_sweater',
      sprite: getPetSprite(pet, 'winter_sweater'),
      isCustom: false,
    });
  }
  if (pSet.has('summer_sploot')) {
    behaviors.push({
      id: 'summer_sploot',
      title: '夏天趴地拒抱',
      trigger: '夏季 / 试图抱起',
      desc: `摊平在任务栏降温，强行抱起会挣扎并挣脱回地板`,
      poseKey: 'summer_sploot',
      sprite: getPetSprite(pet, 'summer_sploot'),
      isCustom: false,
    });
  }
  if (pSet.has('sassy')) {
    behaviors.push({
      id: 'sassy',
      title: '傲娇小脾气',
      trigger: '连续狂戳时',
      desc: `耳朵压平生气提醒，喂颗小零食就能立刻哄好`,
      poseKey: 'angry_airplane',
      sprite: getPetSprite(pet, 'angry_airplane'),
      isCustom: false,
    });
  }
  if (hSet.has('treat_lover') || pSet.has('lively')) {
    behaviors.push({
      id: 'treat_chase',
      title: '双击抛零食扑食',
      trigger: '双击桌宠时',
      desc: `抛出一颗小零食，${name} 会立刻冲过去开心吃光`,
      poseKey: 'happy_pet',
      sprite: getPetSprite(pet, 'happy_pet'),
      isCustom: false,
    });
  }

  // 合并用户自己添加的自定义行为！
  const customList = Array.isArray(pet.customBehaviors) ? pet.customBehaviors : [];
  customList.forEach((cb) => {
    behaviors.push({
      id: cb.id,
      title: cb.title,
      trigger: cb.trigger || '自定义触发',
      desc: cb.speech ? `台词：「${cb.speech}」` : '按自定义规则触发专属动作',
      speech: cb.speech || `${name}触发了「${cb.title}」！`,
      poseKey: cb.poseKey || 'happy_pet',
      sprite: getPetSprite(pet, cb.poseKey || 'happy_pet'),
      isCustom: true,
    });
  });

  const catchphrase = (pet.customCatchphrase || '').trim();
  const dialogues = {
    greet: catchphrase || `${name}已就位，今天也陪你轻松上班~`,
    pet: `蹭蹭你~ ${name}最喜欢被摸摸头啦`,
    angry: `哼，再戳${name}可要发小脾气啦！`,
    nibble: `啊呜~（${name}轻轻咬了一口，没留牙印）`,
    summer_sploot: `好热呀…${name}趴地板降温中，勿抱！`,
    summer_hold: `放${name}下来！夏天太热不给抱！`,
    winter_hold: `暖呼呼的，冬天被抱着最舒服啦~`,
    type_l: `哒哒哒！${name}左爪跟上你的节奏~`,
    type_r: `右爪拍键盘！一起早点下班~`,
    mouse: `你动鼠标，${name}的小白鼠标也跟着滑~`,
    treat: `有零食！${name}冲呀，真香！`,
  };

  return { behaviors, dialogues };
}

function buildTeamExportConfig(team) {
  const pets = (team.pets || []).map((p, idx) => {
    const compiled = compilePetBehaviors(p);
    return {
      slot: idx + 1,
      name: (p.name || `毛孩子${idx + 1}号`).trim(),
      age: (p.age || '2岁').trim(),
      serverPetId: p.serverPetId || '',
      species: p.species || 'auto',
      art_style: p.styleId || 'sticker',
      outfit_id: p.outfitId || 'none',
      outfit_name: getOutfitMeta(p.outfitId || 'none').name,
      photo_count: Array.isArray(p.photoUrls) ? p.photoUrls.length : (p.photoUrl ? 1 : 0),
      personality_tags: p.personalityIds || [],
      hobby_tags: p.hobbyIds || [],
      custom_description: p.customDesc || '',
      custom_behaviors: (p.customBehaviors || []).map((b) => ({
        title: b.title,
        trigger: b.trigger,
        pose: b.poseKey,
        speech: b.speech,
      })),
      behaviors: compiled.behaviors.map((b) => ({
        id: b.id,
        title: b.title,
        trigger: b.trigger,
        is_custom: !!b.isCustom,
      })),
      dialogues: compiled.dialogues,
    };
  });

  const leadName = pets[0] ? pets[0].name : 'Popo';
  const installerName =
    pets.length > 1
      ? `${leadName}等${pets.length}只桌宠_一键安装.exe`
      : `${leadName}桌宠_一键安装.exe`;

  return {
    schema_version: '2.0',
    multi_pet: {
      count: pets.length,
      mode: pets.length > 1 ? team.multiMode || 'together' : 'single',
      mode_label:
        pets.length <= 1
          ? '单宠陪伴'
          : team.multiMode === 'shift'
          ? `定时换班（${team.shiftMinutes > 0 ? `每${team.shiftMinutes}分钟` : '手动换班'}）`
          : '多宠一起同屏出现',
      shift_minutes: team.shiftMinutes || 60,
    },
    pets,
    build_target: 'windows_x64_inno_setup_exe',
    installer_filename: installerName,
  };
}

module.exports = {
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
  createPopoSamplePet,
  createBlankPet,
  createDefaultTeam,
  getPetSprite,
  compilePetBehaviors,
  buildTeamExportConfig,
};
