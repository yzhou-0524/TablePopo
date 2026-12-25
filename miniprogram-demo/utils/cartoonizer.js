// utils/cartoonizer.js — 修复 Canvas 尺寸与导出坐标严格 1:1 对齐（零裁切！），零 async/await
// 完整保留用户上传宠物的整个头部与表情，合成暖萌卡通贴纸及全套动作图。

var CANVAS_SIZE = 240;

var STYLE_PALETTES = {
  sticker: {
    warmR: 1.04,
    warmG: 1.02,
    warmB: 0.96,
    sat: 1.16,
    quantStep: 32,
    inkThreshold: 62,
    rimColor: '#5C4338',
  },
  chibi: {
    warmR: 1.06,
    warmG: 1.0,
    warmB: 1.02,
    sat: 1.22,
    quantStep: 38,
    inkThreshold: 56,
    rimColor: '#69464E',
  },
  cozy: {
    warmR: 1.05,
    warmG: 1.03,
    warmB: 0.94,
    sat: 1.12,
    quantStep: 28,
    inkThreshold: 68,
    rimColor: '#4A5B6B',
  },
};

function clamp255(v) {
  return v < 0 ? 0 : v > 255 ? 255 : v;
}

function loadCanvasImage(canvas, src) {
  return new Promise(function (resolve, reject) {
    var img = canvas.createImage();
    img.onload = function () {
      resolve(img);
    };
    img.onerror = function (err) {
      reject(err);
    };
    img.src = src;
  });
}

/**
 * 始终以与 CSS 完全一致的 240x240 导出，彻底杜绝微信小程序 DPR / 逻辑像素偏移导致显示不全！
 */
function exportFullCanvas(canvas) {
  return new Promise(function (resolve, reject) {
    wx.canvasToTempFilePath({
      canvas: canvas,
      x: 0,
      y: 0,
      width: CANVAS_SIZE,
      height: CANVAS_SIZE,
      destWidth: CANVAS_SIZE,
      destHeight: CANVAS_SIZE,
      fileType: 'png',
      success: function (res) {
        resolve(res.tempFilePath);
      },
      fail: function (err) {
        reject(err);
      },
    });
  });
}

/**
 * 在 240x240 完整像素上做：轻平滑 + 赛璐璐色阶平涂 + 暖棕漫画轮廓线 + 完整圆形居中贴纸裁剪
 */
