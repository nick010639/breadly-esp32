const BenchWireFocus = (() => {
  function mode(id, from, to, wire, part, fromBoard, toBoard) {
    if (wire) return id === wire ? "focus" : "muted";
    if (part) return [from,to,fromBoard,toBoard].includes(part) ? "focus" : "muted";
    return "rest";
  }

  function fade(material) {
    const copy = material.clone();
    copy.transparent = true;
    copy.opacity = 0.35;
    copy.depthWrite = false;
    return copy;
  }

  function makeJacket(StandardMaterial, color) {
    const jacket = new StandardMaterial({color, roughness: 0.52, metalness: 0.05});
    const {h, s, l} = jacket.color.getHSL({}, "srgb");
    const vivid = jacket.color.clone().setHSL(s < 0.08 ? 0.55 : h, 0.98, 0.46, "srgb");
    jacket.color.setHSL(h, Math.min(s, 0.52), l, "srgb");
    const focus = jacket.clone();
    focus.color.copy(vivid).multiplyScalar(0.45);
    focus.emissive.copy(vivid);
    focus.emissiveIntensity = 0.72;
    focus.toneMapped = false;
    return {rest: jacket, focus, muted: fade(jacket), restColor: jacket.color.getStyle(), focusColor: vivid.getStyle()};
  }

  function connectorStyler() {
    const originals = new WeakMap(), mutedMaterials = new WeakMap();
    return (mesh, muted) => {
      if (!originals.has(mesh)) originals.set(mesh, {material: mesh.material, shadow: mesh.castShadow});
      const original = originals.get(mesh);
      if (muted && !mutedMaterials.has(original.material)) mutedMaterials.set(original.material, fade(original.material));
      mesh.material = muted ? mutedMaterials.get(original.material) : original.material;
      mesh.castShadow = !muted && original.shadow;
    };
  }

  return {mode, makeJacket, connectorStyler};
})();
