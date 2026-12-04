// Three-Card Monte uses original-resolution photos and the approved native overlay.
(() => {
  const root = document.getElementById('nai-media-host')?.shadowRoot;
  if (!root) return;
  let artwork;
  function decoded(url) {
    const img = new Image();
    img.src = url;
    return img.decode().then(() => img);
  }
  root.naiDrawTrioFace = async function(canvas, recipe, face, image, overall, characterName) {
    const assets = naiCardEditionAssets.trio;
    if (!artwork) {
      artwork = Promise.all([assets.frame, ...assets.corners].map(decoded)).catch(error => {
        artwork = null;
        throw error;
      });
    }
    const layers = await artwork, layout = assets.layout;
    canvas.width = layout.canvas.width;
    canvas.height = layout.canvas.height;
    const ctx = canvas.getContext('2d'), box = layout.photoWindow;
    ctx.fillStyle = '#132329';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (image) {
      const crop = recipe.crops[recipe.media_ids[face]];
      const width = image.naturalWidth || image.width, height = image.naturalHeight || image.height;
      const scale = Math.max(box.width / width, box.height / height) * crop.zoom;
      ctx.save();
      ctx.beginPath();
      ctx.rect(box.x, box.y, box.width, box.height);
      ctx.clip();
      ctx.drawImage(image, box.x + (box.width-width*scale)*crop.x,
        box.y + (box.height-height*scale)*crop.y, width*scale, height*scale);
      ctx.restore();
    }
    ThreeCardMonte.drawOverlay(ctx, layout, layers[0], layers[face+1],
      {overall, name:characterName, cardNumber:recipe.card_number});
  };
})();
