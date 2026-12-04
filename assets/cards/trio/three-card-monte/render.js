// Draw in native 1050 × 1500 coordinates after clipping the photo to layout.photoWindow.
const ThreeCardMonte = (() => {
  function paintFrame(ctx, layout, frame, corner) {
    const { width, height } = layout.canvas;
    const bounds = layout.cornerBounds;
    // Each corner already contains the translucent paper beneath its ink.
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, width, height);
    ctx.rect(bounds.x, bounds.y, bounds.width, bounds.height);
    ctx.clip('evenodd');
    ctx.drawImage(frame, 0, 0, width, height);
    ctx.restore();
    ctx.drawImage(corner, bounds.x, bounds.y, bounds.width, bounds.height);
  }

  function drawText(ctx, value, box, lettering) {
    if (value == null || value === '') return;
    const text = box.case === 'uppercase' ? String(value).toUpperCase() : String(value);
    ctx.save();
    ctx.textBaseline = 'alphabetic';
    let size = box.fontSize;
    const font = () => lettering.fontWeight + ' ' + size + 'px ' + lettering.fontFamily;
    ctx.font = font();
    const measure = ctx.measureText(text);
    size *= Math.min(1, box.width / Math.max(1, measure.width),
      box.height / Math.max(1, measure.actualBoundingBoxAscent + measure.actualBoundingBoxDescent));
    ctx.font = font();
    const fitted = ctx.measureText(text);
    const baseline = box.centerY + (fitted.actualBoundingBoxAscent - fitted.actualBoundingBoxDescent) / 2;
    ctx.textAlign = 'center';
    ctx.fillStyle = box.color;
    ctx.fillText(text, box.centerX, baseline);
    ctx.restore();
  }

  // Supply decoded images from layout.json. Omit fields for a text-free overlay.
  function drawOverlay(ctx, layout, frame, corner, fields = {}) {
    paintFrame(ctx, layout, frame, corner);
    const labels = layout.lettering;
    if (fields.overall != null && fields.overall !== '') {
      drawText(ctx, fields.overall, labels.overall, labels);
      drawText(ctx, labels.overallSuffix.text, labels.overallSuffix, labels);
    }
    drawText(ctx, fields.name, labels.name, labels);
    drawText(ctx, fields.cardNumber, labels.cardNumber, labels);
  }
  return { drawOverlay };
})();
if (typeof module !== 'undefined') module.exports = ThreeCardMonte;