function applyCartoonFilter(imgData, styleId) {
  var cfg = STYLE_PALETTES[styleId] || STYLE_PALETTES.sticker;
  var w = imgData.width;
  var h = imgData.height;
  var src = imgData.data;
  var out = new Uint8ClampedArray(src.length);

  var corners = [
    [4, 4],
    [w - 5, 4],
    [4, h - 5],
    [w - 5, h - 5],
  ];
  var bgR = 0;
  var bgG = 0;
  var bgB = 0;
  for (var ci = 0; ci < corners.length; ci++) {
    var cidx = (corners[ci][1] * w + corners[ci][0]) * 4;
    bgR += src[cidx];
    bgG += src[cidx + 1];
    bgB += src[cidx + 2];
  }
  bgR /= 4;
  bgG /= 4;
  bgB /= 4;

  var smoothR = new Float32Array(w * h);
  var smoothG = new Float32Array(w * h);
  var smoothB = new Float32Array(w * h);
  var luma = new Float32Array(w * h);

  var furR = 0;
  var furG = 0;
  var furB = 0;
  var furCount = 0;

  for (var y = 0; y < h; y++) {
    for (var x = 0; x < w; x++) {
      var rAcc = 0;
      var gAcc = 0;
      var bAcc = 0;
      var cnt = 0;
      for (var dy = -1; dy <= 1; dy++) {
        var ny = y + dy;
        if (ny < 0 || ny >= h) continue;
        for (var dx = -1; dx <= 1; dx++) {
          var nx = x + dx;
          if (nx < 0 || nx >= w) continue;
          var idx = (ny * w + nx) * 4;
          rAcc += src[idx];
          gAcc += src[idx + 1];
          bAcc += src[idx + 2];
          cnt++;
        }
      }
      var p = y * w + x;
      var r = rAcc / cnt;
      var g = gAcc / cnt;
      var b = bAcc / cnt;
      smoothR[p] = r;
      smoothG[p] = g;
      smoothB[p] = b;
      luma[p] = 0.299 * r + 0.587 * g + 0.114 * b;

      if (x > w * 0.3 && x < w * 0.7 && y > h * 0.35 && y < h * 0.72) {
        furR += r;
        furG += g;
        furB += b;
        furCount++;
      }
    }
  }

  var dominantFur = furCount > 0
    ? {
        r: Math.round(clamp255((furR / furCount) * 1.03)),
        g: Math.round(clamp255((furG / furCount) * 1.0)),
        b: Math.round(clamp255((furB / furCount) * 0.96)),
      }
    : { r: 222, g: 188, b: 148 };

  var cx0 = w * 0.5;
  var cy0 = h * 0.5;
  var rad = w * 0.46;

  for (var yy = 0; yy < h; yy++) {
    for (var xx = 0; xx < w; xx++) {
      var pos = yy * w + xx;
      var oidx = pos * 4;

      var dist = Math.hypot(xx - cx0, yy - cy0);
      if (dist > rad + 1.5) {
        out[oidx + 3] = 0;
        continue;
      }
      var alpha = dist > rad - 1.5 ? Math.max(0, (rad + 1.5 - dist) / 3.0) : 1.0;

      var rr = smoothR[pos];
      var gg = smoothG[pos];
      var bb = smoothB[pos];

      var step = cfg.quantStep;
      var qr = Math.round(rr / step) * step;
      var qg = Math.round(gg / step) * step;
      var qb = Math.round(bb / step) * step;
      rr = rr * 0.45 + qr * 0.55;
      gg = gg * 0.45 + qg * 0.55;
      bb = bb * 0.45 + qb * 0.55;

      var avg = (rr + gg + bb) / 3;
      rr = (avg + (rr - avg) * cfg.sat) * cfg.warmR;
      gg = (avg + (gg - avg) * cfg.sat) * cfg.warmG;
      bb = (avg + (bb - avg) * cfg.sat) * cfg.warmB;

      // 柔和弱化外缘纯色房间背景
      if (dist > rad * 0.72) {
        var bgDiff =
          Math.abs(smoothR[pos] - bgR) +
          Math.abs(smoothG[pos] - bgG) +
          Math.abs(smoothB[pos] - bgB);
        if (bgDiff < 54) {
          var mix = 0.52 * ((dist - rad * 0.72) / (rad * 0.28));
          rr = rr * (1 - mix) + 255 * mix;
          gg = gg * (1 - mix) + 246 * mix;
          bb = bb * (1 - mix) + 232 * mix;
        }
      }

      // Sobel 轮廓线检测，勾勒暖棕漫画线稿
      if (xx > 1 && xx < w - 2 && yy > 1 && yy < h - 2 && dist < rad - 2) {
        var gx =
          -luma[(yy - 1) * w + (xx - 1)] + luma[(yy - 1) * w + (xx + 1)] -
          2 * luma[yy * w + (xx - 1)] + 2 * luma[yy * w + (xx + 1)] -
          luma[(yy + 1) * w + (xx - 1)] + luma[(yy + 1) * w + (xx + 1)];
        var gy =
          -luma[(yy - 1) * w + (xx - 1)] - 2 * luma[(yy - 1) * w + xx] - luma[(yy - 1) * w + (xx + 1)] +
          luma[(yy + 1) * w + (xx - 1)] + 2 * luma[(yy + 1) * w + xx] + luma[(yy + 1) * w + (xx + 1)];
        var mag = Math.hypot(gx, gy);
        if (mag > cfg.inkThreshold) {
          var inkStrength = Math.min(0.68, (mag - cfg.inkThreshold) / 150);
          rr = rr * (1 - inkStrength) + 74 * inkStrength;
          gg = gg * (1 - inkStrength) + 53 * inkStrength;
          bb = bb * (1 - inkStrength) + 44 * inkStrength;
        }
      }

      out[oidx] = clamp255(rr);
      out[oidx + 1] = clamp255(gg);
      out[oidx + 2] = clamp255(bb);
      out[oidx + 3] = Math.round(alpha * 255);
    }
  }

  return { data: out, dominantFur: dominantFur };
}

function drawRoundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawCutePaw(ctx, x, y, furRgb, scale, rot) {
  var sc = scale == null ? 1 : scale;
  var rt = rot == null ? 0 : rot;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(rt);
  ctx.scale(sc, sc);
  ctx.fillStyle = 'rgb(' + furRgb.r + ',' + furRgb.g + ',' + furRgb.b + ')';
  ctx.strokeStyle = '#5C4338';
  ctx.lineWidth = 3.2;
  ctx.beginPath();
  ctx.ellipse(0, 0, 17, 13, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#7A5B4E';
  ctx.beginPath();
  ctx.arc(-6, 3, 2.3, 0, Math.PI * 2);
  ctx.arc(0, 4.5, 2.3, 0, Math.PI * 2);
  ctx.arc(6, 3, 2.3, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawMiniDeskProps(ctx, mouseOffsetX) {
  var mox = mouseOffsetX || 0;
  ctx.save();
  drawRoundRect(ctx, 22, 184, 128, 36, 9);
  ctx.fillStyle = '#FFF9EE';
  ctx.strokeStyle = '#5C4338';
  ctx.lineWidth = 3.4;
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#EEDEC8';
  for (var row = 0; row < 2; row++) {
    for (var col = 0; col < 6; col++) {
      drawRoundRect(ctx, 30 + col * 19, 191 + row * 12, 14, 8, 2.5);
      ctx.fill();
    }
  }

  ctx.beginPath();
  ctx.ellipse(190, 206, 36, 15, 0, 0, Math.PI * 2);
  ctx.fillStyle = '#9EC8E6';
  ctx.strokeStyle = '#5C4338';
  ctx.lineWidth = 3.2;
  ctx.fill();
  ctx.stroke();

  ctx.beginPath();
  ctx.ellipse(190 + mox, 202, 16, 10, 0, 0, Math.PI * 2);
  ctx.fillStyle = '#FFFFFF';
  ctx.strokeStyle = '#5C4338';
  ctx.lineWidth = 3;
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawHeart(ctx, x, y, size) {
  ctx.save();
  ctx.translate(x, y);
  ctx.fillStyle = '#FF8FA3';
  ctx.strokeStyle = '#5C4338';
  ctx.lineWidth = 2.2;
  ctx.beginPath();
  ctx.moveTo(0, size * 0.45);
  ctx.bezierCurveTo(-size, -size * 0.2, -size * 0.85, -size, 0, -size * 0.35);
  ctx.bezierCurveTo(size * 0.85, -size, size, -size * 0.2, 0, size * 0.45);
  ctx.fill();
  ctx.stroke();
  ctx.restore();
}

function drawAngerMark(ctx, x, y) {
  ctx.save();
  ctx.translate(x, y);
  ctx.strokeStyle = '#E55B52';
  ctx.lineWidth = 4;
  ctx.lineCap = 'round';
  var s = 12;
  var dirs = [[-1, -1], [1, -1], [-1, 1], [1, 1]];
  for (var i = 0; i < dirs.length; i++) {
    var sx = dirs[i][0];
    var sy = dirs[i][1];
    ctx.beginPath();
    ctx.moveTo(sx * s, sy * 3);
    ctx.quadraticCurveTo(sx * 3, sy * 3, sx * 3, sy * s);
    ctx.stroke();
  }
  ctx.restore();
}

/**
 * 把完整 240x240 的卡通贴纸完整居中绘入圆框内（带严格圆形裁切与白边描边，绝不偏移裁切）
 */
function drawStickerPet(ctx, stickerImg, cx, cy, drawSize, rimColor, scaleX, scaleY, rot) {
  var sx = scaleX == null ? 1 : scaleX;
  var sy = scaleY == null ? 1 : scaleY;
  var rt = rot == null ? 0 : rot;
  var r = drawSize * 0.46;

  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(rt);
  ctx.scale(sx, sy);

  // 外圈贴纸白边 + 暖棕卡通描边
  ctx.beginPath();
  ctx.arc(0, 0, r + 6, 0, Math.PI * 2);
  ctx.fillStyle = '#FFFFFF';
  ctx.fill();
  ctx.lineWidth = 4;
  ctx.strokeStyle = rimColor;
  ctx.stroke();

  // 内圆完整绘入卡通宠物（保持 1:1 居中比例，绝不偏斜）
  ctx.save();
  ctx.beginPath();
  ctx.arc(0, 0, r, 0, Math.PI * 2);
  ctx.clip();
  ctx.drawImage(stickerImg, 0, 0, stickerImg.width, stickerImg.height, -drawSize / 2, -drawSize / 2, drawSize, drawSize);
  ctx.restore();

  ctx.restore();
}

function renderPoseQueue(canvas, ctx, tasks) {
  var sprites = {};
  var chain = Promise.resolve();
  tasks.forEach(function (task) {
    chain = chain.then(function () {
      ctx.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);
      task.draw(ctx);
      return exportFullCanvas(canvas).then(function (tempPath) {
        sprites[task.key] = tempPath;
      });
    });
  });
  return chain.then(function () {
    return sprites;
  });
}

function generateCartoonPosesFromPhoto(pageInstance, photoUrl, styleId) {
  var chosenStyle = styleId || 'sticker';
  var cfg = STYLE_PALETTES[chosenStyle] || STYLE_PALETTES.sticker;
  var canvasRef = null;
  var ctxRef = null;
  var dominantFur = { r: 222, g: 188, b: 150 };

  return new Promise(function (resolve, reject) {
    wx.createSelectorQuery()
      .in(pageInstance)
      .select('#petCartoonCanvas')
      .fields({ node: true, size: true })
      .exec(function (res) {
        if (res && res[0] && res[0].node) {
          resolve(res[0].node);
        } else {
          reject(new Error('Canvas node not found'));
        }
      });
  })
    .then(function (canvas) {
      canvasRef = canvas;
      // 始终锁定 240x240，与 CSS width:240px; height:240px 严格一致！
      canvasRef.width = CANVAS_SIZE;
      canvasRef.height = CANVAS_SIZE;
      ctxRef = canvasRef.getContext('2d');
      ctxRef.setTransform(1, 0, 0, 1, 0, 0);
      return loadCanvasImage(canvasRef, photoUrl);
    })
    .then(function (img) {
      // 居中裁切为正方形，并稍微偏上留出耳朵空间（宠物照耳朵通常偏上方）
      var minSide = Math.min(img.width, img.height);
      var sx = (img.width - minSide) * 0.5;
      var sy = (img.height - minSide) * 0.35;
      ctxRef.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);
      ctxRef.drawImage(img, sx, sy, minSide, minSide, 0, 0, CANVAS_SIZE, CANVAS_SIZE);

      try {
        var raw = ctxRef.getImageData(0, 0, CANVAS_SIZE, CANVAS_SIZE);
        var filtered = applyCartoonFilter(raw, chosenStyle);
        dominantFur = filtered.dominantFur;
        var outData = ctxRef.createImageData(CANVAS_SIZE, CANVAS_SIZE);
        outData.data.set(filtered.data);
        ctxRef.putImageData(outData, 0, 0);
      } catch (e) {
        // 降级保留原图
      }

      return exportFullCanvas(canvasRef);
    })
    .then(function (baseStickerPath) {
      return loadCanvasImage(canvasRef, baseStickerPath);
    })
    .then(function (stickerImg) {
      var tasks = [
        {
          key: 'idle_sit',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 120, 116, 174, cfg.rimColor);
            drawCutePaw(c, 86, 200, dominantFur, 1.0, -0.1);
            drawCutePaw(c, 154, 200, dominantFur, 1.0, 0.1);
          },
        },
        {
          key: 'work_desk_type_l',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 118, 100, 158, cfg.rimColor, 1.0, 0.98, -0.04);
            drawMiniDeskProps(c, 0);
            drawCutePaw(c, 74, 192, dominantFur, 1.05, 0.05);
            drawCutePaw(c, 134, 164, dominantFur, 0.95, -0.25);
          },
        },
        {
          key: 'work_desk_type_r',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 122, 100, 158, cfg.rimColor, 1.0, 0.98, 0.04);
            drawMiniDeskProps(c, 0);
            drawCutePaw(c, 68, 164, dominantFur, 0.95, 0.25);
            drawCutePaw(c, 122, 192, dominantFur, 1.05, -0.05);
          },
        },
        {
          key: 'work_desk_mouse',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 124, 102, 156, cfg.rimColor, 1.0, 1.0, 0.05);
            drawMiniDeskProps(c, 9);
            drawCutePaw(c, 78, 186, dominantFur, 0.95, 0.05);
            drawCutePaw(c, 194, 192, dominantFur, 1.05, -0.1);
          },
        },
        {
          key: 'happy_pet',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 120, 120, 170, cfg.rimColor, 1.03, 0.97, 0.03);
            drawCutePaw(c, 86, 200, dominantFur, 1.0, -0.15);
            drawCutePaw(c, 154, 200, dominantFur, 1.0, 0.15);
            drawHeart(c, 54, 52, 16);
            drawHeart(c, 190, 58, 13);
          },
        },
        {
          key: 'angry_airplane',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 120, 120, 172, cfg.rimColor, 1.04, 0.96, -0.04);
            drawCutePaw(c, 86, 200, dominantFur, 1.0, 0.12);
            drawCutePaw(c, 154, 200, dominantFur, 1.0, -0.12);
            drawAngerMark(c, 188, 54);
          },
        },
        {
          key: 'nibble_bite',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 106, 120, 162, cfg.rimColor, 1.02, 0.98, 0.08);
            drawCutePaw(c, 80, 198, dominantFur, 1.0, -0.2);
            drawCutePaw(c, 146, 184, dominantFur, 1.0, -0.35);
            drawRoundRect(c, 154, 50, 74, 34, 16);
            c.fillStyle = '#FFF0EC';
            c.strokeStyle = '#9E544C';
            c.lineWidth = 2.8;
            c.fill();
            c.stroke();
            c.fillStyle = '#D94B4B';
            c.font = 'bold 16px sans-serif';
            c.textAlign = 'center';
            c.textBaseline = 'middle';
            c.fillText('轻咬♡', 191, 68);
          },
        },
        {
          key: 'summer_sploot',
          draw: function (c) {
            c.beginPath();
            c.ellipse(120, 196, 94, 24, 0, 0, Math.PI * 2);
            c.fillStyle = '#D9EFFC';
            c.strokeStyle = '#7DAAC7';
            c.lineWidth = 3;
            c.fill();
            c.stroke();
            drawStickerPet(c, stickerImg, 120, 152, 150, cfg.rimColor, 1.15, 0.78, 0);
            drawCutePaw(c, 54, 196, dominantFur, 0.95, 0.25);
            drawCutePaw(c, 186, 196, dominantFur, 0.95, -0.25);
            c.beginPath();
            c.moveTo(190, 76);
            c.quadraticCurveTo(204, 98, 190, 106);
            c.quadraticCurveTo(176, 98, 190, 76);
            c.fillStyle = '#75C3F0';
            c.strokeStyle = '#4A7F9E';
            c.lineWidth = 2.5;
            c.fill();
            c.stroke();
          },
        },
        {
          key: 'summer_struggle',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 120, 112, 162, cfg.rimColor, 0.98, 1.02, -0.09);
            drawCutePaw(c, 52, 158, dominantFur, 0.95, 0.65);
            drawCutePaw(c, 188, 158, dominantFur, 0.95, -0.65);
            drawCutePaw(c, 80, 206, dominantFur, 0.9, 0.35);
            drawCutePaw(c, 160, 206, dominantFur, 0.9, -0.35);
            drawAngerMark(c, 190, 44);
          },
        },
        {
          key: 'winter_sweater',
          draw: function (c) {
            drawStickerPet(c, stickerImg, 120, 108, 164, cfg.rimColor);
            drawRoundRect(c, 64, 170, 112, 28, 14);
            c.fillStyle = '#F59B42';
            c.strokeStyle = '#5C4338';
            c.lineWidth = 3.2;
            c.fill();
            c.stroke();
            drawRoundRect(c, 142, 188, 24, 34, 8);
            c.fillStyle = '#E8832E';
            c.fill();
            c.stroke();
            drawCutePaw(c, 84, 204, dominantFur, 0.95, -0.1);
            drawCutePaw(c, 148, 204, dominantFur, 0.95, 0.1);
            drawHeart(c, 186, 56, 13);
          },
        },
      ];
      return renderPoseQueue(canvasRef, ctxRef, tasks);
    })
    .then(function (sprites) {
      sprites.winter_clingy = sprites.winter_sweater;
      sprites.work_desk_idle = sprites.work_desk_type_l;
      sprites.play_pounce = sprites.happy_pet;
      sprites.peek_work = sprites.idle_sit;
      return { sprites: sprites, dominantFur: dominantFur };
    });
}

module.exports = {
  generateCartoonPosesFromPhoto: generateCartoonPosesFromPhoto,
};
